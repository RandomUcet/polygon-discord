#!/usr/bin/env python3
"""POLYGON / one-command server installer. Official bot API, no user token."""
import argparse, base64, datetime, getpass, json, os, re, sys, time
from pathlib import Path
from types import SimpleNamespace
from builder import api, key, load_manifest, run, write_json
from permissions import mask
from config import *
ROOT=Path(__file__).resolve().parent
SEND=['SEND_MESSAGES','SEND_MESSAGES_IN_THREADS','CREATE_PUBLIC_THREADS','ADD_REACTIONS','ATTACH_FILES','EMBED_LINKS']
READ=['VIEW_CHANNEL','READ_MESSAGE_HISTORY']
VOICE=['CONNECT','SPEAK','STREAM','USE_VAD']

def ow(i,allow=(),deny=()): return dict(id=i,type=0,allow=str(mask(allow)),deny=str(mask(deny)))
def overwrites(access,gid,roles):
    if access=='public': return []
    if access=='read': return [ow(gid,deny=SEND)]+[ow(roles[r],allow=SEND) for r in PUBLISHERS]
    return [ow(gid,deny=READ+SEND+VOICE)]+[ow(roles[r],allow=READ+SEND+VOICE) for r in ACCESS[access]]
def norm_ow(items): return sorted((str(x['id']),int(x['type']),int(x['allow']),int(x['deny'])) for x in items)
def flat(): return [c for _,_,_,cs in CATEGORIES for c in cs]
def check_config(rows):
    rs={r['name']:r for r in rows}; cs={c['key']:c for c in flat()}
    assert len(cs)==len(flat()) and len(rs)==len(rows)
    assert len(DEFAULTS)>=7 and sum(cs[k]['access']=='public' and cs[k]['type']==0 for k in DEFAULTS)>=5
    assert all(r in rs for r in PUBLISHERS+sum(ACCESS.values(),[]))
    for _,_,opts in PROMPTS:
        for _, rr, cc in opts:
            assert all(rs[r]['assignment']=='self' and not rs[r]['permissions'] for r in rr)
            assert all(cs[c]['access'] in ('public','read') for c in cc)
    for c in cs.values():
        assert c['access'] in ('public','read') or c['access'] in ACCESS
        assert len(c['tags'])<=20 and all(len(t)<=20 for t in c['tags'])
    for k in WEBHOOKS: assert cs[k]['access']=='read' and cs[k]['type']==0
    assert all(cs[k]['type']==15 for k in FORUM_SEEDS)
    assert all(cs[k]['type']==0 for k in SEEDS)
    return rs,cs

def subset(actual,target):
    return all(actual.get(k)==v for k,v in target.items())
def save(path,obj):
    write_json(path,obj); os.chmod(path,0o600)
def image_data(path): return 'data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()

def build(call,gid,apply,yes=False,storage=ROOT,allow_existing_members=False,native_automod=False):
    rows,everyone=load_manifest(2); rs,cs=check_config(rows); base='/guilds/'+gid
    guild=call('GET',base+'?with_counts=true'); me=call('GET','/users/@me'); member=call('GET',base+'/members/'+me['id']); existing_roles=call('GET',base+'/roles'); existing=call('GET',base+'/channels')
    assigned=[r for r in existing_roles if r['id'] in member['roles'] or r['id']==gid]
    if not any(int(r['permissions'])&mask(['ADMINISTRATOR']) for r in assigned): raise RuntimeError('Installer bot must temporarily have Administrator (Community activation requires it).')
    statepath=storage/'state'/f'{gid}-server.json'; s=json.loads(statepath.read_text()) if statepath.exists() else dict(channels={},hooks={},messages={},forums={},archived=[])
    rolepath=storage/'state'/f'{gid}.json'; known_roles=json.loads(rolepath.read_text()) if rolepath.exists() else {}
    unknown_roles=[r for r in existing_roles if r['id']!=gid and not r.get('managed') and r['id'] not in known_roles.values()]
    if unknown_roles: raise RuntimeError('Use a new empty server; unmanaged custom roles found: '+', '.join(r['name'] for r in unknown_roles))
    existing_ids={c['id']:c for c in existing}; known_ids=set(s['channels'].values())|set(s['archived'])
    extras=[c for c in existing if c['id'] not in known_ids]
    # Only stock channels are archived, never arbitrary content/servers.
    stock={'general','obecné','obecny','obecný','text channels','textové kanály','voice channels','hlasové kanály','general chat','general voice'}
    if any(c['name'].lower() not in stock or c['type'] not in (0,2,4) for c in extras): raise RuntimeError('Untracked channels detected; install on a new empty server: '+', '.join(c['name'] for c in extras))
    member_count=guild.get('approximate_member_count',0)
    if not statepath.exists() and member_count>2:
        if not allow_existing_members:
            raise RuntimeError(f'Discord reports approximately {member_count} members (including bots). If this is your intended private setup server, rerun with --allow-existing-members. Custom roles/channels remain protected.')
        print(f'WARNING: approximately {member_count} members, including bots. Installing may change access for existing members; keep this server private until verification.')
    # state is bound to the exact server; fail closed if an object disappeared.
    if set(s['channels'].values())-set(existing_ids): raise RuntimeError('A previously managed channel is missing. Restore or review local state before proceeding.')
    print(f"TARGET: {guild['name']} ({gid}) | {len(rows)} roles | {len(CATEGORIES)} categories | {len(cs)} channels | {len(WEBHOOKS)} webhooks")
    print('Stock channels archived:',len(extras),'; no deletions. Existing custom roles/channels rejected.')
    print('Community, onboarding, optional native AutoMod, read-only feeds, private ACL, starter posts; no invite published.')
    if not apply: return
    if not yes and input('Type target server ID to install everything: ').strip()!=gid: raise RuntimeError('Confirmation mismatch; no changes.')
    statepath.parent.mkdir(parents=True,exist_ok=True); os.chmod(statepath.parent,0o700)
    save(storage/'backups'/f'{gid}-server-{datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")}.json',{'guild':guild,'roles':existing_roles,'channels':existing})
    save(statepath,s)
    # Enable protective server settings first; @everyone permissions reconciled by role builder.
    initial={'name':'POLYGON','verification_level':2,'explicit_content_filter':2,'default_message_notifications':1,'system_channel_id':None}
    if not guild.get('icon'): initial['icon']=image_data(ROOT/'assets'/'server.png')
    call('PATCH',base,initial)
    run(SimpleNamespace(guild=gid,configure_everyone=True,apply=True,adopt_existing=False,yes=True),None,rows,everyone,call=lambda m,p,b=None:call(m,p,b),storage=storage)
    roles=json.loads(rolepath.read_text()); print('ROLE STAGE VERIFIED',flush=True)
    if 'ROLE_ICONS' in guild.get('features',[]):
        for r in rows:
            asset=ROOT/'assets'/'roles'/(r['name'].lower().replace(' ','-')+'.png')
            if asset.exists(): call('PATCH',base+'/roles/'+roles[r['name']],{'icon':image_data(asset)})
    def upsert(k,body):
        cid=s['channels'].get(k)
        if cid:
            old=call('GET','/channels/'+cid)
            if old['type']!=body['type']: raise RuntimeError('Channel type drift '+k)
            patch={a:v for a,v in body.items() if a not in ('type','available_tags') and (norm_ow(old.get(a,[]))!=norm_ow(v) if a=='permission_overwrites' else old.get(a)!=v)}
            if 'available_tags' in body:
                current={t['name']:t for t in old.get('available_tags',[])}
                desired=body['available_tags']; tags=[dict(t,**({'id':current[t['name']]['id']} if t['name'] in current else {})) for t in desired]
                if list(current)!=[t['name'] for t in desired]: patch['available_tags']=tags
            if patch: call('PATCH','/channels/'+cid,patch)
        else:
            obj=call('POST',base+'/channels',body); cid=obj['id']; s['channels'][k]=cid; save(statepath,s)
        return cid
    def cat(k,name,access): return upsert(k,{'name':name,'type':4,'permission_overwrites':overwrites(access,gid,roles)})
    # Create all categories and regular channels before Community feature.
    for k,name,access,children in CATEGORIES:
        cat(k,name,access)
        for c in children:
            if c['type']==15: continue
            body={'name':c['name'],'type':c['type'],'parent_id':s['channels'][k],'permission_overwrites':overwrites(c['access'],gid,roles)}
            if c['type']==0: body.update(topic=c['topic'],rate_limit_per_user=3 if c['access']=='public' else 0,nsfw=False)
            if c['type']==2: body.update(user_limit=0,bitrate=64000)
            upsert(c['key'],body)
    ids=s['channels']; g=call('GET',base)
    settings={'rules_channel_id':ids['rules'],'public_updates_channel_id':ids['discordupdates'],'safety_alerts_channel_id':ids['modlog'],'preferred_locale':'cs','description':'Otevřená česko-slovenská technologická komunita. Znalosti, projekty, laboratoře a spolupráce zdarma.'}
    if 'COMMUNITY' not in g.get('features',[]): settings['features']=list(dict.fromkeys(g.get('features',[])+['COMMUNITY']))
    call('PATCH',base,settings)
    for k,_,_,children in CATEGORIES:
        for c in children:
            if c['type']!=15: continue
            upsert(c['key'],{'name':c['name'],'type':15,'parent_id':ids[k],'topic':c['topic'],'permission_overwrites':overwrites(c['access'],gid,roles),'available_tags':[{'name':t,'moderated':False} for t in c['tags']],'default_auto_archive_duration':10080,'default_forum_layout':1,'default_sort_order':0,'nsfw':False})
    if extras:
        arch=cat('legacy','99 / INITIAL ARCHIVE','internal')
        for c in extras:
            patch={'permission_overwrites':overwrites('internal',gid,roles)}
            if c['type']!=4: patch['parent_id']=arch
            call('PATCH','/channels/'+c['id'],patch); s['archived'].append(c['id']); save(statepath,s)
    positions=[]
    for i,(k,_,_,children) in enumerate(CATEGORIES):
        positions.append({'id':ids[k],'position':i})
        # Discord sorts voice separately from text; position within respective type groups.
        for j,c in enumerate(children):positions.append({'id':ids[c['key']],'position':j})
    if 'legacy' in ids:positions.append({'id':ids['legacy'],'position':len(CATEGORIES)})
    call('PATCH',base+'/channels',positions)
    print('CHANNEL STAGE COMPLETE',flush=True)
    # AutoMod: no sweeping content bans; official presets are used for hateful slurs and sexual content, not ordinary profanity.
    rulespec=[('POLYGON / Mention protection',5,{'mention_total_limit':6,'mention_raid_protection_enabled':True}),('POLYGON / Spam protection',3,{}),('POLYGON / Safety filter',4,{'presets':[2,3],'allow_list':[]})]
    if not native_automod:rulespec=[]
    existing_auto=call('GET',base+'/auto-moderation/rules') if native_automod else []
    for name,t,meta in rulespec:
        matches=[x for x in existing_auto if x['name']==name]; conflicts=[x for x in existing_auto if x['trigger_type']==t and x['name']!=name]
        if conflicts or len(matches)>1:raise RuntimeError('Conflicting AutoMod rule: '+name)
        spec=dict(name=name,event_type=1,trigger_type=t,trigger_metadata=meta,actions=[{'type':1},{'type':2,'metadata':{'channel_id':ids['modlog']}}],enabled=True,exempt_roles=[],exempt_channels=[])
        if matches:
            spec.pop('trigger_type'); call('PATCH',base+'/auto-moderation/rules/'+matches[0]['id'],spec)
        else:call('POST',base+'/auto-moderation/rules',spec)
    # Native onboarding. Keep existing IDs from Discord on reconciliation; new items receive unique local snowflakes.
    old=call('GET',base+'/onboarding'); oldp={x['title']:x for x in old.get('prompts',[])}
    # Expose every self-assignable role except school-stage labels (privacy).
    prompts=list(PROMPTS); used={r for _,_,opts in prompts for _,rr,_ in opts for r in rr}
    for group in ('SPECIALIZATION','SUBSCRIPTIONS'):
        extra=[r['name'] for r in rows if r['group']==group and r['assignment']=='self' and r['name'] not in used]
        for i in range(0,len(extra),10):prompts.append((('Další odborné zájmy' if group=='SPECIALIZATION' else 'Další upozornění')+f' / {i//10+1}',False,[(r.removeprefix('Notify · '),[r],[]) for r in extra[i:i+10]]))
    next_id=(int(time.time()*1000)-1420070400000)<<22
    def tmpid():
        nonlocal next_id
        next_id+=1; return str(next_id)
    payload=[]
    for title,pre,opts in prompts:
        oldq=oldp.get(title,{}); oo={x['title']:x for x in oldq.get('options',[])}; options=[]
        for label,rr,cc in opts:
            options.append({'id':oo.get(label,{}).get('id') or tmpid(),'title':label,'description':'','role_ids':[roles[r] for r in rr],'channel_ids':[ids[c] for c in cc]})
        payload.append({'id':oldq.get('id') or tmpid(),'type':0,'title':title,'options':options,'single_select':False,'required':False,'in_onboarding':pre})
    target_onboard={'enabled':True,'mode':0,'default_channel_ids':[ids[k] for k in DEFAULTS],'prompts':payload}
    call('PUT',base+'/onboarding',target_onboard)
    print('COMMUNITY / ONBOARDING / OPTIONAL AUTOMOD COMPLETE',flush=True)
    # Webhooks: store IDs only; never export tokens to state or logs. Bot API retrieves token locally for a post if needed.
    for k,name in WEBHOOKS.items():
        existing_hooks=call('GET','/channels/'+ids[k]+'/webhooks'); found=[h for h in existing_hooks if h['name']==name and h['type']==1]
        if len(found)>1:raise RuntimeError('Duplicate webhook '+name)
        if found: hook=found[0]
        else:hook=call('POST','/channels/'+ids[k]+'/webhooks',{'name':name,'avatar':image_data(ROOT/'assets'/f'{k}.png')})
        s['hooks'][k]=hook['id'];save(statepath,s)
    def render(txt): return re.sub(r'\{([a-z-]+)\}',lambda m:ids[m.group(1)],txt)
    for k,(title,txt) in SEEDS.items():
        # bot-authored, so a deleted webhook cannot prevent safe content reconciliation.
        channel='/channels/'+ids[k]; footer='POLYGON / FOUNDATION / '+k.upper()
        embed={'title':title,'description':render(txt),'color':0xD4B16A if k in ('welcome','rules','directory') else 0x526D79,'footer':{'text':footer}}
        body={'embeds':[embed],'allowed_mentions':{'parse':[]}}
        mid=s['messages'].get(k)
        if not mid:
            # Recover a successful POST after interrupted local write, if among recent messages.
            recent=call('GET',channel+'/messages?limit=50'); found=[m for m in recent if m['author']['id']==me['id'] and any(e.get('footer',{}).get('text')==footer for e in m.get('embeds',[]))]
            if len(found)>1:raise RuntimeError('Duplicate foundation message '+k)
            if found:mid=found[0]['id']
            else:mid=call('POST',channel+'/messages',body)['id']
            s['messages'][k]=mid;save(statepath,s)
        else:call('PATCH',channel+'/messages/'+mid,body)
        if k not in ('intro','show'): call('PUT',channel+'/messages/pins/'+mid)
    for k,(title,txt) in FORUM_SEEDS.items():
        if k in s['forums']: continue
        active=call('GET',base+'/threads/active').get('threads',[]); archived=call('GET','/channels/'+ids[k]+'/threads/archived/public?limit=100').get('threads',[])
        found=[x for x in active+archived if x['parent_id']==ids[k] and x['name']==title and x.get('owner_id')==me['id']]
        if len(found)>1:raise RuntimeError('Duplicate forum seed '+k)
        if found:obj=found[0]
        else:obj=call('POST','/channels/'+ids[k]+'/threads',{'name':title,'auto_archive_duration':10080,'message':{'content':txt,'allowed_mentions':{'parse':[]}}})
        s['forums'][k]=obj['id'];save(statepath,s)
    # Read-back: actual ACL, roles handled by role stage, community, onboarding and AutoMod.
    actual={x['id']:x for x in call('GET',base+'/channels')}; errors=[]
    for k,name,access,children in CATEGORIES:
        for c in [dict(key=k,name=name,type=4,access=access)]+children:
            x=actual.get(ids[c['key']],{}); target=overwrites(c['access'],gid,roles)
            if x.get('name')!=c['name'] or x.get('type')!=c['type'] or norm_ow(x.get('permission_overwrites',[]))!=norm_ow(target): errors.append('channel/ACL '+c['key'])
            if c['type']!=4 and x.get('parent_id')!=ids[k]:errors.append('parent '+c['key'])
            if c['type']==15 and {t['name'] for t in x.get('available_tags',[])}!=set(c['tags']):errors.append('tags '+c['key'])
    g=call('GET',base); on=call('GET',base+'/onboarding'); auto=call('GET',base+'/auto-moderation/rules') if native_automod else []
    if 'COMMUNITY' not in g.get('features',[]) or g.get('rules_channel_id')!=ids['rules'] or g.get('explicit_content_filter')!=2 or g.get('verification_level')!=2:errors.append('guild settings')
    if not on.get('enabled') or set(on.get('default_channel_ids',[]))!=set(target_onboard['default_channel_ids']):errors.append('onboarding')
    def norm_prompts(ps):return {p['title']:{o['title']:(sorted(o['role_ids']),sorted(o['channel_ids'])) for o in p['options']} for p in ps}
    if norm_prompts(on.get('prompts',[]))!=norm_prompts(payload):errors.append('onboarding options')
    if not all(any(a['name']==n and a['enabled'] and a['trigger_type']==t and all(a.get('trigger_metadata',{}).get(k)==v for k,v in meta.items()) and any(x['type']==2 and x.get('metadata',{}).get('channel_id')==ids['modlog'] for x in a.get('actions',[])) for a in auto) for n,t,meta in rulespec):errors.append('automod')
    for k,hid in s['hooks'].items():
        if not any(h['id']==hid for h in call('GET','/channels/'+ids[k]+'/webhooks')):errors.append('webhook '+k)
    if errors:raise RuntimeError('Verification failed: '+', '.join(errors))
    save(storage/'state'/f'{gid}-verified.json',{'roles':len(rows),'categories':len(CATEGORIES),'channels':len(cs),'webhooks':len(WEBHOOKS),'automod':len(rulespec),'onboarding':True,'starter_messages':len(SEEDS),'forum_posts':len(FORUM_SEEDS),'manual':['Enable Rules Screening in Discord UI','Assign staff/ACL roles deliberately','Remove installer bot or revoke Administrator','Review with non-staff test account before publishing invite']})
    print('VERIFIED: server structure, ACL, onboarding, selected AutoMod policy and webhooks. Finish manual checklist before publishing.',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--guild',default=os.getenv('DISCORD_GUILD_ID'));p.add_argument('--invite',metavar='APPLICATION_ID');p.add_argument('--check',action='store_true');p.add_argument('--yes',action='store_true');p.add_argument('--allow-existing-members',action='store_true',help='Allow initial installation on a private setup server with more than two members; custom roles/channels still rejected.');p.add_argument('--native-automod',action='store_true',help='Explicitly configure native Discord AutoMod rules. Default: preserve existing rules.');a=p.parse_args()
    if a.invite:
        if not re.fullmatch(r'\d{17,22}',a.invite):raise RuntimeError('Invalid application ID')
        print('https://discord.com/oauth2/authorize?client_id='+a.invite+'&scope=bot&permissions=8');return
    gid=a.guild or input('Discord server ID: ').strip()
    if not re.fullmatch(r'\d{17,22}',gid):raise RuntimeError('Invalid server ID')
    if gid=='1579192544305221632':raise RuntimeError('Development installer must not target the existing production guild.')
    token=os.getenv('DISCORD_BOT_TOKEN','').strip() or getpass.getpass('Bot token (hidden): ').strip()
    if not token:raise RuntimeError('Missing token')
    build(lambda m,p,b=None:api(token,m,p,b),gid,not a.check,a.yes,allow_existing_members=a.allow_existing_members,native_automod=a.native_automod)
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,KeyError,AssertionError) as e:print('INSTALL FAILED:',e,file=sys.stderr);sys.exit(1)
