"""One operator-approved physical consolidation of the remaining public category clutter."""
import argparse,asyncio,getpass,json,os
from pathlib import Path
import discord
from core import GUILD,load_install
from recovery import read_json,backup,DATABASES
from prepare_upgrade import prepare
from runtime_lock import exclusive_runtime
from topology_migration import _write_private,_norm_overwrites,_fetch_onboarding_safe,_plan_onboarding
from scripts.prune_empty_channels import bounded,WRITE,referenced_ids
from scripts.prune_inventory import message_summary,thread_summary
from scripts.prune_dependencies import scan_db,map_references

def info(c):
    return {'id':c.id,'name':c.name,'parent':getattr(c,'category_id',None),'acl':_norm_overwrites(c)}

async def references(g,rm,cm,state):
    raw=await bounded(g._state.http.get_guild(g.id,with_counts=False))
    if int(raw['id'])!=g.id:raise ValueError('Nesouhlasí identita serveru.')
    ob=_plan_onboarding(await _fetch_onboarding_safe(g),rm,cm,state)
    if not ob['available']:raise ValueError('Onboarding není dostupný.')
    welcome={}
    if 'WELCOME_SCREEN_ENABLED' in raw.get('features',[]):
        welcome=await bounded(g._state.http.get_welcome_screen(g.id))
    return referenced_ids(ob['before'],raw,await bounded(g.fetch_scheduled_events(with_counts=False)),
                          await bounded(g.invites()),await bounded(g.fetch_automod_rules()),welcome,{})

def assert_unreferenced(data,ids,server,state):
    ids={str(i) for i in ids}
    if list(map_references(server,ids)) or list(map_references(state,ids)):
        raise ValueError('Zůstává aktivní mapa rušeného objektu.')
    for name in DATABASES:
        d=scan_db(data/name,ids)
        if not d['complete'] or d['references']:raise ValueError('Neúplná databáze nebo odkaz: '+name)

async def delete(g,cid):
    c=await bounded(g.fetch_channel(cid))
    await asyncio.wait_for(c.delete(reason='CYLAB: schválené sloučení nadbytečné struktury'),timeout=WRITE)
    try:await bounded(g.fetch_channel(cid))
    except discord.NotFound as exc:
        if exc.code!=10003:raise
    else:raise ValueError('Smazání není potvrzeno.')

async def plan(g,rm,cm,state,server,data,bot_id):
    ch={c.id:c for c in await bounded(g.fetch_channels())}
    refs=await references(g,rm,cm,state)
    hooks=await bounded(g.webhooks())
    active=await bounded(g.active_threads())
    moves=[];removals=[];skipped=[]
    for key,parent in (('opportunities','lab'),('suggestions','commons'),('panel','commons')):
        cid=state.get('panel') if key=='panel' else cm.get(key)
        if not cid and key=='suggestions':continue
        c,p=ch.get(cid),ch.get(cm.get(parent))
        if not isinstance(c,(discord.TextChannel,discord.ForumChannel)) or not isinstance(p,discord.CategoryChannel):
            raise ValueError('Chybí kanál nebo cílová kategorie: '+key)
        if c.category_id!=p.id:
            allowed={cm[k] for k in ('network','feedback','commons','lab') if k in cm}
            if c.category_id not in allowed:raise ValueError('Nečekaný původní rodič: '+key)
            moves.append({'key':key,'before':info(c),'after':{**info(c),'parent':p.id}})
    moved={x['before']['id'] for x in moves}
    for key in ('network','feedback'):
        cid=cm.get(key)
        if not cid:continue
        c=ch.get(cid)
        if not isinstance(c,discord.CategoryChannel):raise ValueError('Chybí původní kategorie: '+key)
        if cid in refs or any(x.channel_id==cid for x in hooks) or any(x.parent_id==cid for x in active):
            raise ValueError('Kategorie má aktivní odkaz: '+key)
        if any(getattr(x,'category_id',None)==cid and x.id not in moved for x in ch.values()):
            raise ValueError('Kategorie obsahuje nepřesunuté kanály: '+key)
        removals.append({'key':key,'kind':'category','before':info(c)})
    # Initial Archive is not a functional channel map: only delete the exact old defaults if empty.
    archives=[c for c in ch.values() if isinstance(c,discord.CategoryChannel) and c.name=='99 / INITIAL ARCHIVE']
    if len(archives)>1:raise ValueError('Nejednoznačný počáteční archiv.')
    if archives:
        cat=archives[0];children=[x for x in ch.values() if getattr(x,'category_id',None)==cat.id]
        ids={cat.id,*[c.id for c in children]}
        reasons=[]
        if refs&ids or any(h.channel_id in ids for h in hooks):reasons.append('active_reference')
        for c in children:
            if c.name not in ('general','General') or not isinstance(c,(discord.TextChannel,discord.VoiceChannel)):
                reasons.append('unexpected_child');continue
            h=await message_summary(c);t=await thread_summary(c,active)
            if not h.get('complete') or h.get('sampled')!=0 or not t.get('complete') or t.get('active') or t.get('archived'):
                reasons.append('history_or_threads')
        if not reasons:
            candidate={**server,'archived':[x for x in server.get('archived',[]) if int(x) not in ids]}
            try:assert_unreferenced(data,ids,candidate,state)
            except ValueError:reasons.append('local_reference')
        if reasons:skipped.append({'key':'initial_archive','reasons':sorted(set(reasons))})
        else:
            for c in children:removals.append({'key':'initial_archive','kind':'empty','before':info(c)})
            removals.append({'key':'initial_archive','kind':'category','before':info(cat)})
    # Empty journal and paused Open Lab: only known service webhooks and exact generated messages.
    for key in ('journal','labaccess'):
        cid=cm.get(key)
        if not cid:continue
        c=ch.get(cid);reasons=[]
        if not isinstance(c,discord.TextChannel):raise ValueError('Nečekaný servisní kanál '+key)
        if cid in refs:reasons.append('active_reference')
        if key=='labaccess':
            from preflight import lab_is_paused
            if not lab_is_paused(data):reasons.append('lab_active')
        th=await thread_summary(c,active)
        if not th.get('complete') or th.get('active') or th.get('archived'):reasons.append('threads')
        known={int(x) for x in (server.get('hooks',{}).get(key),state.get('publisher_'+key)) if x}
        actual=[h for h in hooks if h.channel_id==cid]
        if any(h.id not in known or h.type!=discord.WebhookType.incoming for h in actual):reasons.append('unknown_webhook')
        if state.get('publisher_pending_'+key):reasons.append('pending_publisher')
        expected={int(x) for x in (server.get('messages',{}).get(key),state.get('entry_'+key)) if x}
        messages=[]
        async def scan():
            async for m in c.history(limit=21):
                messages.append(m)
        await bounded(scan())
        if len(messages)>20 or any(m.id not in expected or m.author.id!=bot_id or m.webhook_id for m in messages):
            reasons.append('non_generated_content')
        if any(m.attachments for m in messages):reasons.append('attachments_preserved')
        if reasons:skipped.append({'key':key,'reasons':sorted(set(reasons))});continue
        removal={'key':key,'kind':'service','before':info(c),'messages':[{'id':m.id,'content':m.content,'embeds':[e.to_dict() for e in m.embeds]} for m in messages],
                 'webhooks':[h.id for h in actual]}
        removals.append(removal)
    return moves,removals,skipped

def update_maps(server,state,removals):
    import copy
    out=copy.deepcopy(server);s=copy.deepcopy(state)
    ids={x['before']['id'] for x in removals}
    for x in removals:
        key=x['key']
        if key in ('network','feedback','journal','labaccess'):
            out['channels'].pop(key,None)
            for name in ('messages','forums','hooks'):out.get(name,{}).pop(key,None)
        if x['kind']=='service':
            for k in ('entry_'+key,'publisher_'+key):s.pop(k,None)
    if 'archived' in out:out['archived']=[v for v in out['archived'] if int(v) not in ids]
    return out,s

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    path=a.data/'state.json';sp=a.installer/'state'/f'{GUILD}-server.json'
    local=read_json(path);server=read_json(sp)
    if local['guild']!=GUILD:raise ValueError('Nesouhlasí runtime.')
    state={k:int(v) for k,v in local['objects'].items()}
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        g=await bounded(client.fetch_guild(GUILD))
        if g.id!=GUILD or g.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Nesouhlasí identita.')
        moves,removals,skipped=await plan(g,rm,cm,state,server,a.data,client.user.id)
        # Exclude content from stdout; store only private backup.
        new_server,new_state=update_maps(server,state,removals)
        retired_ids={x['before']['id'] for x in removals}|{m['id'] for x in removals for m in x.get('messages',[])}|{wid for x in removals for wid in x.get('webhooks',[])}
        assert_unreferenced(a.data,retired_ids,new_server,new_state)
        for x in moves:print('PŘESUN '+x['key']+' → '+str(x['after']['parent']),flush=True)
        for x in removals:print('SMAZÁNÍ '+x['before']['name']+(' (evidovaný panel a webhook)' if x['kind']=='service' else ''),flush=True)
        for x in skipped:print('ZACHOVÁNO '+x['key']+': '+', '.join(x['reasons']),flush=True)
        if not moves and not removals:return {'status':'nothing_to_do','skipped':skipped}
        if input('Potvrď výše uvedené nevratné změny (napiš UKLID CYLAB): ').strip()!='UKLID CYLAB':return {'status':'cancelled'}
        journal={'guild':GUILD,'original_server':server,'original_state':local,'moves':moves,'removals':removals,'steps':[],'planned_server':new_server,'planned_state':{**local,'objects':new_state}}
        _write_private(a.journal,journal,initial=True)
        for x in moves:
            old,new=x['before'],x['after'];c=await bounded(g.fetch_channel(old['id']))
            if info(c)!=old:raise ValueError('Změna od náhledu: '+x['key'])
            p=await bounded(g.fetch_channel(new['parent']))
            await asyncio.wait_for(c.edit(category=p,sync_permissions=False,reason='CYLAB: sloučení kategorií'),timeout=WRITE)
            if info(await bounded(g.fetch_channel(c.id)))!=new:raise ValueError('Nesouhlasí přesun/ACL.')
            journal['steps'].append({'id':c.id,'status':'moved'});_write_private(a.journal,journal)
            print('Přesunuto '+x['key'],flush=True)
        # Re-evaluate the exact candidate set after moves. No silently expanded deletion.
        _,fresh,_=await plan(g,rm,cm,state,server,a.data,client.user.id)
        if fresh!=removals:raise ValueError('Změnil se plán odstranění; nic dalšího nesmazáno.')
        for x in removals:
            cid=x['before']['id'];c=await bounded(g.fetch_channel(cid))
            if info(c)!=x['before']:raise ValueError('Objekt se změnil: '+x['key'])
            if x['kind']=='category' and any(getattr(v,'category_id',None)==cid for v in await bounded(g.fetch_channels())):
                raise ValueError('Kategorie není prázdná.')
            # Final per-object reference/content check immediately before deletion.
            if cid in await references(g,rm,cm,state):raise ValueError('Nový aktivní odkaz.')
            if x['kind']=='empty':
                h=await message_summary(c);t=await thread_summary(c,await bounded(g.active_threads()))
                if (not h.get('complete') or h.get('sampled') or not t.get('complete') or t.get('active') or t.get('archived') or (isinstance(c,discord.TextChannel) and await bounded(c.webhooks()))):
                    raise ValueError('Nový obsah.')
            if x['kind']=='service':
                observed=[]
                async for m in c.history(limit=21):
                    if m.attachments or m.author.id!=client.user.id or m.webhook_id:raise ValueError('Nový obsah.')
                    observed.append({'id':m.id,'content':m.content,'embeds':[e.to_dict() for e in m.embeds]})
                if observed!=x['messages'] or sorted(h.id for h in await bounded(c.webhooks()))!=sorted(x['webhooks']):
                    raise ValueError('Nový obsah nebo webhook.')
                t=await thread_summary(c,await bounded(g.active_threads()))
                if not t.get('complete') or t.get('active') or t.get('archived'):raise ValueError('Nové vlákno.')
            journal['steps'].append({'id':cid,'status':'pending'});_write_private(a.journal,journal)
            await delete(g,cid)
            journal['steps'][-1]['status']='deleted';_write_private(a.journal,journal)
            print('Odstraněno '+x['before']['name'],flush=True)
        if read_json(path)!=local or read_json(sp)!=server:raise ValueError('Lokální mapy změněny během operace.')
        _write_private(sp,new_server);_write_private(path,{**local,'objects':new_state})
        load_install(a.installer,GUILD)
        return {'status':'applied','moved':len(moves),'deleted':len(removals),'skipped':skipped}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('installer','data','journal','snapshot','rehearsal'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    a=p.parse_args()
    for path in (a.journal,a.snapshot,a.rehearsal):
        if path.exists():p.error('Zvol nový soubor/adresář.')
    try:
        with exclusive_runtime(a.data):
            result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    except (ValueError,RuntimeError,discord.DiscordException,asyncio.TimeoutError,OSError) as exc:
        if a.journal.exists():
            print(json.dumps({'status':'partial_failure','error_type':type(exc).__name__,'journal':str(a.journal),'instruction':'Do not restart or retry blindly.'},ensure_ascii=False,indent=2));return
        raise
    if result['status']=='applied':
        backup(a.data,a.installer,GUILD,a.snapshot);prepare(a.snapshot,a.rehearsal,GUILD)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
