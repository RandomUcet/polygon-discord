"""Local configuration and state, independent of Discord transport."""
import json, os, re, sqlite3, tempfile
from pathlib import Path

def connect_sqlite(path,*,foreign_keys=True,secure_delete=False,wal=False,busy_timeout=5000):
    """Consistent resilient SQLite connection defaults for local CYLAB stores."""
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(p)
    db.row_factory=sqlite3.Row
    db.execute(f'PRAGMA busy_timeout={int(busy_timeout)}')
    if foreign_keys:db.execute('PRAGMA foreign_keys=ON')
    if secure_delete:db.execute('PRAGMA secure_delete=ON')
    if wal:
        try:db.execute('PRAGMA journal_mode=WAL')
        except sqlite3.OperationalError:pass
    return db
GUILD = 1579192544305221632
STAFF = ('Administrator', 'Moderator')
# Community supervision is distinct from access to pre-existing private ticket ACLs.
MODERATION_STAFF = ('Administrator', 'Community Manager', 'Moderator')
# Active core publishers in the consolidated topology; optional/legacy publishers remain
# supported when mapped without forcing obsolete channels to exist on pruned/fresh servers.
REQUIRED_PUBLISH = frozenset(('news', 'brief', 'security', 'events'))
OPTIONAL_PUBLISH = frozenset(('journal', 'labaccess'))
PUBLISH = {
    'brief': ('CYLAB / Brief', 0x313131, ('ACL · Editorial', 'Community Manager', 'Administrator')),
    'security': ('CYLAB / Security Radar', 0xAB400D, ('ACL · Editorial', 'Community Manager', 'Administrator')),
    'events': ('CYLAB / Events', 0xE15C19, ('Events Team', 'Community Manager', 'Administrator')),
    'news': ('CYLAB / Bulletin', 0xE15C19, ('ACL · Editorial', 'Community Manager', 'Administrator')),
    'journal': ('CYLAB / Lab Journal', 0x313131, ('Infrastructure', 'ACL · Editorial', 'Administrator')),
    'labaccess': ('CYLAB / Open Lab', 0x313131, ('Infrastructure', 'Administrator')),
}
ROLE_KEYS = set(STAFF) | set(MODERATION_STAFF) | {n for k in REQUIRED_PUBLISH for n in PUBLISH[k][2]} | {'Infrastructure'}
CHANNEL_KEYS = {'feedback', 'general', 'rules', 'directory', 'help', *REQUIRED_PUBLISH}
TOPIC = 'POLYGON-TICKET:v1:'
TICKET_TYPES = {'support':'Pomoc a dotazy','safety':'Bezpečnost a moderace','collab':'Spolupráce','lab':'Laboratoř a přístup'}

def snowflake(x):
    if not re.fullmatch(r'[0-9]{17,22}', str(x)): raise ValueError('Neplatné Discord ID')
    return int(x)

def desk_parent(channels):
    return channels.get('feedback') or channels.get('commons')

def load_install(root, guild):
    root=Path(root)/'state'; guild=snowflake(guild)
    roles=json.loads((root/f'{guild}.json').read_text())
    channels=json.loads((root/f'{guild}-server.json').read_text())['channels']
    required=CHANNEL_KEYS if 'feedback' in channels else (CHANNEL_KEYS-{'feedback'})|{'commons'}
    for needed, data in [(ROLE_KEYS, roles),(required, channels)]:
        if needed-set(data): raise ValueError('Chybí ID: '+', '.join(sorted(needed-set(data))))
        ids=[snowflake(v) for v in data.values()]
        if len(set(ids))!=len(ids) or guild in ids: raise ValueError('Neplatná mapa ID')
    if set(map(int,roles.values())) & set(map(int,channels.values())): raise ValueError('Kolize ID')
    return {k:int(v) for k,v in roles.items()}, {k:int(v) for k,v in channels.items()}

def authorized(user_id, owner_id, member_roles, role_ids, names):
    return user_id == owner_id or bool(set(member_roles) & {role_ids[n] for n in names if n in role_ids})

def ticket_topic(owner, kind):
    if kind not in TICKET_TYPES: raise ValueError('Neplatný typ ticketu')
    return f'{TOPIC}{snowflake(owner)}:{kind}'

def parse_ticket(topic):
    m=re.fullmatch(re.escape(TOPIC)+r'([0-9]{17,22}):([a-z]+)', topic or '')
    return (int(m[1]),m[2]) if m and m[2] in TICKET_TYPES else None

def stat_names(count, online):
    return {'members':f'👥 │ Členové: ~{count}' if count is not None else '👥 │ Členové: —', 'online':f'🟢 │ Online: ~{online}' if online is not None else '🟢 │ Online: —'}

class State:
    def __init__(self,path,guild):
        self.path=Path(path);self.guild=guild
        self.data=json.loads(self.path.read_text()) if self.path.exists() else {'guild':guild,'objects':{}}
        if self.data['guild']!=guild:raise ValueError('Stav patří jinému serveru')
        for v in self.data['objects'].values():snowflake(v)
    def get(self,k):return self.data['objects'].get(k)
    def put(self,k,v):
        self.data['objects'][k]=snowflake(v); self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix='.state-')
        try:
            with os.fdopen(fd,'w') as f:json.dump(self.data,f,indent=2);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)


def staging_target(guild,confirmation,installer,data):
    """Development-only live launch guard. Offline imports remain supported."""
    if guild is None or confirmation is None or not installer or not data:
        raise ValueError('Vývojová verze vyžaduje výslovné ID staging serveru, potvrzení a oddělené cesty.')
    gid=snowflake(guild)
    if gid==GUILD:raise ValueError('Vývojová verze nesmí být spuštěna na produkčním serveru.')
    if snowflake(confirmation)!=gid:raise ValueError('Potvrzení staging serveru nesouhlasí.')
    root=Path(data).resolve();install=Path(installer).resolve()
    if root==install or root.is_relative_to(install) or install.is_relative_to(root):
        raise ValueError('Staging data a instalační mapy musí být oddělené adresáře.')
    if (root.parent/'upgrade-report.json').exists() or (root.parent/'manifest.json').exists():
        raise ValueError('Offline migrační kopie nebo záloha není určena k přímému spuštění.')
    load_install(install,gid)
    if root.exists():
        if not root.is_dir():raise ValueError('Staging data nejsou adresář.')
        state=root/'state.json'
        if state.is_symlink():raise ValueError('Staging stav nesmí být symbolický odkaz.')
        if state.exists():State(state,gid)
        elif any(p.name!='.runtime.lock' for p in root.iterdir()):
            raise ValueError('Neprázdná data bez ověřeného ID serveru nelze spustit.')
    return gid,install,root

def bind_staging_state(root,gid):
    """Called under exclusive_runtime before opening any database."""
    state=root/'state.json'
    if state.exists():
        State(state,gid);return
    if any(p.name!='.runtime.lock' for p in root.iterdir()):
        raise ValueError('Neprázdná data bez ověřeného ID serveru nelze spustit.')
    fd=os.open(state,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:
        json.dump({'guild':gid,'objects':{}},stream)
        stream.flush();os.fsync(stream.fileno())
