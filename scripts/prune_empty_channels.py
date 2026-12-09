"""Physical removal of the eleven legacy empty discussion/voice channels.
Only after a compact-runtime upgrade rehearsal and exact operator approval.
Deletion is irreversible: the journal is evidence, not a Discord restore.
"""
import argparse,asyncio,getpass,json,os,sys
from pathlib import Path
import discord
from core import GUILD,load_install
from production import validate_target,verify_revision,blocking_findings
from preflight import inspect,ReadOnlyDesk,lab_is_paused
from recovery import read_json
from runtime_lock import exclusive_runtime
from topology_migration import _plan_hash,_write_private,_norm_overwrites,_fetch_onboarding_safe,_plan_onboarding
from scripts.prune_inventory import message_summary,thread_summary
from scripts.prune_dependencies import build as scan_dependencies

# Fixed first wave; never derive deletion targets from arbitrary report keys.
FIRST_WAVE=('intro','discussion','off','show','after','talks','development','workroom','schools','cct','support')
READ=90
WRITE=660

def targets(inventory,baseline,guild):
    if (inventory.get('guild')!=guild or inventory.get('read_only') is not True
        or baseline.get('guild')!=guild or baseline.get('presentation_only') is not True
        or baseline.get('stage')!='stage1'):
        raise ValueError('Nesouhlasí identita inventury nebo původní migrace.')
    old={x['key']:x for x in baseline['channels'] if x['kind']=='archive_hidden'}
    rows={x['key']:x for x in inventory['channel_candidates']}
    result=[]
    for key in FIRST_WAVE:
        row=rows.get(key);prior=old.get(key)
        if not row or not prior or row['id']!=prior['id']:raise ValueError('Nesouhlasí původní ID: '+key)
        if not row.get('history',{}).get('complete') or row['history'].get('sampled')!=0:
            raise ValueError('Původní historie není prázdná: '+key)
        if not row.get('threads',{}).get('complete') or row['threads'].get('active') or row['threads'].get('archived') or row.get('webhooks')!=0:
            raise ValueError('Původní vlákna/webhooky nejsou prázdné: '+key)
        result.append({'key':key,'id':int(row['id']),'approved_acl':prior['after_overwrites']})
    if len({x['id'] for x in result})!=len(FIRST_WAVE):raise ValueError('Duplicitní cílová ID.')
    return result

async def bounded(coro):return await asyncio.wait_for(coro,timeout=READ)

def referenced_ids(ob,raw,events,invites,rules,welcome,widget):
    ids=set(ob['default_channel_ids'])
    for p in ob['prompts']:
        for o in p['options']:ids.update(o['channel_ids'])
    for key in ('afk_channel_id','system_channel_id','rules_channel_id','public_updates_channel_id','safety_alerts_channel_id','widget_channel_id'):
        if raw.get(key):ids.add(int(raw[key]))
    for e in events:
        if e.channel_id:ids.add(e.channel_id)
    for i in invites:
        if i.channel:ids.add(i.channel.id)
    for r in rules:ids.update(r.exempt_channel_ids)
    for row in welcome.get('welcome_channels',[]):
        ids.add(int(row['channel_id']))
    if widget.get('channel_id'):ids.add(int(widget['channel_id']))
    return ids

async def snapshot(guild,rm,cm,state,rows):
    channels={c.id:c for c in await bounded(guild.fetch_channels())}
    active=await bounded(guild.active_threads())
    hooks=await bounded(guild.webhooks())
    raw=await bounded(guild._state.http.get_guild(guild.id,with_counts=False))
    if int(raw['id'])!=guild.id:raise ValueError('Nesouhlasí REST identita serveru.')
    ob=_plan_onboarding(await _fetch_onboarding_safe(guild),rm,cm,state)
    if not ob['available']:raise ValueError('Nelze ověřit onboarding.')
    events=await bounded(guild.fetch_scheduled_events(with_counts=False))
    invites=await bounded(guild.invites())
    rules=await bounded(guild.fetch_automod_rules())
    welcome={}
    if 'WELCOME_SCREEN_ENABLED' in raw.get('features',[]):
        welcome=await bounded(guild._state.http.get_welcome_screen(guild.id))
    widget={}
    # Discord's raw guild response may contain the widget target even when disabled.
    refs=referenced_ids(ob['before'],raw,events,invites,rules,welcome,widget)
    refs.update(h.channel_id for h in hooks)
    refs.update(cm.values());refs.update(state.values())
    result=[]
    for item in rows:
        key,cid=item['key'],item['id']
        c=channels.get(cid)
        findings=[]
        if cid in refs:findings.append('active_reference')
        if c is None:
            result.append({'key':key,'id':cid,'status':'absent','findings':findings});continue
        if not isinstance(c,(discord.TextChannel,discord.VoiceChannel)):
            findings.append('unexpected_channel_type')
        if _norm_overwrites(c)!=item['approved_acl']:findings.append('acl_drift')
        if any(x.category_id==cid for x in channels.values() if hasattr(x,'category_id')):
            findings.append('has_children')
        h=await message_summary(c)
        threads=await thread_summary(c,active)
        if not h.get('complete') or h.get('sampled')!=0:findings.append('history_not_empty_or_unverified')
        if not threads.get('complete') or threads.get('active') or threads.get('archived'):findings.append('threads_not_empty_or_unverified')
        result.append({'key':key,'id':cid,'name':c.name,'type':int(c.type.value),'parent':c.category_id,
                       'acl':_norm_overwrites(c),'status':'blocked' if findings else 'ready','findings':findings})
    return result

async def run(a,token):
    # Both maps and the copied runtime must have been rehearsed with the new code.
    verify_revision(a.approved_commit)
    validate_target(GUILD,GUILD,a.installer,a.data,a.snapshot,a.rehearsal)
    inventory=read_json(a.inventory);baseline=read_json(a.baseline)
    rows=targets(inventory,baseline,GUILD)
    rm,cm=load_install(a.installer,GUILD)
    state={k:int(v) for k,v in read_json(a.data/'state.json')['objects'].items()}
    dependencies=scan_dependencies(a.data,a.installer,inventory)
    if not dependencies['complete']:raise ValueError('Databázové závislosti nejsou úplně ověřené.')
    ids={x['id'] for x in rows}
    for obj in dependencies['objects']:
        if obj['id'] in ids and (obj['maps'] or obj['db_reference_locations']):
            raise ValueError('Aktivní mapa nebo databázový odkaz na rušený kanál: '+obj['key'])
    desk=ReadOnlyDesk(a.data/'cases.sqlite3',immutable=False)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        guild=await bounded(client.fetch_guild(GUILD))
        if guild.id!=GUILD or guild.owner_id!=a.owner_id or not client.user.bot:
            raise ValueError('Nesouhlasí identita serveru, vlastníka nebo bota.')
        report=await asyncio.wait_for(inspect(client,GUILD,rm,cm,state,desk,lab_paused=lab_is_paused(a.data)),timeout=300)
        blockers=blocking_findings(report)
        if blockers:raise ValueError('Aktuální runtime preflight má blokátory: '+json.dumps(blockers,ensure_ascii=False))
        plan_rows=await snapshot(guild,rm,cm,state,rows)
        plan={'guild':GUILD,'owner_id':guild.owner_id,'commit':a.approved_commit,
              'scope':'eleven-empty-channels-v1','rows':plan_rows}
        plan_hash=_plan_hash(plan)
        blocked=any(x['findings'] for x in plan_rows)
        if a.action=='preview':
            return {**plan,'plan_hash':plan_hash,'status':'blocked' if blocked else 'ready','irreversible':True}
        if blocked or plan_hash!=a.confirm_hash:raise ValueError('Plán se změnil nebo má blokátory; vytvoř nový náhled.')
        if not a.confirm_irreversible or not a.journal:raise ValueError('Chybí výslovné potvrzení nevratnosti nebo nový journal.')
        journal={'plan':plan,'plan_hash':plan_hash,'steps':[],'irreversible':True}
        _write_private(a.journal,journal,initial=True)
        for row in plan_rows:
            if row['status']=='absent':continue
            step={'key':row['key'],'id':row['id'],'status':'pending'}
            journal['steps'].append(step);_write_private(a.journal,journal)
            try:
                # Read live state again just before this specific deletion.
                fresh=await snapshot(guild,rm,cm,state,[next(x for x in rows if x['id']==row['id'])])
                if fresh!=[row]:raise ValueError('Objekt se od potvrzení změnil.')
                c=await bounded(guild.fetch_channel(row['id']))
                print('Odstranění: '+row['key'],file=sys.stderr,flush=True)
                await asyncio.wait_for(c.delete(reason='CYLAB: schválené odstranění prázdného legacy kanálu'),timeout=WRITE)
                try:
                    await bounded(guild.fetch_channel(row['id']))
                except discord.NotFound as exc:
                    if exc.code!=10003:raise
                else:raise RuntimeError('Smazání nebylo potvrzeno.')
                step['status']='verified_absent'
                _write_private(a.journal,journal)
            except Exception as exc:
                step['status']='uncertain';step['error_type']=type(exc).__name__
                _write_private(a.journal,journal)
                return {'status':'partial_failure','last_step':step,'journal':str(a.journal),'instruction':'Read-only preview before any retry.'}
        return {'status':'applied','deleted':sum(x['status']=='verified_absent' for x in journal['steps']),'journal':str(a.journal)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action',choices=('preview','apply'),default='preview')
    for k in ('installer','data','snapshot','rehearsal','inventory','baseline'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    p.add_argument('--approved-commit',required=True)
    p.add_argument('--confirm-hash')
    p.add_argument('--confirm-irreversible',action='store_true')
    p.add_argument('--journal',type=Path)
    a=p.parse_args()
    # Do not race a running bot; final preview and apply are offline runtime operations.
    with exclusive_runtime(a.data):
        result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
