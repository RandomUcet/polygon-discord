"""Central CYLAB identity, bounded presence controller, and opt-in guild profile.
No role, channel or permission changes. Presence is bot-account-wide.
"""
import asyncio,datetime,hashlib,inspect,json,logging,time
from pathlib import Path
from dataclasses import dataclass
import discord

LOG=logging.getLogger('cylab.identity')
ORANGE=0xE15C19
GRAPHITE=0x313131
WHITE=0xFFFFFF
BRAND_NAME='CYLAB'
SIGNATURE='Technologie patří všem.'
PUBLISHER_NAMES={'news':'Directorate','brief':'Observatory','security':'Security Radar',
                 'journal':'Lab Journal','events':'Events','labaccess':'Open Lab'}
IDENTITIES={key:f'{BRAND_NAME} | {name}' for key,name in PUBLISHER_NAMES.items()}
SERVICE_ICON_FILES={key:('directorate' if key=='news' else 'observatory' if key=='brief' else key)+'.png' for key in IDENTITIES}
ROTATION_SECONDS=300
POLL_SECONDS=30
PROFILE_COOLDOWN=900
KINDS=('watching','listening','playing','custom')
DEFAULT_BIO='CYLAB | Česko-slovenská technologická komunita. Vzdělávání, kyberbezpečnost, projekty a komunitní akce.'

@dataclass(frozen=True)
class Presence:
    health:str
    kind:str
    text:str
    status:str

def health_state(maintenance,ready,installed,workers,panels_ok):
    if maintenance:return 'Maintenance'
    if not ready or not installed or not panels_ok:return 'Degraded'
    for row in workers.values():
        if row['state']=='disabled':continue
        if row['state'] in ('stopped','stale','failed','interrupted','pending') or row['last_success'] is None:
            return 'Degraded'
    return 'Operational'

def choose_presence(health,slot,members=None,events=None,manual=None):
    if health=='Maintenance':return Presence(health,'custom','CYLAB | Maintenance','dnd')
    if health!='Operational':return Presence('Degraded','custom','CYLAB | Degraded','idle')
    if manual:return Presence(health,manual[0],manual[1],'online')
    activities=(
        ('watching',f'{members} členů CYLAB' if type(members) is int and members>=0 else 'komunitu CYLAB'),
        ('listening','komunitě CYLAB'),
        ('playing','CYLAB | praktické výzvy'),
        ('custom',f'CYLAB | {events} nadcházejících akcí' if type(events) is int and events>=0 else 'CYLAB | Operational'),
    )
    kind,label=activities[slot%len(activities)]
    return Presence(health,kind,label,'online')

def activity(p):
    if p.kind=='custom':return discord.CustomActivity(name=p.text)
    return discord.Activity(type=getattr(discord.ActivityType,p.kind),name=p.text)

class IdentityStore:
    """Existing events DB: backup/restore covers policy and bounded administrative audit."""
    def __init__(self,db,guild):
        self.db,self.guild=db,str(guild)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS identity_policy(
          guild TEXT PRIMARY KEY, maintenance INTEGER NOT NULL DEFAULT 0,
          activity_kind TEXT, activity_text TEXT, activity_until INTEGER,
          profile_mode TEXT NOT NULL DEFAULT 'off', profile_key TEXT,
          profile_fingerprint TEXT, profile_attempt INTEGER NOT NULL DEFAULT 0,
          changed INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS identity_audit(
          id INTEGER PRIMARY KEY AUTOINCREMENT, guild TEXT NOT NULL,
          actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL,
          created INTEGER NOT NULL
        );
        """)
        db.commit()
    def policy(self):
        row=self.db.execute('SELECT * FROM identity_policy WHERE guild=?',(self.guild,)).fetchone()
        return dict(row) if row else dict(maintenance=0,activity_kind=None,activity_text=None,activity_until=None,
            profile_mode='off',profile_key=None,profile_fingerprint=None,profile_attempt=0)
    def audit(self,actor,action,detail):
        self.db.execute('INSERT INTO identity_audit(guild,actor,action,detail,created) VALUES(?,?,?,?,?)',
                        (self.guild,str(actor),action,detail[:300],int(time.time())))
        self.db.execute('DELETE FROM identity_audit WHERE guild=? AND id NOT IN (SELECT id FROM identity_audit WHERE guild=? ORDER BY id DESC LIMIT 500)',(self.guild,self.guild))
    def update(self,actor,action,detail,**values):
        allowed={'maintenance','activity_kind','activity_text','activity_until','profile_mode','profile_key','profile_fingerprint','profile_attempt'}
        if not values or not values.keys()<=allowed:raise ValueError('Neplatná politika identity.')
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO identity_policy(guild,changed) VALUES(?,?)',(self.guild,int(time.time())))
            self.db.execute('UPDATE identity_policy SET '+','.join(k+'=?' for k in values)+',changed=? WHERE guild=?',(*values.values(),int(time.time()),self.guild))
            self.audit(actor,action,detail)
    def record(self,actor,action,detail):
        with self.db:self.audit(actor,action,detail)
    def manual(self,actor,kind=None,label=None,minutes=60):
        if kind is None:return self.update(actor,'activity_auto','Automatická rotace',activity_kind=None,activity_text=None,activity_until=None)
        if kind not in KINDS or not isinstance(label,str) or not 1<=len(label.strip())<=100 or any(ord(c)<32 for c in label) or not 1<=minutes<=1440:
            raise ValueError('Aktivita: 1–100 znaků, platnost 1–1440 minut.')
        self.update(actor,'activity_manual',kind,activity_kind=kind,activity_text=label.strip(),activity_until=int(time.time())+minutes*60)

class ProfileCatalog:
    """Only operator-approved local PNG files, no uploads/URLs or generated artwork.
    Optional JSON is loaded from a fixed operator path; guild-specific entries.
    """
    def __init__(self,brand_dir,config=None):
        self.root=Path(brand_dir).resolve()
        self.config=Path(config) if config else None
    def load(self,guild_id):
        default={'avatar':'CYLAB_avatar_1080.png','banner':None,'bio':DEFAULT_BIO,'seasons':{}}
        if self.config is None:return default
        if not self.config.is_file():raise ValueError('Schválená konfigurace profilu není dostupná.')
        raw=json.loads(self.config.read_text(encoding='utf-8'))
        p=raw.get('guilds',{}).get(str(guild_id),{})
        if not isinstance(p,dict) or not p.keys()<={'avatar','banner','bio','seasons'}:raise ValueError('Neplatný profil.')
        return {**default,**p}
    def png(self,rel):
        if not isinstance(rel,str) or not rel.endswith('.png'):raise ValueError('Pouze schválené PNG.')
        p=(self.root/rel).resolve()
        if not p.is_relative_to(self.root) or not p.is_file() or p.stat().st_size>8*1024*1024:raise ValueError('Brand asset není dostupný.')
        data=p.read_bytes()
        if not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Neplatný PNG soubor.')
        return data
    def desired(self,guild,mode,key=None,day=None):
        cfg=self.load(guild);seasons=cfg['seasons']
        if not isinstance(seasons,dict):raise ValueError('Neplatný sezónní katalog.')
        day=day or datetime.date.today()
        selected=None
        if mode=='manual' and key!='standard':
            if key not in seasons:raise ValueError('Neznámá sezónní varianta.')
            selected=key
        if mode=='auto':
            for name,s in seasons.items():
                if not isinstance(s,dict) or not {'start','end','avatar'}<=s.keys():raise ValueError('Neplatná sezóna.')
                start=datetime.date.fromisoformat(str(day.year)+'-'+s['start'])
                end=datetime.date.fromisoformat(str(day.year)+'-'+s['end'])
                if (start<=day<=end if start<=end else day>=start or day<=end):
                    if selected is not None:raise ValueError('Překrývající se sezóny.')
                    selected=name
        if mode not in ('manual','auto'):raise ValueError('Profil není spravován.')
        bio=cfg['bio']
        if not isinstance(bio,str) or len(bio)>190:raise ValueError('Bio má maximálně 190 znaků.')
        result={'avatar':self.png(seasons[selected]['avatar'] if selected else cfg['avatar']),'bio':bio}
        if cfg['banner'] is not None:result['banner']=self.png(cfg['banner'])
        h=hashlib.sha256()
        for k,v in sorted(result.items()):h.update(k.encode()+b'\0'+(v if isinstance(v,bytes) else v.encode())+b'\0')
        return selected or 'standard',result,h.hexdigest()

class IdentityService:
    def __init__(self,bot,guild_id,store,catalog):
        self.bot,self.guild_id,self.store,self.catalog=bot,guild_id,store,catalog
        self.lock=asyncio.Lock();self.last=None;self.last_health=None;self.last_send=-1e9
        self.rotation_start=None;self.last_key=None;self.profile_lock=asyncio.Lock()
    async def tick(self,health,members,events,*,now=None):
        async with self.lock:
            now=time.monotonic() if now is None else now
            p=self.store.policy()
            manual=(p['activity_kind'],p['activity_text']) if p['activity_kind'] in KINDS and (p['activity_until'] or 0)>time.time() else None
            single=len(self.bot.guilds)==1 and self.bot.guilds[0].id==self.guild_id
            if not single:
                members=events=None
                # A guild admin's free-text override must not affect other guilds.
                manual=None
            if self.rotation_start is None or (self.last_health and self.last_health!='Operational' and health=='Operational'):
                self.rotation_start=now
            slot=int((now-self.rotation_start)//ROTATION_SECONDS)
            # Counts are sampled on entry to a rotation slot, not on every poll.
            # A change in guild scope is an exception to avoid disclosing counts.
            key=(health,manual,slot if health=='Operational' and manual is None else None,single)
            if self.last is not None and key==self.last_key:return
            chosen=choose_presence(health,slot,members,events,manual)
            if now-self.last_send<POLL_SECONDS:return
            if chosen!=self.last:
                self.last_send=now
                await asyncio.wait_for(self.bot.change_presence(activity=activity(chosen),status=getattr(discord.Status,chosen.status)),timeout=10)
                self.last=chosen
                if health!=self.last_health:self.store.record('system','health_presence',health)
                self.last_health=health
            self.last_key=key

    async def sync_profile(self):
        # REST profile writes are not part of the 30s presence loop.
        async with self.profile_lock:
            p=self.store.policy()
            if p['profile_mode']=='off':return
            try:await self.profile(p)
            except (ValueError,TypeError,AttributeError,discord.HTTPException,asyncio.TimeoutError,OSError) as exc:
                LOG.warning('Guild profile not verified: %s',type(exc).__name__)
                self.store.record('system','profile_unverified',type(exc).__name__)

    async def profile(self,p):
        variant,fields,fingerprint=self.catalog.desired(self.guild_id,p['profile_mode'],p['profile_key'])
        if fingerprint==p['profile_fingerprint'] or time.time()-p['profile_attempt']<PROFILE_COOLDOWN:return
        g=await asyncio.wait_for(self.bot.fetch_guild(self.guild_id),timeout=10)
        m=await asyncio.wait_for(g.fetch_member(self.bot.user.id),timeout=10)
        if g.id!=self.guild_id or m.id!=self.bot.user.id or not m.bot:raise ValueError('Identita bota nesouhlasí.')
        if not fields.keys()<=inspect.signature(m.edit).parameters.keys():raise ValueError('discord.py nepodporuje profilové parametry.')
        current=self.store.policy()
        if any(current[k]!=p[k] for k in ('profile_mode','profile_key','profile_fingerprint','profile_attempt')):return
        self.store.update('system','profile_attempt',variant,profile_attempt=int(time.time()))
        edited=await asyncio.wait_for(m.edit(**fields,reason='CYLAB: schválená identita serveru'),timeout=30)
        fresh=await asyncio.wait_for(g.fetch_member(m.id),timeout=10)
        if not edited or fresh.id!=m.id or edited.id!=m.id:raise ValueError('Profil nebyl potvrzen.')
        for k in ('avatar','banner'):
            if k in fields:
                actual=getattr(fresh,'guild_'+k,None);returned=getattr(edited,'guild_'+k,None)
                if actual is None or returned is None or actual.key!=returned.key:raise ValueError('Profilový obrázek nebyl ověřen.')
        # Discord Member does not expose a separately readable bio in every library version.
        current=self.store.policy()
        if (current['profile_mode'],current['profile_key'])!=(p['profile_mode'],p['profile_key']):
            self.store.record('system','profile_accepted_previous_policy',variant)
            return
        self.store.update('system','profile_accepted',variant+'; avatar/banner readback; bio API accepted',profile_fingerprint=fingerprint)
