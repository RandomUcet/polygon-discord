#!/usr/bin/env python3
"""POLYGON / permission reconciliation. No name, color, role assignment or content edits."""
import argparse, datetime, getpass, json, os, re, sys, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parent
BITS = {'CREATE_INSTANT_INVITE': 0,
 'KICK_MEMBERS': 1,
 'BAN_MEMBERS': 2,
 'ADMINISTRATOR': 3,
 'MANAGE_CHANNELS': 4,
 'MANAGE_GUILD': 5,
 'ADD_REACTIONS': 6,
 'VIEW_AUDIT_LOG': 7,
 'STREAM': 9,
 'VIEW_CHANNEL': 10,
 'SEND_MESSAGES': 11,
 'MANAGE_MESSAGES': 13,
 'EMBED_LINKS': 14,
 'ATTACH_FILES': 15,
 'READ_MESSAGE_HISTORY': 16,
 'USE_EXTERNAL_EMOJIS': 18,
 'CONNECT': 20,
 'SPEAK': 21,
 'MUTE_MEMBERS': 22,
 'DEAFEN_MEMBERS': 23,
 'MOVE_MEMBERS': 24,
 'USE_VAD': 25,
 'CHANGE_NICKNAME': 26,
 'MANAGE_NICKNAMES': 27,
 'MANAGE_ROLES': 28,
 'MANAGE_WEBHOOKS': 29,
 'MANAGE_GUILD_EXPRESSIONS': 30,
 'USE_APPLICATION_COMMANDS': 31,
 'REQUEST_TO_SPEAK': 32,
 'MANAGE_EVENTS': 33,
 'MANAGE_THREADS': 34,
 'CREATE_PUBLIC_THREADS': 35,
 'USE_EXTERNAL_STICKERS': 37,
 'SEND_MESSAGES_IN_THREADS': 38,
 'MODERATE_MEMBERS': 40,
 'CREATE_EVENTS': 44,
 'CREATE_PRIVATE_THREADS': 36,
 'USE_EMBEDDED_ACTIVITIES': 39,
 'SEND_VOICE_MESSAGES': 46,
 'SEND_POLLS': 49,
 'USE_EXTERNAL_APPS': 50,
 'PIN_MESSAGES': 51,
 'BYPASS_SLOWMODE': 52,
 'MENTION_EVERYONE': 17,
 'SEND_TTS_MESSAGES': 12,
 'CREATE_GUILD_EXPRESSIONS': 43}
ROLES = {'── GOVERNANCE ──': [],
 'Founder': [],
 'Directorate': [],
 'Administrator': ['BAN_MEMBERS',
                   'BYPASS_SLOWMODE',
                   'CREATE_EVENTS',
                   'CREATE_GUILD_EXPRESSIONS',
                   'CREATE_INSTANT_INVITE',
                   'DEAFEN_MEMBERS',
                   'KICK_MEMBERS',
                   'MANAGE_CHANNELS',
                   'MANAGE_EVENTS',
                   'MANAGE_GUILD',
                   'MANAGE_GUILD_EXPRESSIONS',
                   'MANAGE_MESSAGES',
                   'MANAGE_NICKNAMES',
                   'MANAGE_ROLES',
                   'MANAGE_THREADS',
                   'MANAGE_WEBHOOKS',
                   'MODERATE_MEMBERS',
                   'MOVE_MEMBERS',
                   'MUTE_MEMBERS',
                   'PIN_MESSAGES',
                   'VIEW_AUDIT_LOG'],
 'Community Manager': ['CREATE_EVENTS', 'MANAGE_EVENTS'],
 'Moderator': ['BAN_MEMBERS',
               'BYPASS_SLOWMODE',
               'DEAFEN_MEMBERS',
               'KICK_MEMBERS',
               'MANAGE_MESSAGES',
               'MANAGE_NICKNAMES',
               'MANAGE_THREADS',
               'MODERATE_MEMBERS',
               'MOVE_MEMBERS',
               'MUTE_MEMBERS',
               'PIN_MESSAGES',
               'VIEW_AUDIT_LOG'],
 '── TEAMS ──': [],
 'Core Team': [],
 'Community Staff': [],
 'Infrastructure': [],
 'Engineering': [],
 'Research': [],
 'Education Team': [],
 'Events Team': ['CREATE_EVENTS'],
 'Media & Design': [],
 'Partnerships': [],
 '── RECOGNITION ──': [],
 'Polygon Fellow': [],
 'Honorary Member': [],
 'Mentor': [],
 'Contributor': [],
 'Knowledge Author': [],
 'Pioneer': [],
 'Alumni': [],
 '── AFFILIATION ──': [],
 'Partner': [],
 'School Representative': [],
 'Industry Representative': [],
 'Student · SŠ': [],
 'Student · VŠ': [],
 'Educator': [],
 'IT Professional': [],
 'Researcher': [],
 'Career Starter': [],
 'Enthusiast': [],
 '── SPECIALIZATION ──': [],
 'Cybersecurity': [],
 'Networking': [],
 'Linux': [],
 'Software Development': [],
 'DevOps & Cloud': [],
 'Virtualization': [],
 'Homelab': [],
 'Hardware': [],
 'Artificial Intelligence': [],
 'OSINT': [],
 'DFIR': [],
 'UI/UX Design': [],
 'Red Team': [],
 'Blue Team': [],
 'Threat Intelligence': [],
 'GRC & Compliance': [],
 'Cryptography': [],
 'Digital Privacy': [],
 'Web Development': [],
 'Game Development': [],
 'Data Engineering': [],
 'System Administration': [],
 'Telecommunications': [],
 'Machine Learning': [],
 'Robotics': [],
 'Electronics & IoT': [],
 'Data Science': [],
 'Technology Law': [],
 'Project Management': [],
 'Technology Policy': [],
 'Space Technology': [],
 '── SUBSCRIPTIONS ──': [],
 'Notify · Announcements': [],
 'Notify · Security Alerts': [],
 'Notify · Tech News': [],
 'Notify · CTF & Challenges': [],
 'Notify · Workshops & Talks': [],
 'Notify · Opportunities': [],
 'Notify · Community Events': [],
 'Notify · CzechCybertron': [],
 'Notify · Open Source': [],
 'Notify · Lab Updates': [],
 'Notify · Surveys': [],
 '── HISTORY ──': [],
 'CzechCybertron 2027': [],
 'CTF Champion': [],
 'Bug Hunter': [],
 'Lab Builder': [],
 'Pizza Division': [],
 '── SYSTEM ──': [],
 'Community': [],
 'SYS · Linked Account': [],
 'ACL · CYLAB': [],
 'ACL · CYRIS': [],
 'ACL · EXCON': [],
 'ACL · Beta Testing': [],
 'ACL · Editorial': [],
 'ACL · Internal': []}
SELF = ['Artificial Intelligence',
 'Blue Team',
 'Career Starter',
 'Community',
 'Cryptography',
 'Cybersecurity',
 'DFIR',
 'Data Engineering',
 'Data Science',
 'DevOps & Cloud',
 'Digital Privacy',
 'Educator',
 'Electronics & IoT',
 'Enthusiast',
 'GRC & Compliance',
 'Game Development',
 'Hardware',
 'Homelab',
 'IT Professional',
 'Linux',
 'Machine Learning',
 'Networking',
 'Notify · Announcements',
 'Notify · CTF & Challenges',
 'Notify · Community Events',
 'Notify · CzechCybertron',
 'Notify · Lab Updates',
 'Notify · Open Source',
 'Notify · Opportunities',
 'Notify · Security Alerts',
 'Notify · Surveys',
 'Notify · Tech News',
 'Notify · Workshops & Talks',
 'OSINT',
 'Project Management',
 'Red Team',
 'Researcher',
 'Robotics',
 'Software Development',
 'Space Technology',
 'Student · SŠ',
 'Student · VŠ',
 'System Administration',
 'Technology Law',
 'Technology Policy',
 'Telecommunications',
 'Threat Intelligence',
 'UI/UX Design',
 'Virtualization',
 'Web Development']
ORDER = {'info': ['welcome', 'rules', 'news', 'directory'],
 'commons': ['general', 'discussion', 'intro', 'show', 'off', 'lobby', 'after'],
 'knowledge': ['help', 'archive', 'brief', 'security', 'talks'],
 'lab': ['projects', 'development', 'challenges', 'journal', 'labaccess', 'workroom'],
 'network': ['schools', 'opportunities', 'events', 'cct'],
 'feedback': ['suggestions', 'support'],
 'staff': ['staff-chat', 'modlog', 'discordupdates', 'editorial', 'staffvoice'],
 'internal': ['internal-chat', 'cylab', 'cyris', 'excon', 'beta']}
TYPES = {'welcome': 0,
 'rules': 0,
 'news': 0,
 'directory': 0,
 'general': 0,
 'intro': 0,
 'discussion': 0,
 'off': 0,
 'show': 0,
 'lobby': 2,
 'after': 2,
 'help': 15,
 'archive': 15,
 'brief': 0,
 'security': 0,
 'talks': 2,
 'projects': 15,
 'journal': 0,
 'challenges': 15,
 'labaccess': 0,
 'development': 0,
 'workroom': 2,
 'opportunities': 15,
 'schools': 0,
 'events': 0,
 'cct': 0,
 'suggestions': 15,
 'support': 0,
 'staff-chat': 0,
 'modlog': 0,
 'discordupdates': 0,
 'editorial': 0,
 'staffvoice': 2,
 'internal-chat': 0,
 'cylab': 0,
 'cyris': 0,
 'excon': 0,
 'beta': 0}
PRIVATE = {'staff-chat': ['Administrator', 'Community Manager', 'Community Staff', 'Moderator'],
 'modlog': ['Administrator', 'Moderator'],
 'discordupdates': ['Administrator', 'Community Manager'],
 'editorial': ['ACL · Editorial',
               'Administrator',
               'Community Manager',
               'Education Team',
               'Events Team',
               'Media & Design'],
 'staffvoice': ['Administrator', 'Community Manager', 'Community Staff', 'Moderator'],
 'internal-chat': ['ACL · Internal', 'Administrator', 'Core Team', 'Directorate'],
 'cylab': ['ACL · CYLAB', 'Administrator', 'Infrastructure'],
 'cyris': ['ACL · CYRIS', 'Administrator', 'Engineering'],
 'excon': ['ACL · EXCON', 'Administrator', 'Events Team'],
 'beta': ['ACL · Beta Testing', 'Administrator']}
PUBLISH = {'welcome': ['Administrator', 'Community Manager'],
 'rules': ['Administrator', 'Community Manager'],
 'news': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Media & Design'],
 'directory': ['ACL · Editorial', 'Administrator', 'Community Manager'],
 'brief': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Media & Design'],
 'security': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Research'],
 'journal': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Engineering', 'Infrastructure'],
 'labaccess': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Infrastructure'],
 'events': ['ACL · Editorial', 'Administrator', 'Community Manager', 'Events Team'],
 'support': ['Administrator', 'Community Manager', 'Moderator']}
LOCAL_MOD = {'help': ['Education Team'],
 'archive': ['ACL · Editorial', 'Education Team'],
 'projects': ['Engineering'],
 'challenges': ['Education Team', 'Events Team'],
 'opportunities': ['Partnerships'],
 'schools': ['Partnerships'],
 'suggestions': ['Community Manager', 'Community Staff']}

# Public access does not require an opt-in role. Keep onboarding functional.
READ={'VIEW_CHANNEL','READ_MESSAGE_HISTORY'}
WRITE={'SEND_MESSAGES','SEND_MESSAGES_IN_THREADS','CREATE_PUBLIC_THREADS','ATTACH_FILES','EMBED_LINKS','SEND_POLLS','ADD_REACTIONS','USE_APPLICATION_COMMANDS','USE_EXTERNAL_EMOJIS','USE_EXTERNAL_STICKERS'}
VOICE={'CONNECT','SPEAK','STREAM','USE_VAD','USE_EMBEDDED_ACTIVITIES'}
MOD={'MANAGE_MESSAGES','MANAGE_THREADS','PIN_MESSAGES','BYPASS_SLOWMODE'}
BLOCK=WRITE|{'CREATE_PRIVATE_THREADS','SEND_VOICE_MESSAGES','SEND_TTS_MESSAGES','USE_EXTERNAL_APPS','MENTION_EVERYONE'}
BASE=READ|WRITE|VOICE|{'CHANGE_NICKNAME'}
ADMIN='Administrator'; CM='Community Manager'; MODERATOR='Moderator'
# Founder is an honorific; Directorate/Core Team gain team access only, not server administration.
# Publish rights follow responsibilities, not status or self-selected interests.
PUBLISH['cct']=[ADMIN,CM,'Events Team','ACL · Editorial']
LOCAL_MOD.update(general=[CM,'Community Staff'],discussion=[CM,'Community Staff'],intro=[CM,'Community Staff'],show=[CM,'Community Staff'],off=[CM,'Community Staff'],development=['Engineering'],schools=['Partnerships'],suggestions=[CM,'Community Staff'])

def mask(names):return sum(1<<BITS[n] for n in set(names))
def orderkey(r):return int(r['position']),-int(r['id'])
def norm(items):return sorted((str(o['id']),int(o['type']),int(o['allow']),int(o['deny'])) for o in items)
def acl(k,gid,ids):
    g={};d={}
    def add(n,a=(),b=()):g.setdefault(n,set()).update(a);d.setdefault(n,set()).update(b)
    if k in ('staff','internal'):
        add('@everyone',b=READ|BLOCK|VOICE)
        for n in set().union(*(set(PRIVATE[x]) for x in ORDER[k])):add(n,READ)
    elif k=='legacy' or k.startswith('archived:'):
        add('@everyone',b=READ|BLOCK|VOICE)
        for n in (ADMIN,'ACL · Internal'):add(n,READ|WRITE|VOICE)
    elif k in PRIVATE:
        add('@everyone',b=READ|BLOCK|VOICE)
        for n in PRIVATE[k]:add(n,READ if k in ('modlog','discordupdates') else READ|WRITE|(VOICE if k=='staffvoice' else set()))
        if k in ('modlog','discordupdates'):
            add('@everyone',b=MOD|{'MANAGE_WEBHOOKS'})
        if k=='staffvoice':add(CM,{'MUTE_MEMBERS','DEAFEN_MEMBERS','MOVE_MEMBERS'})
    elif k in PUBLISH:
        add('@everyone',READ,b=BLOCK)
        for n in PUBLISH[k]:add(n,{'SEND_MESSAGES','ATTACH_FILES','EMBED_LINKS','PIN_MESSAGES'})
        if k in ('news','brief','security','journal','labaccess','events','cct'):add('@everyone',{'ADD_REACTIONS'})
    elif k in TYPES:
        add('@everyone',READ|(VOICE|{'SEND_MESSAGES','ADD_REACTIONS','ATTACH_FILES','EMBED_LINKS'} if TYPES[k]==2 else WRITE))
        for n in LOCAL_MOD.get(k,[]):add(n,MOD)
        if TYPES[k]==2:
            add(CM,{'MUTE_MEMBERS','DEAFEN_MEMBERS','MOVE_MEMBERS'})
            if k=='talks':add('Education Team',{'MUTE_MEMBERS','MOVE_MEMBERS'})
    else:
        add('@everyone',READ|WRITE|VOICE)
    return [dict(id=gid if n=='@everyone' else ids[n],type=0,allow=str(mask(g[n])),deny=str(mask(d[n]-g[n]))) for n in sorted(g)]

def effective(gid,role_ids,base,ows):
    if base&8:return (1<<64)-1
    p=base; everyone=next((x for x in ows if str(x['id'])==gid),None)
    if everyone:p=(p&~int(everyone['deny']))|int(everyone['allow'])
    a=d=0
    for o in ows:
        if str(o['id']) in role_ids:a|=int(o['allow']);d|=int(o['deny'])
    return (p&~d)|a

def policy_checks(gid,ids,targets):
    def has(k,perm,*ns):
        b=mask(BASE)
        for n in ns:b|=mask(ROLES[n])
        return bool(effective(gid,[ids[n] for n in ns],b,targets[k])&mask([perm]))
    for k in targets:
        if k in PRIVATE or k in ('staff','internal','legacy') or k.startswith('archived:'):
            for n in SELF:
                if has(k,'VIEW_CHANNEL',n):raise RuntimeError('Self-role leakage: '+k+' / '+n)
            if has(k,'VIEW_CHANNEL'):raise RuntimeError('Public leakage: '+k)
        if k in PUBLISH:
            for n in SELF:
                if has(k,'SEND_MESSAGES',n):raise RuntimeError('Self-role publishing: '+k+' / '+n)
            if has(k,'SEND_MESSAGES') or has(k,'SEND_MESSAGES_IN_THREADS'):raise RuntimeError('Public publishing: '+k)
            for n in PUBLISH[k]:
                if not has(k,'SEND_MESSAGES',n):raise RuntimeError('Missing publisher: '+k+' / '+n)
    for k,ns in PRIVATE.items():
        for n in ns:
            if not has(k,'VIEW_CHANNEL',n):raise RuntimeError('Missing private access: '+k+' / '+n)
    for k,n in [('cylab','Engineering'),('cyris','Infrastructure'),('excon','Research'),('modlog','Community Staff')]:
        if has(k,'VIEW_CHANNEL',n):raise RuntimeError('Unexpected access '+k+' / '+n)
    for k in ('modlog','discordupdates'):
        for n in PRIVATE[k]:
            if has(k,'SEND_MESSAGES',n) or has(k,'MANAGE_MESSAGES',n):raise RuntimeError('Log modification '+k+' / '+n)
    for k,ns in LOCAL_MOD.items():
        for n in ns:
            if not has(k,'MANAGE_THREADS',n):raise RuntimeError('Missing local management '+k+' / '+n)
    for n in SELF:
        if ROLES[n]:raise RuntimeError('Unsafe self role '+n)

def api(token,method,path,body=None):
    req=Request('https://discord.com/api/v10'+path,data=None if body is None else json.dumps(body).encode(),method=method,headers={'Authorization':'Bot '+token,'Content-Type':'application/json','User-Agent':'DiscordBot (https://github.com/RandomUcet, 1.0)','X-Audit-Log-Reason':'Polygon%20permission%20reconciliation'})
    for _ in range(10):
        try:
            with urlopen(req,timeout=30) as resp:
                raw=resp.read();return json.loads(raw) if raw else None
        except HTTPError as e:
            raw=e.read().decode(errors='replace')
            if e.code==429:time.sleep(float(json.loads(raw).get('retry_after',1))+.25);continue
            raise RuntimeError(f'{method} {path}: HTTP {e.code}: {raw[:500]}') from None
    raise RuntimeError('Discord rate limit: stopped after 10 retries.')

def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')

def run(call,gid,storage=ROOT,check=False,confirm=input):
    base='/guilds/'+gid
    rp=storage/'state'/f'{gid}.json';sp=storage/'state'/f'{gid}-server.json'
    if not rp.exists() or not sp.exists():raise RuntimeError('Ulož skript do původní instalační složky se state/.')
    ids=json.loads(rp.read_text());state=json.loads(sp.read_text());cs=dict(state['channels'])
    # Archived default channels from original installer are also covered.
    for cid in state.get('archived',[]):cs['archived:'+cid]=cid
    if set(ids)!=set(ROLES) or len(set(ids.values()))!=len(ids) or gid in ids.values():raise RuntimeError('Neplatná mapa rolí.')
    needed=set(TYPES)|set(ORDER)
    if not needed<=cs.keys() or len(set(cs.values()))!=len(cs):raise RuntimeError('Neúplná nebo duplicitní mapa kanálů.')
    if set(cs)-needed-{'legacy'}-{k for k in cs if k.startswith('archived:')}:raise RuntimeError('Neznámé položky v mapě kanálů.')
    guild=call('GET',base);me=call('GET','/users/@me');member=call('GET',base+'/members/'+me['id']);rr=call('GET',base+'/roles');cc=call('GET',base+'/channels');on=call('GET',base+'/onboarding')
    rb={r['id']:r for r in rr};cb={c['id']:c for c in cc};assigned=[r for r in rr if r['id'] in member['roles'] or r['id']==gid]
    if not me.get('bot',True) or not any(int(r['permissions'])&8 for r in assigned):raise RuntimeError('Původní instalační bot potřebuje dočasně Administrator.')
    if gid not in rb:raise RuntimeError('Chybí @everyone.')
    highest=max(assigned,key=orderkey)
    for n,i in ids.items():
        r=rb.get(i)
        if not r or r.get('managed') or orderkey(r)>=orderkey(highest):raise RuntimeError('Role chybí, je spravovaná aplikací nebo příliš vysoko: '+n)
        if i in member['roles']:raise RuntimeError('Bot má přidělenu spravovanou Polygon roli: '+n+'; odeber ji botovi před migrací.')
    for n in ('Administrator','Moderator','Community Manager'):
        if any(orderkey(rb[ids[n]])<=orderkey(rb[ids[s]]) for s in SELF):raise RuntimeError('Role '+n+' musí být nad všemi samoobslužnými rolemi.')
    # A self-service prompt may never assign a privileged role or advertise a private channel.
    safe={ids[n] for n in SELF};public={cs[k] for k in TYPES if k not in PRIVATE}
    for prompt in on.get('prompts',[]):
        for option in prompt.get('options',[]):
            if not set(option.get('role_ids',[]))<=safe or not set(option.get('channel_ids',[]))<=public:raise RuntimeError('Nebezpečný onboarding: '+option.get('title','?')+'; zkontroluj role/kanály v nastavení.')
    if not set(on.get('default_channel_ids',[]))<=public:raise RuntimeError('Onboarding odkazuje na neveřejný nebo neznámý kanál.')
    valid=set(ids.values())|{gid}; category_ids={cs[k] for k in ORDER}|({cs['legacy']} if 'legacy' in cs else set())
    for k,cid in cs.items():
        c=cb.get(cid)
        if not c:raise RuntimeError('Chybí kanál: '+k)
        if k in needed|{'legacy'} and c['type']!=TYPES.get(k,4):raise RuntimeError('Nesouhlasí typ kanálu: '+k)
        if any(int(o['type'])!=0 or str(o['id']) not in valid for o in c.get('permission_overwrites',[])):raise RuntimeError('Vlastní ACL člena, bota nebo cizí role v '+c['name']+'; nebudu ji automaticky přepisovat.')
    # Stop on unknown children of managed categories, which could inherit changed access.
    for c in cc:
        if c['id'] not in cs.values() and c.get('parent_id') in category_ids:raise RuntimeError('Nespravovaný kanál v řízené kategorii: '+c['name'])
    for k,children in ORDER.items():
        for child in children:
            if cb[cs[child]].get('parent_id')!=cs[k]:raise RuntimeError('Kanál je v jiné kategorii: '+child)
    if on.get('enabled'):
        # Do not silently break the native onboarding requirement of writable defaults.
        defaults=set(on.get('default_channel_ids',[]))
        writable=[k for k in TYPES if cs[k] in defaults and k not in PRIVATE and k not in PUBLISH and TYPES[k] in (0,15)]
        if len(defaults)<7 or len(writable)<5:raise RuntimeError('Po změně by onboarding neměl alespoň 7 výchozích kanálů a 5 zapisovatelných. Zkontroluj defaults.')
    target={k:acl(k,gid,ids) for k in cs};policy_checks(gid,ids,target)
    role_target={i:str(mask(ROLES[n])) for n,i in ids.items()};role_target[gid]=str(mask(BASE))
    role_changes={i:p for i,p in role_target.items() if int(rb[i]['permissions'])!=int(p)}
    channel_changes={k:v for k,v in target.items() if norm(cb[cs[k]].get('permission_overwrites',[]))!=norm(v)}
    outside=[r['name'] for r in rr if r['id'] not in valid and int(r['permissions'])&8]
    extras=[c['name'] for c in cc if c['id'] not in cs.values()]
    print(f"TARGET: {guild['name']} ({gid}) | {len(ids)} roles + @everyone | {len(cs)} channels/categories")
    print('Role changes:',len(role_changes),'ACL changes:',len(channel_changes))
    for i,p in role_changes.items():
        old=int(rb[i]['permissions']);new=int(p)
        plus=[n for n,b in BITS.items() if (new&~old)&(1<<b)];minus=[n for n,b in BITS.items() if (old&~new)&(1<<b)]
        print('ROLE',rb[i]['name'],'+',','.join(plus) or '-', '| revoke:',','.join(minus) or '-')
    for k in channel_changes:print('ACL ',cb[cs[k]]['name'])
    if outside:print('WARNING: Existing external Administrator roles bypass all ACLs:',', '.join(outside))
    if extras:print('WARNING: Unmanaged channels outside our categories remain unchanged; @everyone affects their effective access:',', '.join(extras))
    if check:print('CHECK ONLY — no changes');return
    if not role_changes and not channel_changes:print('VERIFIED: no permission drift.');return
    if confirm('Keep server private during migration. Type server ID to apply: ').strip()!=gid:raise RuntimeError('Nepotvrzeno. Žádné změny.')
    backup=storage/'backups'/f'{gid}-permissions-{datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")}.json'
    save(backup,{'guild_id':gid,'roles':{i:rb[i]['permissions'] for i in role_target},'channels':{cs[k]:cb[cs[k]].get('permission_overwrites',[]) for k in cs}});print('BACKUP:',backup,flush=True)
    # First revoke obsolete permissions, then install restrictive ACLs before granting powers.
    for i,p in role_changes.items():
        reduced=int(rb[i]['permissions'])&int(p)
        if reduced!=int(rb[i]['permissions']):call('PATCH',base+'/roles/'+i,{'permissions':str(reduced)})
    # Categories first, then reread children because synced channels may have changed automatically.
    for k in cs:
        if cb[cs[k]]['type']==4 and k in channel_changes:
            call('PATCH','/channels/'+cs[k],{'permission_overwrites':target[k]});print('ACL',k,flush=True)
    refreshed={c['id']:c for c in call('GET',base+'/channels')}
    for k in sorted(cs,key=lambda k: 0 if k in PRIVATE or k in PUBLISH or k.startswith('archived:') else 1):
        if cb[cs[k]]['type']!=4 and norm(refreshed[cs[k]].get('permission_overwrites',[]))!=norm(target[k]):
            call('PATCH','/channels/'+cs[k],{'permission_overwrites':target[k]});print('ACL',k,flush=True)
    for i,p in role_changes.items():
        if int(rb[i]['permissions'])&int(p)!=int(p):call('PATCH',base+'/roles/'+i,{'permissions':p})
        print('ROLE',rb[i]['name'],flush=True)
    fresh_r={r['id']:r for r in call('GET',base+'/roles')};fresh_c={c['id']:c for c in call('GET',base+'/channels')}
    errors=[rb[i]['name'] for i,p in role_target.items() if i not in fresh_r or int(fresh_r[i]['permissions'])!=int(p)]
    errors += [k for k,v in target.items() if cs[k] not in fresh_c or norm(fresh_c[cs[k]].get('permission_overwrites',[]))!=norm(v)]
    # Read-back also verifies that appearance and hierarchy were preserved.
    for i in ids.values():
        if any(rb[i].get(x)!=fresh_r[i].get(x) for x in ('name','position','color','colors','icon','unicode_emoji','hoist','mentionable')):errors.append('visual drift '+rb[i]['name'])
    for k,i in cs.items():
        if any(cb[i].get(x)!=fresh_c[i].get(x) for x in ('name','type','parent_id','position')):errors.append('channel drift '+k)
    if errors:raise RuntimeError('Read-back failed: '+', '.join(errors)+'; backup '+str(backup))
    policy_checks(gid,ids,{k:fresh_c[cs[k]].get('permission_overwrites',[]) for k in cs})
    print('VERIFIED: role permissions, channel ACLs, visual properties. No role assignments or deletions. Review actual staff memberships and test with non-admin account before publishing.')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--guild',default='1579192544305221632');p.add_argument('--check',action='store_true');a=p.parse_args()
    if not re.fullmatch(r'\d{17,22}',a.guild):raise RuntimeError('Invalid guild ID')
    token=getpass.getpass('Bot token (hidden): ').strip()
    if not token:raise RuntimeError('Chybí token.')
    run(lambda m,p,b=None:api(token,m,p,b),a.guild,check=a.check)
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,KeyError) as e:print('PERMISSIONS FAILED:',e,file=sys.stderr);sys.exit(1)
