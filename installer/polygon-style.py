#!/usr/bin/env python3
"""Polygon visual migration. Name-only updates, using installer IDs, no role/ACL changes."""
import argparse, datetime, getpass, json, os, re, sys
from pathlib import Path
from builder import api, key
ROOT=Path(__file__).resolve().parent
MANIFEST = {'roles': {'── GOVERNANCE ──': '━━・GOVERNANCE・━━', 'Founder': '◆ Founder', 'Directorate': '◆ Directorate', 'Administrator': '◆ Administrator', 'Community Manager': '◆ Community Manager', 'Moderator': '◆ Moderator', '── TEAMS ──': '━━・TEAMS・━━', 'Core Team': '▰ Core Team', 'Community Staff': '▰ Community Staff', 'Infrastructure': '▰ Infrastructure', 'Engineering': '▰ Engineering', 'Research': '▰ Research', 'Education Team': '▰ Education Team', 'Events Team': '▰ Events Team', 'Media & Design': '▰ Media & Design', 'Partnerships': '▰ Partnerships', '── RECOGNITION ──': '━━・RECOGNITION・━━', 'Polygon Fellow': '✦ Polygon Fellow', 'Honorary Member': '✦ Honorary Member', 'Mentor': '✦ Mentor', 'Contributor': '✦ Contributor', 'Knowledge Author': '✦ Knowledge Author', 'Pioneer': '✦ Pioneer', 'Alumni': '✦ Alumni', '── AFFILIATION ──': '━━・AFFILIATION・━━', 'Partner': '◇ Partner', 'School Representative': '◇ School Representative', 'Industry Representative': '◇ Industry Representative', 'Student · SŠ': '◇ Student · SŠ', 'Student · VŠ': '◇ Student · VŠ', 'Educator': '◇ Educator', 'IT Professional': '◇ IT Professional', 'Researcher': '◇ Researcher', 'Career Starter': '◇ Career Starter', 'Enthusiast': '◇ Enthusiast', '── SPECIALIZATION ──': '━━・SPECIALIZATION・━━', 'Cybersecurity': '⌁ Cybersecurity', 'Networking': '⌁ Networking', 'Linux': '⌁ Linux', 'Software Development': '⌁ Software Development', 'DevOps & Cloud': '⌁ DevOps & Cloud', 'Virtualization': '⌁ Virtualization', 'Homelab': '⌁ Homelab', 'Hardware': '⌁ Hardware', 'Artificial Intelligence': '⌁ Artificial Intelligence', 'OSINT': '⌁ OSINT', 'DFIR': '⌁ DFIR', 'UI/UX Design': '⌁ UI/UX Design', 'Red Team': '⌁ Red Team', 'Blue Team': '⌁ Blue Team', 'Threat Intelligence': '⌁ Threat Intelligence', 'GRC & Compliance': '⌁ GRC & Compliance', 'Cryptography': '⌁ Cryptography', 'Digital Privacy': '⌁ Digital Privacy', 'Web Development': '⌁ Web Development', 'Game Development': '⌁ Game Development', 'Data Engineering': '⌁ Data Engineering', 'System Administration': '⌁ System Administration', 'Telecommunications': '⌁ Telecommunications', 'Machine Learning': '⌁ Machine Learning', 'Robotics': '⌁ Robotics', 'Electronics & IoT': '⌁ Electronics & IoT', 'Data Science': '⌁ Data Science', 'Technology Law': '⌁ Technology Law', 'Project Management': '⌁ Project Management', 'Technology Policy': '⌁ Technology Policy', 'Space Technology': '⌁ Space Technology', '── SUBSCRIPTIONS ──': '━━・SUBSCRIPTIONS・━━', 'Notify · Announcements': '↳ Notify · Announcements', 'Notify · Security Alerts': '↳ Notify · Security Alerts', 'Notify · Tech News': '↳ Notify · Tech News', 'Notify · CTF & Challenges': '↳ Notify · CTF & Challenges', 'Notify · Workshops & Talks': '↳ Notify · Workshops & Talks', 'Notify · Opportunities': '↳ Notify · Opportunities', 'Notify · Community Events': '↳ Notify · Community Events', 'Notify · CzechCybertron': '↳ Notify · CzechCybertron', 'Notify · Open Source': '↳ Notify · Open Source', 'Notify · Lab Updates': '↳ Notify · Lab Updates', 'Notify · Surveys': '↳ Notify · Surveys', '── HISTORY ──': '━━・HISTORY・━━', 'CzechCybertron 2027': '✧ CzechCybertron 2027', 'CTF Champion': '✧ CTF Champion', 'Bug Hunter': '✧ Bug Hunter', 'Lab Builder': '✧ Lab Builder', 'Pizza Division': '✧ Pizza Division', '── SYSTEM ──': '━━・SYSTEM・━━', 'Community': '▪ Community', 'SYS · Linked Account': '▪ SYS · Linked Account', 'ACL · CYLAB': '▪ ACL · CYLAB', 'ACL · CYRIS': '▪ ACL · CYRIS', 'ACL · EXCON': '▪ ACL · EXCON', 'ACL · Beta Testing': '▪ ACL · Beta Testing', 'ACL · Editorial': '▪ ACL · Editorial', 'ACL · Internal': '▪ ACL · Internal'}, 'channels': {'info': {'type': 4, 'old': ['00 / POLYGON', '01 ━ POLYGON'], 'name': '━━・🧭 POLYGON・━━'}, 'welcome': {'type': 0, 'old': ['start-here', 'vítej'], 'name': '「👋」vítej'}, 'rules': {'type': 0, 'old': ['pravidla', 'pravidla'], 'name': '「📜」pravidla'}, 'news': {'type': 0, 'old': ['oznámení', 'oznámení'], 'name': '「📢」oznámení'}, 'directory': {'type': 0, 'old': ['rozcestník', 'rozcestník'], 'name': '「🧭」rozcestník'}, 'commons': {'type': 4, 'old': ['01 / COMMUNITY', '02 ━ KOMUNITA'], 'name': '━━・💬 KOMUNITA・━━'}, 'general': {'type': 0, 'old': ['atrium', 'komunita'], 'name': '「💬」komunita'}, 'intro': {'type': 0, 'old': ['představ-se', 'představení'], 'name': '「👤」představení'}, 'discussion': {'type': 0, 'old': ['technologická-diskuse', 'technologie'], 'name': '「💻」technologie'}, 'off': {'type': 0, 'old': ['off-topic', 'mimo-téma'], 'name': '「☕」mimo-téma'}, 'show': {'type': 0, 'old': ['showcase', 'co-tvoříme'], 'name': '「🛠」co-tvoříme'}, 'lobby': {'type': 2, 'old': ['Atrium', 'Atrium'], 'name': '「🎙」 Atrium'}, 'after': {'type': 2, 'old': ['After Hours', 'After Hours'], 'name': '「🌙」 After Hours'}, 'knowledge': {'type': 4, 'old': ['02 / KNOWLEDGE', '03 ━ ZNALOSTI'], 'name': '━━・📚 ZNALOSTI・━━'}, 'help': {'type': 15, 'old': ['technická-poradna', 'poradna'], 'name': '「🧩」poradna'}, 'archive': {'type': 15, 'old': ['knowledge-base', 'znalostní-báze'], 'name': '「📚」znalostní-báze'}, 'brief': {'type': 0, 'old': ['polygon-brief', 'polygon-brief'], 'name': '「📰」polygon-brief'}, 'security': {'type': 0, 'old': ['security-radar', 'security-radar'], 'name': '「📡」security-radar'}, 'talks': {'type': 2, 'old': ['Workshop / Talks', 'Workshop'], 'name': '「🎓」 Workshop'}, 'lab': {'type': 4, 'old': ['03 / LABORATORY', '04 ━ LABORATOŘ'], 'name': '━━・🧪 LABORATOŘ・━━'}, 'projects': {'type': 15, 'old': ['projekty', 'projekty'], 'name': '「🧪」projekty'}, 'journal': {'type': 0, 'old': ['lab-journal', 'lab-journal'], 'name': '「📓」lab-journal'}, 'challenges': {'type': 15, 'old': ['challenges', 'výzvy-a-ctf'], 'name': '「🚩」výzvy-a-ctf'}, 'labaccess': {'type': 0, 'old': ['open-lab', 'open-lab'], 'name': '「🖥」open-lab'}, 'development': {'type': 0, 'old': ['development', 'vývoj'], 'name': '「⌨️」vývoj'}, 'workroom': {'type': 2, 'old': ['Project Room', 'Project Room'], 'name': '「🔧」 Project Room'}, 'network': {'type': 4, 'old': ['04 / NETWORK', '05 ━ PŘÍLEŽITOSTI'], 'name': '━━・🌐 SÍŤ A PŘÍLEŽITOSTI・━━'}, 'opportunities': {'type': 15, 'old': ['příležitosti', 'příležitosti'], 'name': '「💼」příležitosti'}, 'schools': {'type': 0, 'old': ['školy-a-spolupráce', 'školy-a-spolupráce'], 'name': '「🌐」školy-a-spolupráce'}, 'events': {'type': 0, 'old': ['events', 'kalendář-akcí'], 'name': '「📅」kalendář-akcí'}, 'cct': {'type': 0, 'old': ['czechcybertron', 'czechcybertron'], 'name': '「⚡」czechcybertron'}, 'feedback': {'type': 4, 'old': ['05 / COMMUNITY DESK', '06 ━ COMMUNITY DESK'], 'name': '━━・🛟 COMMUNITY DESK・━━'}, 'suggestions': {'type': 15, 'old': ['návrhy', 'nápady-a-feedback'], 'name': '「💡」nápady-a-feedback'}, 'support': {'type': 0, 'old': ['kontakt-a-bezpečnost', 'kontakt-a-bezpečnost'], 'name': '「🛟」kontakt-a-bezpečnost'}, 'staff': {'type': 4, 'old': ['90 / OPERATIONS', '90 ━ PROVOZ'], 'name': '━━・⚙️ PROVOZ・━━'}, 'staff-chat': {'type': 0, 'old': ['staff-room', 'koordinace'], 'name': '「📋」koordinace'}, 'modlog': {'type': 0, 'old': ['automod-log', 'moderace-log'], 'name': '「🛡」moderace-log'}, 'discordupdates': {'type': 0, 'old': ['discord-updates', 'discord-updates'], 'name': '「🔔」discord-updates'}, 'editorial': {'type': 0, 'old': ['editorial', 'redakce'], 'name': '「✍️」redakce'}, 'staffvoice': {'type': 2, 'old': ['Operations', 'Operations'], 'name': '「🎙」 Operations'}, 'internal': {'type': 4, 'old': ['91 / PROJECT ACCESS', '91 ━ PROJEKTY'], 'name': '━━・🔒 PROJEKTY・━━'}, 'internal-chat': {'type': 0, 'old': ['internal', 'polygon-team'], 'name': '「🔒」polygon-team'}, 'cylab': {'type': 0, 'old': ['cylab', 'cylab'], 'name': '「🖥」cylab'}, 'cyris': {'type': 0, 'old': ['cyris', 'cyris'], 'name': '「💠」cyris'}, 'excon': {'type': 0, 'old': ['excon', 'czechcybertron-excon'], 'name': '「🎯」czechcybertron-excon'}, 'beta': {'type': 0, 'old': ['beta-testing', 'beta-testing'], 'name': '「🧪」beta-testing'}, 'legacy': {'type': 4, 'old': ['99 ━ ARCHIV', '99 / LEGACY', '99 / ARCHIVE', '99 / ARCHIV'], 'name': '━━・📦 ARCHIV・━━', 'optional': True}}}

def make_plan(gid, role_ids, channel_ids, roles, channels, bot_roles, restore=None):
    byrole={str(r['id']):r for r in roles}; bychan={str(c['id']):c for c in channels}
    highest=max(bot_roles,key=key)
    if not any(int(r['permissions'])&8 for r in bot_roles):
        raise RuntimeError('Použij původního instalačního bota s dočasným Administrator; po změně právo odeber.')
    plan=[]
    def add(kind,obj,target,accepted):
        old=obj['name']; rid=str(obj['id'])
        if old==target:return
        if old not in accepted:raise RuntimeError(f'Ruční přejmenování {old!r} ({rid}); zkontroluj před migrací.')
        if kind=='role' and (obj.get('managed') or rid==gid or key(obj)>=key(highest)):
            raise RuntimeError(f'Role {old} je spravovaná aplikací nebo není pod botem.')
        plan.append({'kind':kind,'id':rid,'before':old,'after':target})
    if restore is not None:
        for entry in restore:
            k=entry['kind'];rid=str(entry['id']); lookup=byrole if k=='role' else bychan
            if k not in ('role','channel') or rid not in (set(role_ids.values()) if k=='role' else set(channel_ids.values())) or rid not in lookup:raise RuntimeError('Neplatný objekt v záloze: '+rid)
            add(k,lookup[rid],entry['before'],[entry['after']])
    else:
        if set(role_ids)!=set(MANIFEST['roles']) or len(set(role_ids.values()))!=len(role_ids):raise RuntimeError('Mapa rolí neodpovídá původní instalaci.')
        if len(set(channel_ids.values()))!=len(channel_ids):raise RuntimeError('Duplicitní ID kanálů.')
        for name,target in MANIFEST['roles'].items():
            rid=role_ids[name]; obj=byrole.get(rid)
            if not obj:raise RuntimeError('Chybí role '+name)
            if any(r['name']==target and str(r['id'])!=rid for r in roles):raise RuntimeError('Kolize názvu role '+target)
            add('role',obj,target,[name])
        for name,spec in MANIFEST['channels'].items():
            if spec.get('optional') and name not in channel_ids:continue
            cid=channel_ids.get(name); obj=bychan.get(cid)
            if not obj or obj['type']!=spec['type']:raise RuntimeError('Chybí kanál / nesouhlasí typ '+name)
            if spec.get('optional') and obj['name'] not in spec['old']+[spec['name']]:continue
            add('channel',obj,spec['name'],spec['old'])
    return plan

def run(call,gid,check=False,restore_path=None,storage=ROOT,confirm=input):
    base='/guilds/'+gid
    roles=call('GET',base+'/roles'); channels=call('GET',base+'/channels'); guild=call('GET',base)
    me=call('GET','/users/@me'); member=call('GET',base+'/members/'+me['id'])
    bot_roles=[r for r in roles if r['id'] in member['roles'] or r['id']==gid]
    role_ids=json.loads((storage/'state'/f'{gid}.json').read_text())
    channel_ids=json.loads((storage/'state'/f'{gid}-server.json').read_text())['channels']
    restore=None
    if restore_path:
        old=json.loads(Path(restore_path).read_text());
        if old['guild_id']!=gid:raise RuntimeError('Záloha patří jinému serveru.')
        restore=old['changes']
    plan=make_plan(gid,role_ids,channel_ids,roles,channels,bot_roles,restore)
    print(f"TARGET: {guild['name']} ({gid}) — {len(plan)} změn názvů")
    for row in plan:print(f"{row['kind']:7} {row['before']} → {row['after']}")
    if not plan or check:return
    if confirm('Pro potvrzení napiš ID serveru: ').strip()!=gid:raise RuntimeError('Nepotvrzeno. Žádné změny.')
    dest=storage/'backups';dest.mkdir(parents=True,exist_ok=True)
    backup=dest/f"{gid}-style-{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
    fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:json.dump({'guild_id':gid,'changes':plan},f,ensure_ascii=False,indent=2)
    print('BACKUP:',backup,flush=True)
    for row in plan:
        path=(base+'/roles/' if row['kind']=='role' else '/channels/')+row['id']
        out=call('PATCH',path,{'name':row['after']})
        if out.get('name')!=row['after']:raise RuntimeError('Discord normalizoval název: '+str(out.get('name'))+'; zastavuji, záloha zůstává.')
        print('OK',row['after'],flush=True)
    fresh_roles={r['id']:r for r in call('GET',base+'/roles')};fresh_channels={c['id']:c for c in call('GET',base+'/channels')}
    for row in plan:
        target=(fresh_roles if row['kind']=='role' else fresh_channels)[row['id']]
        if target['name']!=row['after']:raise RuntimeError('Ověření názvu selhalo '+row['after'])
    # Detect any unexpected security/position changes; never overwrite them.
    for old in roles:
        new=fresh_roles.get(old['id']);fields=('permissions','position','hoist','mentionable','color','colors','icon','unicode_emoji')
        if not new or any(old.get(k)!=new.get(k) for k in fields):raise RuntimeError('Neočekávaná změna role '+old['name'])
    def acl(c):return sorted((o['id'],int(o['type']),int(o['allow']),int(o['deny'])) for o in c.get('permission_overwrites',[]))
    for old in channels:
        new=fresh_channels.get(old['id'])
        if not new or acl(old)!=acl(new) or any(old.get(k)!=new.get(k) for k in ('type','parent_id','position')):raise RuntimeError('Neočekávaná změna kanálu '+old['name'])
    print('VERIFIED: názvy, původní práva, pozice a barvy zachovány.')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--guild',default='1579192544305221632');p.add_argument('--check',action='store_true');p.add_argument('--restore',type=Path);a=p.parse_args()
    if not re.fullmatch(r'\d{17,22}',a.guild):raise RuntimeError('Neplatné ID')
    token=getpass.getpass('Bot token (hidden): ').strip()
    if not token:raise RuntimeError('Chybí token')
    run(lambda m,p,b=None:api(token,m,p,b),a.guild,a.check,a.restore)
if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,KeyError) as e:print('STYLE FAILED:',e,file=sys.stderr);sys.exit(1)
