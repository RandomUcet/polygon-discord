"""Plan or execute retirement of empty legacy roles from the original installer map.
Read-only by default. Exact plan hash and interactive approval required for deletion.
"""
import argparse,asyncio,getpass,json,os
from pathlib import Path
import discord
from core import GUILD,load_install,ROLE_KEYS
from recovery import read_json,backup
from prepare_upgrade import prepare
from production import verify_revision
from runtime_lock import exclusive_runtime
from role_names import matches_role_name
from scripts.prune_roles import OBSOLETE,SEPARATORS,snapshot
from scripts.prune_dependencies import build
from scripts.prune_empty_channels import bounded,WRITE
from topology_migration import ACTIVE_ROLE_CATALOG,_write_private,_plan_hash

def candidates(report,rm):
    if report.get('guild')!=GUILD or report.get('read_only') is not True or report.get('membership_complete') is not True:
        raise ValueError('Inventura není úplná nebo neodpovídá serveru.')
    rows=[];skipped=[]
    for row in report['roles']:
        key=row.get('key')
        if key not in OBSOLETE|SEPARATORS:continue
        if key in ROLE_KEYS or key in ACTIVE_ROLE_CATALOG:raise ValueError('Aktivní role: '+key)
        if rm.get(key)!=row['id']:raise ValueError('Změněná mapa role: '+key)
        if not matches_role_name(key,row['name']) or row['managed'] or row['permission_mask'] or row['acl'] or row['holders']!=0:
            skipped.append({'key':key,'reason':'protected_or_assigned'});continue
        rows.append({'key':key,'id':row['id'],'name':row['name'],'original_holders':0})
    return sorted(rows,key=lambda x:x['key']),skipped

def eligible_dependencies(rows,report):
    if not report['complete']:raise ValueError('Neúplná databázová kontrola.')
    byid={r['id']:r for r in report['objects']}
    ready=[];skipped=[]
    for row in rows:
        d=byid[row['id']]
        # The exact existing installer role-map entry is the one reference this tool reconciles.
        other=[m for m in d['maps'] if (m['file'],m['path'])!=('roles',row['key'])]
        if d['db_reference_locations'] or other:
            skipped.append({'key':row['key'],'reason':'database_or_other_map_reference'})
        else:ready.append(row)
    return ready,skipped

def review_previous(journal,inventory,current):
    """Only continue the exact original approved candidate set after verified progress.
    Never repair a stale map or assume the pending delete failed.
    """
    plan=journal['plan']
    if plan.get('guild')!=GUILD or plan.get('scope')!='unassigned-legacy-role-retirement-v1':
        raise ValueError('Nesouhlasí původní journal.')
    prior=plan['rows']
    bykey={r['key']:r for r in prior}
    if len(bykey)!=len(prior):raise ValueError('Duplicitní původní plán.')
    before={k:int(v) for k,v in journal['original_map'].items()}
    live={r['id']:r for r in inventory['roles']}
    if inventory.get('guild')!=GUILD or inventory.get('read_only') is not True or inventory.get('membership_complete') is not True:
        raise ValueError('Nová inventura není úplná.')
    done=[]
    for n,step in enumerate(journal['steps']):
        if n>=len(prior) or (step['key'],step['id'])!=(prior[n]['key'],prior[n]['id']):
            raise ValueError('Nesouhlasí pořadí původního journalu.')
        key,rid=step['key'],step['id']
        if before.get(key)!=rid:raise ValueError('Původní mapa neodpovídá journalu.')
        if step['status']=='reconciled':
            if rid in live or key in current:raise ValueError('Již dokončená role se znovu objevila: '+key)
            before.pop(key);done.append(key)
        elif step['status'] in ('pending','verified_absent'):
            if n!=len(journal['steps'])-1:raise ValueError('Neúplný krok není poslední.')
            if rid not in live:
                raise ValueError('Neúplný krok: role již na Discordu chybí, je nutná samostatná kontrola mapy: '+key)
            if step['status']=='verified_absent':raise ValueError('Rozpor s ověřeným smazáním: '+key)
            if current.get(key)!=rid:raise ValueError('Neúplný krok má změněnou mapu: '+key)
        else:raise ValueError('Neznámý stav původního journalu.')
    if before!=current:raise ValueError('Instalační mapa se mimo dokončené kroky změnila.')
    for row in prior[len(done):]:
        if row['id'] not in live or current.get(row['key'])!=row['id']:
            raise ValueError('Nevysvětlená změna zbývající role: '+row['key'])
    return {r['id'] for r in prior[len(done):]},done

async def run(a,token):
    rm,cm=load_install(a.installer,GUILD)
    role_path=a.installer/'state'/f'{GUILD}.json'
    original=read_json(role_path)
    local=read_json(a.data/'state.json')
    if local['guild']!=GUILD:raise ValueError('Nesouhlasí runtime.')
    state={k:int(v) for k,v in local['objects'].items()}
    inventory=read_json(a.inventory)
    rows,skipped=candidates(inventory,rm)
    previous_done=[]
    if a.previous_journal:
        remaining,previous_done=review_previous(read_json(a.previous_journal),inventory,rm)
        rows=[r for r in rows if r['id'] in remaining]
        print('DŘÍVE DOKONČENO: '+str(len(previous_done)),flush=True)
    deps=build(a.data,a.installer,{'guild':GUILD,'read_only':True,'channel_candidates':[],'role_candidates':rows})
    rows,extra=eligible_dependencies(rows,deps);skipped+=extra
    prospective={k:v for k,v in rm.items() if k not in {r['key'] for r in rows}}
    async with discord.Client(intents=discord.Intents.none()) as client:
        await bounded(client.login(token))
        guild=await bounded(client.fetch_guild(GUILD))
        if guild.id!=GUILD or guild.owner_id!=a.owner_id or not client.user.bot:raise ValueError('Nesouhlasí identita.')
        live=await snapshot(guild,client.user.id,prospective,cm,state,rows,False)
        ready=[r for r in live if r['status']=='ready' and not r['findings']]
        skipped.extend({'key':r['key'],'reason':','.join(r['findings']) or r['status']} for r in live if r not in ready)
        plan={'guild':GUILD,'scope':'unassigned-legacy-role-retirement-v1','rows':ready,'skipped':skipped}
        digest=_plan_hash(plan)
        for r in ready:print('ODSTRANIT '+r['name'])
        for r in skipped:print('ZACHOVAT '+r['key']+' | '+r['reason'])
        if not a.apply:return {'status':'preview','delete_count':len(ready),'skipped_count':len(skipped),'plan_hash':digest}
        if not ready:return {'status':'nothing_to_do'}
        if a.confirm_hash!=digest or a.journal is None:raise ValueError('Chybí přesné potvrzení plánu nebo journal.')
        if input('Napiš UKLID ROLI pro nevratné smazání uvedených rolí: ').strip()!='UKLID ROLI':return {'status':'cancelled'}
        journal={'plan':plan,'original_map':original,'steps':[]}
        _write_private(a.journal,journal,initial=True)
        current=dict(original)
        for row in ready:
            # Pace live checks rather than repeatedly exhausting a Discord route bucket.
            if journal['steps']:await asyncio.sleep(2)
            key=row['key'];rid=row['id']
            step={'key':key,'id':rid,'status':'pending','phase':'check_local_state'}
            journal['steps'].append(step);_write_private(a.journal,journal)
            try:
                if read_json(role_path)!=current or read_json(a.data/'state.json')!=local:
                    raise ValueError('Lokální mapy změněny.')
                step['phase']='check_live_dependencies';_write_private(a.journal,journal)
                expected=next(r for r in rows if r['key']==key)
                fresh=await snapshot(guild,client.user.id,prospective,cm,state,[expected],False)
                normalize=lambda r:{k:v for k,v in r.items() if k!='position'}
                if len(fresh)!=1 or normalize(fresh[0])!=normalize(row):
                    step['live_findings']=fresh[0].get('findings',[]) if len(fresh)==1 else ['unexpected_snapshot_size']
                    raise ValueError('Role se změnila.')
                step['phase']='check_role_identity';_write_private(a.journal,journal)
                role=next((r for r in await bounded(guild.fetch_roles()) if r.id==rid),None)
                if role is None or role.name!=row['name'] or role.managed or role.permissions.value or role.tags is not None:
                    raise ValueError('Role se změnila.')
                step['phase']='delete_requested';_write_private(a.journal,journal)
                await asyncio.wait_for(role.delete(reason='CYLAB: schválené odstranění prázdné původní role'),WRITE)
                step['phase']='verify_absence';_write_private(a.journal,journal)
                if any(r.id==rid for r in await bounded(guild.fetch_roles())):raise ValueError('Smazání neověřeno.')
                step['status']='verified_absent';step['phase']='reconcile_map';_write_private(a.journal,journal)
                if read_json(role_path)!=current:raise ValueError('Mapa změněna po smazání.')
                current.pop(key);_write_private(role_path,current)
                step['status']='reconciled';step['phase']='complete';_write_private(a.journal,journal)
                print('HOTOVO '+key,flush=True)
            except Exception as exc:
                step['error_type']=type(exc).__name__
                if isinstance(exc,ValueError) and str(exc) in (
                    'Lokální mapy změněny.','Role se změnila.','Smazání neověřeno.',
                    'Mapa změněna po smazání.','Aktuální členství nelze úplně ověřit.',
                    'Onboarding nelze ověřit.','Role bota nelze ověřit.',
                    'Identita bota není ověřená.','Bot nemá správu rolí.'):
                    step['diagnostic']=str(exc)
                _write_private(a.journal,journal)
                return {'status':'partial_failure','journal':str(a.journal),'last_step':step}
        load_install(a.installer,GUILD)
        return {'status':'applied','deleted':len(ready),'journal':str(a.journal),'requires_fresh_rehearsal':True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('installer','data','inventory'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--owner-id',type=int,required=True)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--previous-journal',type=Path,help='Původní částečně dokončená migrace; pouze ověření, žádné automatické opravy.')
    p.add_argument('--approved-commit')
    for key in ('backup','snapshot','rehearsal'):p.add_argument('--'+key,type=Path)
    p.add_argument('--confirm-hash')
    p.add_argument('--journal',type=Path)
    a=p.parse_args()
    if a.apply:
        if not a.approved_commit or not all((a.backup,a.snapshot,a.rehearsal,a.journal,a.confirm_hash)):
            p.error('Apply vyžaduje ověřený commit, zálohu, nový snapshot, rehearsal, journal a hash.')
        verify_revision(a.approved_commit)
        for path in (a.backup,a.snapshot,a.rehearsal,a.journal):
            if path.exists():p.error('Zvol nové cesty pro všechny důkazní soubory.')
        if len({p.resolve() for p in (a.backup,a.snapshot,a.rehearsal,a.journal)})!=4:p.error('Cesty se nesmějí opakovat.')
        backup(a.data,a.installer,GUILD,a.backup)
        with exclusive_runtime(a.data):
            result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    else:
        result=asyncio.run(run(a,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    if a.apply and result['status']=='applied':
        backup(a.data,a.installer,GUILD,a.snapshot)
        prepare(a.snapshot,a.rehearsal,GUILD)
        result['snapshot']=str(a.snapshot)
        result['rehearsal']=str(a.rehearsal)
        result['requires_fresh_rehearsal']=False
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
