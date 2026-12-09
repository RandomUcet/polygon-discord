"""Physical reduction of reviewed obsolete CYLAB roles. No implicit privilege migration.
The first wave is an explicit allowlist, with a separate opt-in for assigned separators.
Deleting a Discord role is irreversible under its original ID.
"""
import argparse,asyncio,getpass,json,os,sys
from pathlib import Path
import discord
from core import GUILD,load_install,ROLE_KEYS
from role_names import matches_role_name
from production import validate_target,verify_revision,blocking_findings
from preflight import inspect,ReadOnlyDesk,lab_is_paused
from recovery import read_json
from runtime_lock import exclusive_runtime
from topology_migration import _plan_hash,_write_private,_norm_overwrites,_fetch_onboarding_safe,_plan_onboarding
from scripts.prune_inventory import holders
from scripts.prune_dependencies import build as scan_dependencies
from scripts.prune_empty_channels import bounded,WRITE

# Fixed keys from the reviewed live inventory. Lab Builder is deliberately retained.
SEPARATORS=frozenset(('── AFFILIATION ──','── GOVERNANCE ──','── HISTORY ──',
    '── RECOGNITION ──','── SPECIALIZATION ──','── SUBSCRIPTIONS ──','── SYSTEM ──','── TEAMS ──'))
OBSOLETE=frozenset(('Alumni','Bug Hunter','CTF Champion','Career Starter','Cryptography',
    'CzechCybertron 2027','DFIR','Data Engineering','Data Science','Digital Privacy',
    'Electronics & IoT','GRC & Compliance','Game Development','Industry Representative',
    'Knowledge Author','Machine Learning','Notify · CzechCybertron','Notify · Lab Updates',
    'Notify · Open Source','Notify · Opportunities','Notify · Surveys','Notify · Workshops & Talks',
    'Partner','Pioneer','Pizza Division','Polygon Fellow','Project Management','Researcher',
    'Robotics','School Representative','Space Technology','System Administration','Technology Law',
    'Technology Policy','Telecommunications','Threat Intelligence','UI/UX Design','Virtualization','Web Development'))

def targets(inventory,role_map,allow_assigned_separators):
    if inventory.get('guild')!=GUILD or inventory.get('read_only') is not True or inventory.get('member_inventory_complete') is not True:
        raise ValueError('Inventura členství není úplná nebo neodpovídá serveru.')
    rows=[]
    for row in inventory['role_candidates']:
        key=row['key']
        if key not in OBSOLETE|SEPARATORS:continue
        if key in role_map:continue  # retained by new runtime, not a deletion target
        if key in ROLE_KEYS:raise ValueError('Runtime stále vyžaduje roli: '+key)
        if row.get('acl_channels') or row.get('holders') is None:raise ValueError('Nevyřešená původní ACL/členství: '+key)
        if set(row.get('findings',[]))-{'source_reference','assigned_to_members'}:
            raise ValueError('Nevyřešené původní závislosti: '+key)
        if row['holders'] and (key not in SEPARATORS or not allow_assigned_separators):continue
        rows.append({'key':key,'id':int(row['id']),'name':row['name'],'original_holders':row['holders']})
    if len({x['id'] for x in rows})!=len(rows) or len({x['key'] for x in rows})!=len(rows):
        raise ValueError('Duplicitní cílová role.')
    if set(x['id'] for x in rows)&set(role_map.values()):raise ValueError('Rušené ID má jiný aktivní klíč.')
    return sorted(rows,key=lambda x:x['key'])

async def read_onboarding_with_retry(guild,delays=(5,15,30)):
    """Retry only a failed read; never treat an unavailable response as empty."""
    for attempt in range(len(delays)+1):
        result=await _fetch_onboarding_safe(guild,timeout=90)
        if result is not None:return result
        if attempt<len(delays):
            print('Onboarding dočasně neověřen; opakuji pouze čtení ('+str(attempt+1)+').',file=sys.stderr,flush=True)
            await asyncio.sleep(delays[attempt])
    raise ValueError('Onboarding nelze ověřit.')

async def snapshot(guild,bot_id,rm,cm,state,rows,allow_assigned_separators):
    roles={r.id:r for r in await bounded(guild.fetch_roles())}
    channels=await bounded(guild.fetch_channels())
    member=await bounded(guild.fetch_member(bot_id))
    raw=getattr(member,'_roles',None)
    if raw is None or member.id!=bot_id or not member.bot:raise ValueError('Identita bota není ověřená.')
    ids=set(raw)|{guild.id}
    if not ids<=roles.keys():raise ValueError('Role bota nelze ověřit.')
    rank=lambda r:(r.position,-r.id)
    top=max((roles[x] for x in ids),key=rank)
    mask=0
    for rid in ids:mask|=roles[rid].permissions.value
    p=discord.Permissions(mask)
    if not (p.administrator or p.manage_roles):raise ValueError('Bot nemá správu rolí.')
    members=await holders(guild,roles)
    if not members['complete']:raise ValueError('Aktuální členství nelze úplně ověřit.')
    ob=_plan_onboarding(await read_onboarding_with_retry(guild),rm,cm,state)
    if not ob['available']:raise ValueError('Onboarding nelze ověřit.')
    refs=set(rm.values())
    for prompt in ob['before']['prompts']:
        for opt in prompt['options']:refs.update(opt['role_ids'])
    for c in channels:
        refs.update(x['id'] for x in _norm_overwrites(c) if x['type']=='role')
    for rule in await bounded(guild.fetch_automod_rules()):refs.update(rule.exempt_role_ids)
    # Managed roles and roles with tags (integration, linked connection, subscription, etc.) are never removed.
    result=[]
    for row in rows:
        key,rid=row['key'],row['id']
        r=roles.get(rid);issues=[]
        if rid in refs:issues.append('active_reference')
        if r is None:
            result.append({'key':key,'id':rid,'status':'absent','findings':issues});continue
        count=members['counts'].get(rid,0)
        if r.name!=row['name'] or not matches_role_name(key,r.name):issues.append('identity_changed')
        if r.managed or r.permissions.value or getattr(r,'tags',None) is not None or rid==guild.id or rid in ids:
            issues.append('protected_or_privileged')
        if rank(r)>=rank(top):issues.append('above_bot')
        if count!=row['original_holders']:issues.append('membership_changed')
        if count and (key not in SEPARATORS or not allow_assigned_separators):issues.append('assigned_role')
        result.append({'key':key,'id':rid,'name':r.name,'holders':count,'position':r.position,
                       'permissions':r.permissions.value,'status':'blocked' if issues else 'ready','findings':issues})
    return result

async def run(a,token):
    verify_revision(a.approved_commit)
    validate_target(GUILD,GUILD,a.installer,a.data,a.snapshot,a.rehearsal)
    inventory=read_json(a.inventory)
    rm,cm=load_install(a.installer,GUILD)
    rows=targets(inventory,rm,a.allow_assigned_separators)
    if not rows:raise ValueError('Žádná schválená role nebyla odstraněna z nové mapy.')
    state={k:int(v) for k,v in read_json(a.data/'state.json')['objects'].items()}
    dependencies=scan_dependencies(a.data,a.installer,inventory)
    if not dependencies['complete']:raise ValueError('Databázové závislosti nejsou úplně ověřené.')
    ids={x['id'] for x in rows}
    for obj in dependencies['objects']:
        if obj['id'] in ids and (obj['maps'] or obj['db_reference_locations']):
            raise ValueError('Aktivní mapa nebo databázový odkaz na rušenou roli: '+obj['key'])
    desk=ReadOnlyDesk(a.data/'cases.sqlite3',immutable=False)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        guild=await bounded(client.fetch_guild(GUILD))
        if guild.id!=GUILD or guild.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Identita nesouhlasí.')
        report=await asyncio.wait_for(inspect(client,GUILD,rm,cm,state,desk,lab_paused=lab_is_paused(a.data)),timeout=300)
        blockers=blocking_findings(report)
        if blockers:raise ValueError('Runtime preflight: '+json.dumps(blockers,ensure_ascii=False))
        plan_rows=await snapshot(guild,client.user.id,rm,cm,state,rows,a.allow_assigned_separators)
        plan={'guild':GUILD,'owner_id':guild.owner_id,'commit':a.approved_commit,'scope':'reviewed-role-retirement-v1',
              'allow_assigned_separators':a.allow_assigned_separators,'rows':plan_rows}
        ph=_plan_hash(plan);blocked=any(x['findings'] for x in plan_rows)
        if a.action=='preview':
            return {**plan,'plan_hash':ph,'status':'blocked' if blocked else 'ready','irreversible':True}
        if blocked or ph!=a.confirm_hash or not a.confirm_irreversible or not a.journal:
            raise ValueError('Plán se změnil, má blokátory nebo chybí potvrzení.')
        journal={'plan':plan,'plan_hash':ph,'steps':[],'irreversible':True}
        _write_private(a.journal,journal,initial=True)
        for row in plan_rows:
            if row['status']=='absent':continue
            step={'key':row['key'],'id':row['id'],'status':'pending'}
            journal['steps'].append(step);_write_private(a.journal,journal)
            try:
                fresh=await snapshot(guild,client.user.id,rm,cm,state,[next(x for x in rows if x['id']==row['id'])],a.allow_assigned_separators)
                # Positions change naturally as earlier roles are deleted. Identity and all other facts must match.
                if [{k:v for k,v in x.items() if k!='position'} for x in fresh]!=[{k:v for k,v in row.items() if k!='position'}]:
                    raise ValueError('Role se od potvrzení změnila.')
                r=next((x for x in await bounded(guild.fetch_roles()) if x.id==row['id']),None)
                if r is None or r.name!=row['name'] or r.permissions.value or r.managed or r.tags is not None:
                    raise ValueError('Identita nebo práva role se změnila.')
                print('Odstranění role: '+row['key'],file=sys.stderr,flush=True)
                await asyncio.wait_for(r.delete(reason='CYLAB: schválená redukce nepotřebné role'),timeout=WRITE)
                if any(x.id==row['id'] for x in await bounded(guild.fetch_roles())):
                    raise RuntimeError('Smazání nebylo potvrzeno.')
                step['status']='verified_absent';_write_private(a.journal,journal)
            except Exception as exc:
                step['status']='uncertain';step['error_type']=type(exc).__name__;_write_private(a.journal,journal)
                return {'status':'partial_failure','last_step':step,'journal':str(a.journal)}
        return {'status':'applied','deleted':sum(x['status']=='verified_absent' for x in journal['steps']),'journal':str(a.journal)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action',choices=('preview','apply'),default='preview')
    for k in ('installer','data','snapshot','rehearsal','inventory'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    p.add_argument('--approved-commit',required=True)
    p.add_argument('--allow-assigned-separators',action='store_true')
    p.add_argument('--confirm-hash')
    p.add_argument('--confirm-irreversible',action='store_true')
    p.add_argument('--journal',type=Path)
    a=p.parse_args()
    with exclusive_runtime(a.data):
        result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
