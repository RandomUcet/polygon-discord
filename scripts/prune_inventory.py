"""Read-only inventory for actual CYLAB channel/role removal.
No content exports, mutations, token output, or automatic deletion approval.
"""
import argparse,asyncio,collections,getpass,io,json,os,tokenize
from pathlib import Path
import discord
from core import GUILD,load_install,ROLE_KEYS,CHANNEL_KEYS
from topology_migration import REDIRECTS,ACTIVE_ROLE_CATALOG,_norm_overwrites,_fetch_onboarding_safe,_plan_onboarding
from staff_appointments import POSITIONS

ROOT=Path(__file__).resolve().parents[1]
# Include service consolidation in the review, not as approved deletion.
CHANNEL_CANDIDATES={**REDIRECTS,'suggestions':'general','journal':'projects','labaccess':None}
KEEP_ROLES=ACTIVE_ROLE_CATALOG|ROLE_KEYS|set(POSITIONS)|{'ACL · Beta Testing','SYS · Linked Account'}

def source_references(root,keys):
    """Exact Python string tokens, not a proof of absence of dynamic references."""
    out={k:set() for k in keys}
    paths=list(root.glob('*.py'))+list((root/'installer').glob('*.py'))
    for p in paths:
        if p.name.startswith('test_') or p.name=='topology_migration.py':continue
        try:
            tokens=tokenize.generate_tokens(io.StringIO(p.read_text(encoding='utf-8')).readline)
            for tok in tokens:
                if tok.type!=tokenize.STRING:continue
                import ast
                try:value=ast.literal_eval(tok.string)
                except (ValueError,SyntaxError):continue
                if isinstance(value,str) and value in out:out[value].add(str(p.relative_to(root)))
        except (OSError,UnicodeError,tokenize.TokenError):raise ValueError('Nelze přečíst zdroj: '+p.name)
    return {k:sorted(v) for k,v in out.items()}

async def holders(guild,roles,limit=20000):
    counts=collections.Counter()
    after=0;total=0
    try:
        while True:
            page=await asyncio.wait_for(guild._state.http.get_members(guild.id,1000,after or None),timeout=90)
            if not isinstance(page,list) or len(page)>1000:raise ValueError('invalid member page')
            for m in page:
                uid=int(m['user']['id']);ids={int(x) for x in m['roles']}
                if uid<=after or not ids<=roles.keys() or total>=limit:raise ValueError('partial member inventory')
                counts.update(ids);total+=1;after=uid
            if len(page)<1000:return {'complete':True,'scanned':total,'counts':dict(counts)}
    except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError,KeyError,AttributeError) as exc:
        return {'complete':False,'scanned':total,'counts':{},'error':type(exc).__name__}

async def message_summary(channel,limit=200):
    """Only aggregate counts; do not retain text, author IDs, attachments or URLs."""
    if isinstance(channel,(discord.ForumChannel,discord.CategoryChannel)):
        return {'available':False,'reason':'not_message_channel'}
    history=getattr(channel,'history',None)
    if not callable(history):return {'available':False,'reason':'history_unsupported'}
    counts=collections.Counter()
    try:
        async def scan():
            async for m in history(limit=limit+1):
                counts['total']+=1
                if counts['total']>limit:break
                counts['bot_or_webhook' if m.author.bot or m.webhook_id else 'human']+=1
                if m.attachments:counts['with_attachments']+=1
                if m.pinned:counts['pinned']+=1
        await asyncio.wait_for(scan(),timeout=90)
        return {'available':True,'complete':counts['total']<=limit,'sampled':min(counts['total'],limit),
                **{k:counts[k] for k in ('human','bot_or_webhook','with_attachments','pinned')}}
    except (discord.HTTPException,asyncio.TimeoutError,AttributeError,TypeError) as exc:
        return {'available':False,'reason':type(exc).__name__}

async def thread_summary(channel,active,limit=100):
    if not isinstance(channel,(discord.TextChannel,discord.ForumChannel)):
        return {'available':True,'complete':True,'active':0,'archived':0}
    count=sum(t.parent_id==channel.id for t in active)
    archived=set();complete=True
    try:
        async def scan():
            nonlocal complete
            modes=({'private':False},{'private':True}) if isinstance(channel,discord.TextChannel) else ({},)
            for mode in modes:
                seen=0
                async for t in channel.archived_threads(limit=limit+1,**mode):
                    seen+=1
                    if seen>limit:complete=False;break
                    archived.add(t.id)
        await asyncio.wait_for(scan(),timeout=90)
        return {'available':True,'complete':complete,'active':count,'archived':len(archived)}
    except (discord.HTTPException,asyncio.TimeoutError,AttributeError,TypeError) as exc:
        return {'available':False,'active':count,'reason':type(exc).__name__}

def role_inventory(role_map,roles,channels,member_report,onboarding,refs):
    acl=collections.defaultdict(list)
    for c in channels.values():
        for ow in _norm_overwrites(c):
            if ow['type']=='role':acl[ow['id']].append(c.id)
    prompt_ids={int(rid) for p in (onboarding or {}).get('prompts',[]) for o in p['options'] for rid in o['role_ids']}
    out=[]
    for key,rid in sorted(role_map.items()):
        role=roles.get(rid)
        if role is None:continue
        if key in KEEP_ROLES:continue
        reasons=[]
        if role.managed or role.permissions.value:reasons.append('managed_or_privileged')
        if not member_report['complete']:reasons.append('membership_unverified')
        elif member_report['counts'].get(rid,0):reasons.append('assigned_to_members')
        if acl[rid]:reasons.append('channel_acl_dependency')
        if onboarding is None:reasons.append('onboarding_unverified')
        elif rid in prompt_ids:reasons.append('onboarding_reference')
        if refs.get(key):reasons.append('source_reference')
        out.append({'key':key,'id':rid,'name':role.name,'holders':member_report['counts'].get(rid,0) if member_report['complete'] else None,
                    'acl_channels':acl[rid],'source_files':refs.get(key,[]),'findings':reasons,
                    'status':'review_dependencies' if reasons else 'candidate_for_review'})
    return out

async def inventory(guild,role_map,channel_map,state):
    roles={r.id:r for r in await asyncio.wait_for(guild.fetch_roles(),timeout=90)}
    channels={c.id:c for c in await asyncio.wait_for(guild.fetch_channels(),timeout=90)}
    member_report=await holders(guild,roles)
    ob=await _fetch_onboarding_safe(guild)
    ob_plan=_plan_onboarding(ob,role_map,channel_map,state)
    native=ob_plan['before'] if ob_plan['available'] else None
    refs=source_references(ROOT,set(role_map)|set(CHANNEL_CANDIDATES))
    try:
        hooks=await asyncio.wait_for(guild.webhooks(),timeout=90)
        hook_counts=collections.Counter(h.channel_id for h in hooks)
    except (discord.HTTPException,asyncio.TimeoutError,AttributeError):hook_counts=None
    try:active=await asyncio.wait_for(guild.active_threads(),timeout=90)
    except (discord.HTTPException,asyncio.TimeoutError,AttributeError):active=None
    refs_ids=set()
    if native is not None:
        refs_ids.update(native['default_channel_ids'])
        for p in native['prompts']:
            for o in p['options']:refs_ids.update(o['channel_ids'])
    result=[]
    for key,dest in CHANNEL_CANDIDATES.items():
        cid=channel_map.get(key);channel=channels.get(cid)
        if channel is None:
            result.append({'key':key,'id':cid,'status':'missing'});continue
        print('Inventura: '+key,flush=True)
        summary=await message_summary(channel)
        threads=await thread_summary(channel,active) if active is not None else {'available':False,'reason':'active_threads_unverified'}
        reasons=[]
        if not summary.get('available') or not summary.get('complete'):reasons.append('history_not_fully_verified')
        elif summary['sampled']:reasons.append('message_history_present')
        if not threads.get('available') or not threads.get('complete'):reasons.append('threads_not_fully_verified')
        elif threads['active'] or threads['archived']:reasons.append('threads_present')
        if hook_counts is None:reasons.append('webhooks_unverified')
        elif hook_counts[cid]:reasons.append('webhooks_present')
        if native is None:reasons.append('onboarding_unverified')
        elif cid in refs_ids:reasons.append('onboarding_reference')
        if cid in state.values():reasons.append('runtime_state_reference')
        if key in CHANNEL_KEYS or refs.get(key):reasons.append('source_dependency')
        target=state.get('panel') if dest=='panel' else channel_map.get(dest)
        if dest and target not in channels:reasons.append('missing_destination')
        result.append({'key':key,'id':cid,'name':channel.name,'destination_key':dest,'destination_id':target,
                       'history':summary,'threads':threads,'webhooks':None if hook_counts is None else hook_counts[cid],
                       'source_files':refs.get(key,[]),'findings':reasons,'status':'review_dependencies' if reasons else 'candidate_for_review'})
    role_rows=role_inventory(role_map,roles,channels,member_report,native,refs)
    return {'guild':guild.id,'read_only':True,'delete_authorized':False,'live_channels':len(channels),
            'live_roles':len(roles),'protected_role_keys':sorted(KEEP_ROLES),'member_inventory_complete':member_report['complete'],
            'members_scanned':member_report['scanned'],'channel_candidates':result,'role_candidates':role_rows,
            'limitations':['No database/publication receipt dependency scan yet. No content export or deletion approval.',
                           'Source scan covers literal strings only. Unknown/unmapped objects remain protected.',
                           'Forum threads and history require separate review. Existing messages cannot be restored under original IDs.']}

async def run(args,token):
    rm,cm=load_install(args.installer,args.guild)
    raw=json.loads((args.data/'state.json').read_text())
    if raw['guild']!=args.guild:raise ValueError('Runtime guild mismatch.')
    state={k:int(v) for k,v in raw['objects'].items()}
    async with discord.Client(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),timeout=90)
        guild=await asyncio.wait_for(client.fetch_guild(args.guild),timeout=90)
        if guild.id!=args.guild or not client.user.bot:raise ValueError('Guild or bot identity mismatch.')
        return await inventory(guild,rm,cm,state)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--guild',type=int,default=GUILD)
    p.add_argument('--installer',type=Path,required=True)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    if args.out.exists():p.error('Zvol nový soubor reportu.')
    result=asyncio.run(run(args,os.environ.get('DISCORD_TOKEN') or getpass.getpass('Bot token (hidden): ')))
    fd=os.open(args.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as out:json.dump(result,out,ensure_ascii=False,indent=2)
    print('Kanály k revizi:')
    for row in result['channel_candidates']:
        h=row.get('history',{})
        print(row['key']+': '+str(h.get('sampled','?'))+' zpráv; '+', '.join(row.get('findings',[])))
    print('Role k revizi: '+str(len(result['role_candidates'])))
    print('Bez zjištěných závislostí (nikoli schválené ke smazání): '+str(sum(r['status']=='candidate_for_review' for r in result['role_candidates'])))
    print('Úplný report: '+str(args.out))

if __name__=='__main__':main()
