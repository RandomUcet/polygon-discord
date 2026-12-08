"""Durable identity and empty-room lifecycle. No voice recordings or attendance history."""
import json,sqlite3,time,uuid,unicodedata
from pathlib import Path

CAPACITY=12
GRACE=120
def room_name(value):
    value=value.strip()
    if not 3<=len(value)<=65 or any(unicodedata.category(c).startswith('C') for c in value) or any(c in value for c in '<>@'):
        raise ValueError('Název musí mít 3–65 znaků, bez zmínek a řídicích znaků.')
    return '「🎙」 '+value

class VoiceRooms:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS voice_rooms(
          key TEXT PRIMARY KEY, owner TEXT NOT NULL UNIQUE, channel TEXT UNIQUE,
          name TEXT NOT NULL, created INTEGER NOT NULL, empty_since INTEGER
        );
        """)
        self.db.execute('''CREATE TABLE IF NOT EXISTS voice_pending(
          key TEXT PRIMARY KEY, action TEXT NOT NULL, before_value TEXT NOT NULL,
          after_value TEXT NOT NULL, created INTEGER NOT NULL
        )''')
        self.db.commit()
    def pending(self,key):
        row=self.db.execute('SELECT * FROM voice_pending WHERE key=?',(key,)).fetchone()
        if not row:return None
        return {'action':row['action'],'before':json.loads(row['before_value']),'after':json.loads(row['after_value']),'created':row['created']}
    def begin_change(self,key,action,before,after):
        r=self.get(key)
        if not r or not r['channel'] or self.pending(key) or before==after:raise ValueError('Místnost čeká na ověření nebo se hodnota nemění.')
        if action=='name':
            if before!=r['name'] or not isinstance(after,str) or not after.startswith('「🎙」 ') or room_name(after[len('「🎙」 '):])!=after:raise ValueError('Neplatná změna názvu.')
        elif action=='limit':
            if any(type(v) is not int or not 0<=v<=25 for v in (before,after)):raise ValueError('Neplatný limit.')
        elif action=='lock':
            if any(type(v) is not bool for v in (before,after)):raise ValueError('Neplatný zámek.')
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
            self.db.execute('DELETE FROM voice_pending WHERE key=?',(key,))
            self.db.execute('UPDATE voice_rooms SET empty_since=NULL WHERE key=?',(key,))
        return observed==p['after']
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
            if self.by_owner(uid):raise ValueError('Už máš místnost nebo neověřenou žádost.')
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
        if self.by_owner(new):raise ValueError('Člen už vlastní místnost nebo rezervaci.')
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
