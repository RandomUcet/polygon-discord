"""Retire CYLAB LIVE (two statistics voice channels and their category)."""
import argparse,asyncio,getpass,json,os
from pathlib import Path
import discord
from core import GUILD,load_install
from recovery import read_json,backup,DATABASES
from prepare_upgrade import prepare
from runtime_lock import exclusive_runtime
from topology_migration import _write_private,_norm_overwrites,_fetch_onboarding_safe,_plan_onboarding
from scripts.prune_empty_channels import bounded,WRITE,referenced_ids
from scripts.prune_inventory import message_summary
from scripts.prune_dependencies import scan_db,map_references

KEYS=('members','online','live')

async def inspect(g,rm,cm,state,ids):
    channels={c.id:c for c in await bounded(g.fetch_channels())}
    raw=await bounded(g._state.http.get_guild(g.id,with_counts=False))
    if int(raw['id'])!=g.id:raise ValueError('Nesouhlasí identita serveru.')
    ob=_plan_onboarding(await _fetch_onboarding_safe(g),rm,cm,state)
    if not ob['available']:raise ValueError('Nelze načíst onboarding.')
    welcome={}
    if 'WELCOME_SCREEN_ENABLED' in raw.get('features',[]):
        welcome=await bounded(g._state.http.get_welcome_screen(g.id))
    refs=referenced_ids(ob['before'],raw,await bounded(g.fetch_scheduled_events(with_counts=False)),
                        await bounded(g.invites()),await bounded(g.fetch_automod_rules()),welcome,{})
    refs.update(h.channel_id for h in await bounded(g.webhooks()))
    refs.update(t.parent_id for t in await bounded(g.active_threads()))
    if refs & set(ids.values()):raise ValueError('Statistické kanály mají aktivní odkaz.')
    children={c.id for c in channels.values() if getattr(c,'category_id',None)==ids['live']}
    if children-set(ids.values()):raise ValueError('CYLAB LIVE obsahuje další kanály.')
    rows=[]
    for key in KEYS:
        c=channels.get(ids[key])
        if c is None:
            rows.append({'key':key,'id':ids[key],'status':'absent'});continue
        if key=='live':
            if not isinstance(c,discord.CategoryChannel) or 'CYLAB LIVE' not in c.name:
                raise ValueError('Nečekaná statistická kategorie.')
        else:
            if not isinstance(c,discord.VoiceChannel) or c.category_id!=ids['live']:
                raise ValueError('Nečekaný statistický kanál: '+key)
            if not (c.name.startswith('👥') if key=='members' else c.name.startswith('🟢')):
                raise ValueError('Nečekaný název: '+key)
            h=await message_summary(c)
            if not h.get('complete') or h.get('sampled')!=0:raise ValueError('Statistický kanál není prokazatelně prázdný: '+key)
        rows.append({'key':key,'id':c.id,'name':c.name,'acl':_norm_overwrites(c),'status':'ready'})
    return rows

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    path=a.data/'state.json'
    local=read_json(path)
    if local['guild']!=GUILD:raise ValueError('Nesouhlasí runtime.')
    state={k:int(v) for k,v in local['objects'].items()}
    if not all(k in state for k in KEYS):raise ValueError('Chybí původní ID statistiky.')
    ids={k:state[k] for k in KEYS}
    if len(set(ids.values()))!=3:raise ValueError('Kolize ID.')
    wanted={str(v) for v in ids.values()}
    other={k:v for k,v in local['objects'].items() if k not in KEYS}
    for obj in (other,read_json(a.installer/'state'/f'{GUILD}.json'),read_json(a.installer/'state'/f'{GUILD}-server.json')):
        if list(map_references(obj,wanted)):raise ValueError('Statistika má jiný uložený odkaz.')
    for name in DATABASES:
        d=scan_db(a.data/name,wanted)
        if not d['complete'] or d['references']:raise ValueError('Databázový odkaz nebo neúplná kontrola: '+name)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        g=await bounded(client.fetch_guild(GUILD))
        if g.id!=GUILD or g.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Nesouhlasí server/vlastník/bot.')
        rows=await inspect(g,rm,cm,state,ids)
        for row in rows:print(row['key']+': '+row.get('name','již odstraněno'),flush=True)
        if input('Ověř, že ve statistických kanálech nikdo není. Pro NEVRATNÉ odstranění napiš SMAZAT LIVE: ').strip()!='SMAZAT LIVE':
            return {'status':'cancelled'}
        journal={'guild':GUILD,'state_before':local,'rows':rows,'steps':[]}
        _write_private(a.journal,journal,initial=True)
        for row in rows:
            if row['status']=='absent':continue
            step={'key':row['key'],'id':row['id'],'status':'pending'}
            journal['steps'].append(step);_write_private(a.journal,journal)
            try:
                fresh=await inspect(g,rm,cm,state,ids)
                current=next(x for x in fresh if x['key']==row['key'])
                if current!=row:raise ValueError('Objekt se změnil.')
                if row['key']=='live' and any(x['status']!='absent' for x in fresh if x['key']!='live'):
                    raise ValueError('Kategorie ještě obsahuje statistické kanály.')
                c=await bounded(g.fetch_channel(row['id']))
                await asyncio.wait_for(c.delete(reason='CYLAB: nahrazení statistických kanálů Identity & Presence'),timeout=WRITE)
                try:await bounded(g.fetch_channel(row['id']))
                except discord.NotFound as exc:
                    if exc.code!=10003:raise
                else:raise ValueError('Smazání nebylo potvrzeno.')
                step['status']='verified_absent';_write_private(a.journal,journal)
                print('Odstraněno: '+row['key'],flush=True)
            except Exception as exc:
                step.update(status='uncertain',error_type=type(exc).__name__);_write_private(a.journal,journal)
                return {'status':'partial_failure','last_step':step,'journal':str(a.journal)}
        if any(x['status']!='absent' for x in await inspect(g,rm,cm,state,ids)):
            raise ValueError('Statistika stále existuje.')
        if read_json(path)!=local:raise ValueError('Runtime se změnil.')
        _write_private(path,{**local,'objects':other})
        return {'status':'applied','removed':len(KEYS),'journal':str(a.journal)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('installer','data','journal','snapshot','rehearsal'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    a=p.parse_args()
    for path in (a.journal,a.snapshot,a.rehearsal):
        if path.exists():p.error('Zvol nový soubor nebo adresář: '+str(path))
    with exclusive_runtime(a.data):
        result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    if result['status']=='applied':
        backup(a.data,a.installer,GUILD,a.snapshot)
        prepare(a.snapshot,a.rehearsal,GUILD)
        result.update(snapshot=str(a.snapshot),rehearsal=str(a.rehearsal))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
