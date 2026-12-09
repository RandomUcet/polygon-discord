"""CYLAB community reform: read-only live topology, ACL & onboarding migration preview.

No Discord writes, no gateway, no member enumeration, no token in output.
Delegates full before/after diff, 94-role audit, native onboarding reconciliation
and backup reconciliation to topology_migration.py.
"""
import argparse,asyncio,getpass,json,os
from pathlib import Path
from runtime_lock import exclusive_runtime
import discord
from core import GUILD,load_install,snowflake,PUBLISH
from community_roles import ALLOWED
from topology_migration import (
    PUBLIC_LAYOUT,REDIRECTS,PRIVATE_KEYS,BASE_MOD,MANAGER,NEVER_MANAGER,KEEP,
    plan_migration,apply_migration,reconcile_migration,rollback_migration,
    format_plan_summary,_fetch_onboarding_safe,permission_projection,_norm_overwrites,presentation_plan,
)

async def member_coverage(guild,role_map,role_ids,*,max_members=20000,page_size=1000):
    """Read-only aggregate evidence, no member IDs/names in the result.
    Discord REST List Guild Members requires the privileged GUILD_MEMBERS
    entitlement. Do not silently substitute cache or a partial list.
    """
    report={'complete':False,'ready_for_review':False,'scanned':0,'bots':0,'pending':0,
            'owner':0,'community':0,'missing_community':0,'issue':None}
    rid=role_map.get('Community')
    if not rid or rid not in role_ids or rid==guild.id:
        report['issue']='community_role_unavailable';return report
    getter=getattr(getattr(getattr(guild,'_state',None),'http',None),'get_members',None)
    if not callable(getter):
        report['issue']='member_inventory_unavailable';return report
    after=0
    try:
        while True:
            rows=await asyncio.wait_for(getter(guild.id,page_size,after or None),timeout=20)
            if not isinstance(rows,list) or len(rows)>page_size:raise ValueError('invalid member page')
            if not rows:break
            for row in rows:
                user=row['user'];uid=int(user['id']);ids={int(x) for x in row['roles']}
                if uid<=after or not ids<=role_ids or report['scanned']>=max_members:raise ValueError('invalid or incomplete inventory')
                after=uid;report['scanned']+=1
                if user.get('bot',False):report['bots']+=1
                elif uid==guild.owner_id:report['owner']+=1
                elif row.get('pending',False):report['pending']+=1
                elif rid in ids:report['community']+=1
                else:report['missing_community']+=1
            if len(rows)<page_size:break
    except (discord.HTTPException,asyncio.TimeoutError,TypeError,ValueError,KeyError,AttributeError) as exc:
        report['issue']='member_inventory_unverified:'+type(exc).__name__
        return report
    if report['owner']!=1:
        report['issue']='owner_missing_from_inventory';return report
    report['complete']=True
    report['ready_for_review']=report['missing_community']==0
    # This is a point-in-time scan, not approval of ACLs or proof that
    # membership cannot change before the migration.
    return report

def role_plan(role_map,roles,channels):
    out=[]
    for key in ('Administrator','Community Manager','Moderator'):
        role=roles.get(role_map.get(key))
        if role is None:
            out.append({'role':key,'status':'missing'});continue
        desired=MANAGER if key=='Community Manager' else BASE_MOD if key=='Moderator' else None
        current={name for name,enabled in role.permissions if enabled}
        item={'role':key,'id':role.id,'position':role.position,'managed':role.managed,
              'current':sorted(current),'status':'review'}
        if desired is not None:
            item.update(add=sorted(desired-current),review_extra=sorted(current-desired))
        out.append(item)
    profile=[]
    for key in sorted(ALLOWED|{'Community'}):
        rid=role_map.get(key)
        if rid is None:continue
        role=roles.get(rid)
        if role is None:
            profile.append({'role':key,'id':rid,'issues':['missing']});continue
        issues=[]
        if role.permissions.value:issues.append('nonzero_global_permissions')
        if role.managed:issues.append('managed_role')
        affected=[c.id for c in channels.values() if any(
            o['type']=='role' and o['id']==rid and (o['allow'] or o['deny']) for o in _norm_overwrites(c))]
        if affected:issues.append('channel_overwrites')
        if issues:profile.append({'role':key,'id':rid,'issues':issues,'channel_ids':affected})
    ranks={x['role']:x['position'] for x in out if 'position' in x}
    order_ok=all(k in ranks for k in ('Administrator','Community Manager','Moderator')) and ranks['Administrator']>ranks['Community Manager']>ranks['Moderator']
    return {'governance':out,'hierarchy_position_ok':order_ok,'profile_findings':profile}

def channel_plan(mapped,state,channels):
    result=[]
    for section,keys in PUBLIC_LAYOUT.items():
        for key in keys:
            cid=mapped.get(key)
            c=channels.get(cid)
            result.append({'key':key,'id':cid,'section':section,'name':getattr(c,'name',None),
                           'status':'keep' if c else 'missing'})
    for key,target in REDIRECTS.items():
        cid=mapped.get(key);c=channels.get(cid)
        tid=state.get('panel') if target=='panel' else mapped.get(target)
        destination=channels.get(tid)
        result.append({'key':key,'id':cid,'name':getattr(c,'name',None),
                       'target_key':target,'target_id':tid,
                       'status':'archive_candidate' if c and destination else 'blocked_missing_endpoint'})
    protected=set(mapped.values())|{v for k,v in state.items() if k in ('panel','cases','cases_archive','ticketlog','live','members','online','voice_category','voice_entry','audit_category')}
    # Never infer that unknown channels are safe to delete. Do not output private ticket names.
    return {'mapped_public':result,'keep_count':len(KEEP),'archive_candidate_count':sum(x['status']=='archive_candidate' for x in result),
            'untouched_channel_count':sum(cid not in {x['id'] for x in result} for cid in channels),
            'unmapped_channel_count':sum(cid not in protected for cid in channels),
            'protected_private_keys':sorted(PRIVATE_KEYS),'delete_count':0}

async def collect(
    gid,installer,data,token,*,
    action='preview',stage='stage1',reconcile_backup=None,
    compact=True,hide_secondary=False,lab_enabled=False,include_role_colors=False,include_channel_style=False,
    confirm_hash=None,owner_id=None,backup_path=None,
    existing_members_reviewed=False,verification_active=False,confirm_rollback=False,check_members=False,presentation_only=False,resume_from=None,
):
    if gid==GUILD and action in ('apply','rollback') and (not presentation_only or stage!='stage1' or not compact):
        raise ValueError('Produkční zápisy povoleny pouze v omezeném režimu --presentation-only, fáze 1.')
    if resume_from is not None and (action!='apply' or not presentation_only):raise ValueError('Pokračování vyžaduje --action apply a --presentation-only.')
    if presentation_only and (stage!='stage1' or not compact):raise ValueError('Prezentace vyžaduje kompaktní fázi 1.')
    mapped,channel_ids=load_install(installer,gid)
    state=json.loads((data/'state.json').read_text())
    if state['guild']!=gid:raise ValueError('Runtime guild mismatch.')
    state={k:snowflake(v) for k,v in state['objects'].items()}
    async with discord.Client(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),timeout=20)
        g=await asyncio.wait_for(client.fetch_guild(gid),timeout=15)
        if g.id!=gid or not client.user.bot:raise ValueError('Guild or bot identity mismatch.')
        if reconcile_backup is not None or action=='verify':
            target_b=reconcile_backup or backup_path
            if target_b is None:raise ValueError('Zadej --backup / --reconcile cestu k záloze.')
            return await reconcile_migration(g,target_b)
        if action=='rollback':
            if not confirm_rollback or not backup_path or not owner_id:
                raise ValueError('Rollback vyžaduje --backup, --owner-id a --confirm-rollback.')
            if presentation_only and not json.loads(backup_path.read_text()) .get('presentation_only'):raise ValueError('Záloha nepatří omezené migraci prezentace.')
            return await rollback_migration(g,owner_id,backup_path)
        if action=='apply':
            if not confirm_hash or not owner_id or not backup_path:
                raise ValueError('Apply vyžaduje --confirm-hash, --owner-id a --backup.')
            if stage=='stage2':
                fresh_ids={r.id for r in await asyncio.wait_for(g.fetch_roles(),timeout=20)}
                coverage=await member_coverage(g,mapped,fresh_ids)
                if not existing_members_reviewed or not coverage['ready_for_review']:
                    raise ValueError('Fáze 2 vyžaduje úplnou kontrolu stávajících členů a potvrzení vlastníka.')
            catalog_path=installer/'roles.json' if (installer/'roles.json').is_file() else None
            return await apply_migration(
                g,owner_id,client.user.id,mapped,channel_ids,state,backup_path,
                expected_plan_hash=confirm_hash,stage=stage,
                existing_members_reviewed=existing_members_reviewed,
                verification_active=verification_active,
                catalog_path=catalog_path,lab_enabled=lab_enabled,
                compact=compact,hide_secondary=hide_secondary,
                include_role_colors=include_role_colors,include_channel_style=include_channel_style,presentation_only=presentation_only,resume_from=resume_from,
            )
        roles={r.id:r for r in await asyncio.wait_for(g.fetch_roles(),timeout=20)}
        channels={c.id:c for c in await asyncio.wait_for(g.fetch_channels(),timeout=20)}
        member=await asyncio.wait_for(g.fetch_member(client.user.id),timeout=15)
        if member.id!=client.user.id or not member.bot:raise ValueError('Bot membership mismatch.')
        onboarding=await _fetch_onboarding_safe(g)
        raw=getattr(member,'_roles',None)
        if raw is None:raise ValueError('Role bota nelze ověřit.')
        bot_ids=set(raw)|{gid}
        if not bot_ids<=roles.keys():raise ValueError('Role bota chybí v aktuálním snímku.')
        bot_top=max(roles[rid].position for rid in bot_ids)
        catalog_path=installer/'roles.json' if (installer/'roles.json').is_file() else None
        coverage=await member_coverage(g,mapped,set(roles)) if check_members or stage=='stage2' else None
        reviewed=bool(existing_members_reviewed and coverage and coverage['ready_for_review'])
        migration=plan_migration(
            gid,bot_top,mapped,channel_ids,state,roles,channels,onboarding,
            stage=stage,existing_members_reviewed=reviewed,catalog_path=catalog_path,
            lab_enabled=lab_enabled,compact=compact,hide_secondary=hide_secondary,
            include_role_colors=include_role_colors,include_channel_style=include_channel_style,owner_id=g.owner_id,
        )
        if presentation_only:migration=presentation_plan(migration,gid,mapped,channel_ids,state,roles,channels)
        return {'guild':gid,'owner_id':g.owner_id,'read_only':True,'approved_for_apply':False,'role_count':len(roles),
                'channel_count':len(channels),'roles':role_plan(mapped,roles,channels),
                'channels':channel_plan(channel_ids,state,channels),
                'member_coverage':coverage,'migration_plan':migration,
                'permission_projection':permission_projection(gid,mapped,channel_ids,state,roles,channels,migration),
                'activation_blockers':['Review current role holders and explicit access policy.',
                    'Migrate bot authorization and private ticket ACLs together; never grant by name.',
                    'Replace native self-selection of Community before requiring verification.',
                    'Update channel references, onboarding and publisher dependencies before hiding channels.',
                    'Owner approval of exact diff and reversible ACL backup.']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--action',choices=('inventory','preview','apply','verify','rollback'),default='preview')
    p.add_argument('--guild',type=int,default=GUILD)
    p.add_argument('--installer',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--stage',choices=('stage1','stage2'),default='stage1')
    p.add_argument('--full-topology',action='store_true',help='Preview 17-channel layout instead of compact 12-channel layout.')
    p.add_argument('--hide-secondary',action='store_true',help='In compact mode, also hide secondary endpoints (suggestions/journal/opportunities).')
    p.add_argument('--lab-enabled',action='store_true',help='Preview with Open Lab active instead of paused/hidden.')
    p.add_argument('--include-role-colors',action='store_true',help='Include organizational role color diff in preview/apply.')
    p.add_argument('--include-channel-style',action='store_true',help='Include exact-ID channel and category name changes; no moves/deletes.')
    p.add_argument('--presentation-only',action='store_true',help='Only reversible Stage 1 role permissions/colors, names, archive ACLs. No onboarding or forum tags.')
    p.add_argument('--member-coverage',action='store_true',help='Read-only aggregate scan of existing Community coverage; requires Discord member-list entitlement.')
    p.add_argument('--existing-members-reviewed',action='store_true',help='Owner confirmation that existing members were reviewed for Community coverage.')
    p.add_argument('--verification-active',action='store_true',help='Confirm runtime verification panel/policy is ready for Stage 2.')
    p.add_argument('--confirm-hash',type=str,default=None,help='Exact plan_hash from preview required for --action apply.')
    p.add_argument('--owner-id',type=int,default=None,help='Exact Discord guild owner ID required for apply/rollback.')
    p.add_argument('--backup',type=Path,default=None,help='Atomic 0o600 pre-change backup JSON path.')
    p.add_argument('--resume-from',type=Path,default=None,help='Continue original presentation backup; confirm its original full hash and choose a new backup.')
    p.add_argument('--confirm-rollback',action='store_true',help='Explicit confirmation required for --action rollback.')
    p.add_argument('--format',choices=('json','text'),default='json')
    p.add_argument('--out',type=Path,default=None,help='Optional path to write JSON report locally.')
    p.add_argument('--reconcile',type=Path,default=None,help='Read-only reconciliation against an existing backup JSON.')
    args=p.parse_args()
    token=os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')
    def execute():return asyncio.run(collect(
        args.guild,args.installer,args.data,token,
        action=args.action,stage=args.stage,reconcile_backup=args.reconcile,
        compact=not args.full_topology,hide_secondary=args.hide_secondary,
        lab_enabled=args.lab_enabled,include_role_colors=args.include_role_colors,include_channel_style=args.include_channel_style,
        confirm_hash=args.confirm_hash,owner_id=args.owner_id,backup_path=args.backup,
        existing_members_reviewed=args.existing_members_reviewed,
        verification_active=args.verification_active,confirm_rollback=args.confirm_rollback,check_members=args.member_coverage,presentation_only=args.presentation_only,resume_from=args.resume_from,
    ))
    if args.action in ('apply','rollback'):
        with exclusive_runtime(args.data):result=execute()
    else:result=execute()
    if args.out is not None:
        fd=os.open(args.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(result,out,ensure_ascii=False,indent=2)
    if args.format=='text' and 'migration_plan' in result:
        print(format_plan_summary(result['migration_plan']))
        print('Vlastník serveru: '+str(result['owner_id']))
        projection=result.get('permission_projection',{})
        print('Projekce oprávnění: '+json.dumps(projection.get('findings',[]),ensure_ascii=False))
        if result.get('member_coverage') is not None:print('Pokrytí členů: '+json.dumps(result['member_coverage'],ensure_ascii=False))
    else:
        print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
