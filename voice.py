"""Durable identity and empty-room lifecycle. No voice recordings or attendance history."""
import json,sqlite3,time,uuid,unicodedata
from pathlib import Path

CAPACITY=12
GRACE=120
MODES={'public':'Veřejná','locked':'Uzamčená','private':'Soukromá (skrytá)'}
MAX_ACCESS=25
def room_name(value):
    value=value.strip()
    if not 3<=len(value)<=65 or any(unicodedata.category(c).startswith('C') for c in value) or any(c in value for c in '<>@'):
        raise ValueError('Název musí mít 3–65 znaků, bez zmínek a řídicích znaků.')
    return '「🎙」 '+value

class VoiceRooms:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS voice_rooms(
          key TEXT PRIMARY KEY, owner TEXT NOT NULL UNIQUE, channel TEXT UNIQUE,
          name TEXT NOT NULL, created INTEGER NOT NULL, empty_since INTEGER
        );
        """)
        if 'mode' not in {r['name'] for r in self.db.execute('PRAGMA table_info(voice_rooms)')}:
            self.db.execute("ALTER TABLE voice_rooms ADD COLUMN mode TEXT NOT NULL DEFAULT 'public'")
        self.db.execute('''CREATE TABLE IF NOT EXISTS voice_pending(
          key TEXT PRIMARY KEY, action TEXT NOT NULL, before_value TEXT NOT NULL,
          after_value TEXT NOT NULL, created INTEGER NOT NULL
        )''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS voice_access(
          key TEXT NOT NULL REFERENCES voice_rooms(key) ON DELETE CASCADE,
          member TEXT NOT NULL, access TEXT NOT NULL CHECK(access IN ('allow','deny')),
          PRIMARY KEY(key,member)
        )''')
        self.db.commit()
    def pending(self,key):
        row=self.db.execute('SELECT * FROM voice_pending WHERE key=?',(key,)).fetchone()
        if not row:return None
        return {'action':row['action'],'before':json.loads(row['before_value']),'after':json.loads(row['after_value']),'created':row['created']}
    def pending_list(self):
        return [{'key':r['key'],'action':r['action'],'before':json.loads(r['before_value']),'after':json.loads(r['after_value']),'created':r['created']} for r in self.db.execute('SELECT * FROM voice_pending ORDER BY created')]
    def begin_change(self,key,action,before,after):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key) or before==after:raise ValueError('Místnost čeká na ověření nebo se hodnota nemění.')
        if action=='name':
            if before!=r['name'] or not isinstance(after,str) or not after.startswith('「🎙」 ') or room_name(after[len('「🎙」 '):])!=after:raise ValueError('Neplatná změna názvu.')
        elif action=='limit':
            if any(type(v) is not int or not 0<=v<=25 for v in (before,after)):raise ValueError('Neplatný limit.')
        elif action=='lock':
            if any(type(v) is not bool for v in (before,after)):raise ValueError('Neplatný zámek.')
        elif action=='mode':
            if any(v not in MODES for v in (before,after)):raise ValueError('Neplatný režim místnosti.')
        elif action=='acl':
            for v in (before,after):
                if not isinstance(v,dict) or set(v)!={'owner','mode','access'} or v['mode'] not in MODES or not isinstance(v['owner'],str):raise ValueError('Neplatná práva místnosti.')
                a=v['access']
                if set(a)!={'allow','deny'} or len(a['allow'])+len(a['deny'])>MAX_ACCESS or len(set(a['allow']+a['deny']))!=len(a['allow'])+len(a['deny']) or v['owner'] in a['allow']+a['deny']:raise ValueError('Neplatné výjimky místnosti.')
            if before['owner']!=r['owner'] or before['access']!=self.access_list(key):raise ValueError('Původní práva se změnila.')
            if after['owner']!=before['owner'] and (self.by_owner(after['owner']) or self.owner_reserved(after['owner'])):raise ValueError('Člen už vlastní místnost nebo čeká na převzetí.')
        else:raise ValueError('Neplatná změna.')
        with self.db:
            self.db.execute('INSERT INTO voice_pending VALUES(?,?,?,?,?)',(key,action,json.dumps(before),json.dumps(after),int(time.time())))
            self.db.execute('UPDATE voice_rooms SET empty_since=NULL WHERE key=?',(key,))
    def reconcile_change(self,key,observed):
        p=self.pending(key)
        if not p or not self.get(key) or type(observed) is not type(p['before']) or observed not in (p['before'],p['after']):
            raise ValueError('Skutečný stav neodpovídá evidované změně.')
        with self.db:
            if p['action']=='name':self.db.execute('UPDATE voice_rooms SET name=? WHERE key=?',(observed,key))
            elif p['action']=='mode':self.db.execute('UPDATE voice_rooms SET mode=? WHERE key=?',(observed,key))
            elif p['action']=='lock':self.db.execute('UPDATE voice_rooms SET mode=? WHERE key=?',('locked' if observed else 'public',key))
            elif p['action']=='acl':
                self.db.execute('UPDATE voice_rooms SET owner=?,mode=? WHERE key=?',(observed['owner'],observed['mode'],key))
                self.db.execute('DELETE FROM voice_access WHERE key=?',(key,))
                self.db.executemany('INSERT INTO voice_access(key,member,access) VALUES(?,?,?)',[(key,uid,kind) for kind,ids in observed['access'].items() for uid in ids])
            self.db.execute('DELETE FROM voice_pending WHERE key=?',(key,))
            self.db.execute('UPDATE voice_rooms SET empty_since=NULL WHERE key=?',(key,))
        return observed==p['after']
    def access_list(self,key):
        rows=self.db.execute('SELECT member,access FROM voice_access WHERE key=? ORDER BY member',(key,)).fetchall()
        return {'allow':[r['member'] for r in rows if r['access']=='allow'],'deny':[r['member'] for r in rows if r['access']=='deny']}
    def owner_reserved(self,uid):
        return any(p['action']=='acl' and p['after']['owner']==str(uid) and p['before']['owner']!=str(uid) for p in self.pending_list())
    def propose_access(self,key,target,access):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key):raise ValueError('Místnost není připravena ke změně přístupu.')
        target=str(target)
        if target==r['owner'] or access not in ('allow','deny',None):raise ValueError('Neplatná výjimka přístupu.')
        current=self.access_list(key)
        result={kind:[uid for uid in ids if uid!=target] for kind,ids in current.items()}
        if access:result[access].append(target)
        result={kind:sorted(ids) for kind,ids in result.items()}
        if sum(map(len,result.values()))>MAX_ACCESS:raise ValueError(f'Limit výjimek místnosti je {MAX_ACCESS}.')
        return result
    def set_access(self,key,target,access):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key):raise ValueError('Místnost není připravena ke změně přístupu.')
        target=str(target)
        if target==r['owner']:raise ValueError('Vlastník místnosti má přístup vždy.')
        if access not in ('allow','deny',None):raise ValueError('Neplatný typ přístupu.')
        with self.db:
            if access is None:
                self.db.execute('DELETE FROM voice_access WHERE key=? AND member=?',(key,target))
            else:
                exists=self.db.execute('SELECT 1 FROM voice_access WHERE key=? AND member=?',(key,target)).fetchone()
                count=self.db.execute('SELECT COUNT(*) FROM voice_access WHERE key=?',(key,)).fetchone()[0]
                if not exists and count>=MAX_ACCESS:raise ValueError(f'Limit výjimek místnosti je {MAX_ACCESS}.')
                self.db.execute('INSERT INTO voice_access(key,member,access) VALUES(?,?,?) ON CONFLICT(key,member) DO UPDATE SET access=excluded.access',(key,target,access))
        return self.access_list(key)
    def claim_abandoned(self,key,new_owner):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key) or r['owner']==str(new_owner):raise ValueError('Místnost nelze převzít.')
        if self.by_owner(new_owner) or self.owner_reserved(new_owner):raise ValueError('Už vlastníš jinou hlasovou místnost nebo rezervaci.')
        with self.db:
            self.db.execute('DELETE FROM voice_access WHERE key=? AND member=?',(key,str(new_owner)))
            self.db.execute('UPDATE voice_rooms SET owner=?,empty_since=NULL WHERE key=?',(str(new_owner),key))
        return self.get(key)
    def all(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM voice_rooms ORDER BY created')]
    def get(self,key):
        row=self.db.execute('SELECT * FROM voice_rooms WHERE key=?',(key,)).fetchone()
        return dict(row) if row else None
    def by_channel(self,cid):
        row=self.db.execute('SELECT * FROM voice_rooms WHERE channel=?',(str(cid),)).fetchone()
        return dict(row) if row else None
    def by_owner(self,uid):
        row=self.db.execute('SELECT * FROM voice_rooms WHERE owner=?',(str(uid),)).fetchone()
        return dict(row) if row else None
    def reserve(self,uid):
        uid=str(uid)
        with self.db:
            if self.by_owner(uid) or self.owner_reserved(uid):raise ValueError('Už máš místnost nebo neověřenou žádost.')
            if len(self.all())>=CAPACITY:raise ValueError('Kapacita dočasných místností je naplněna.')
            key=uuid.uuid4().hex[:12]
            name=room_name('Místnost '+key)
            self.db.execute('INSERT INTO voice_rooms(key,owner,name,created) VALUES(?,?,?,?)',(key,uid,name,int(time.time())))
        return self.get(key)
    def attach(self,key,cid):
        with self.db:
            cur=self.db.execute('UPDATE voice_rooms SET channel=? WHERE key=? AND channel IS NULL',(str(cid),key))
            if cur.rowcount!=1:raise ValueError('Rezervace není dostupná.')
        return self.get(key)
    def forget(self,key):
        with self.db:
            self.db.execute('DELETE FROM voice_pending WHERE key=?',(key,))
            self.db.execute('DELETE FROM voice_rooms WHERE key=?',(key,))
    def transfer(self,key,actor,new):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key) or r['owner']!=str(actor) or str(actor)==str(new):raise ValueError('Předání není dostupné.')
        if self.by_owner(new) or self.owner_reserved(new):raise ValueError('Člen už vlastní místnost nebo rezervaci.')
        with self.db:self.db.execute('UPDATE voice_rooms SET owner=? WHERE key=?',(str(new),key))
    def renamed(self,key,name):
        with self.db:self.db.execute('UPDATE voice_rooms SET name=? WHERE key=?',(name,key))
    def observe(self,key,occupied,now=None):
        now=int(time.time()) if now is None else now
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key):return False
        with self.db:
            if occupied:
                self.db.execute('UPDATE voice_rooms SET empty_since=NULL WHERE key=?',(key,))
                return False
            if r['empty_since'] is None:
                self.db.execute('UPDATE voice_rooms SET empty_since=? WHERE key=?',(now,key))
                return False
        return now-r['empty_since']>=GRACE
    def reset_observations(self):
        with self.db:self.db.execute('UPDATE voice_rooms SET empty_since=NULL')
