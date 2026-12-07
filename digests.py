"""Owner-approved periodic aggregate snapshots and at-most-one automatic send attempt."""
import json,time
from datetime import datetime,timezone,timedelta
from core import snowflake

KINDS=('weekly','monthly')
WINDOW=48*3600
def periods(now):
    d=datetime.fromtimestamp(now,timezone.utc)
    day=d.replace(hour=0,minute=0,second=0,microsecond=0)
    monday=day-timedelta(days=day.weekday())
    month=day.replace(day=1)
    previous_month=(month-timedelta(days=1)).replace(day=1)
    return {'weekly':(int((monday-timedelta(days=7)).timestamp()),int(monday.timestamp())),
            'monthly':(int(previous_month.timestamp()),int(month.timestamp()))}

class Digests:
    def __init__(self,culture,clock=time.time):
        self.db=culture.db;self.clock=clock
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS digest_policy(
          kind TEXT PRIMARY KEY, enabled INTEGER NOT NULL, owner TEXT, changed INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS digests(
          kind TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
          owner TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL,
          finished INTEGER, payload TEXT NOT NULL, PRIMARY KEY(kind,end)
        );
        """)
        with self.db:
            for k in KINDS:self.db.execute('INSERT OR IGNORE INTO digest_policy VALUES(?,0,NULL,0)',(k,))
    def now(self):return int(self.clock())
    def policies(self):
        return {r['kind']:dict(r) for r in self.db.execute('SELECT * FROM digest_policy')}
    def configure(self,kind,owner,enabled):
        if kind not in KINDS:raise ValueError('Neplatný typ souhrnu.')
        owner=str(snowflake(owner))
        with self.db:self.db.execute('UPDATE digest_policy SET enabled=?,owner=?,changed=? WHERE kind=?',(int(enabled),owner,self.now(),kind))
    def due(self,owner):
        uid=str(owner);now=self.now()
        for kind,(start,end) in periods(now).items():
            p=self.policies()[kind]
            if not p['enabled'] or p['owner']!=uid or p['changed']>end or not 0<=now-end<WINDOW:continue
            if not self.db.execute('SELECT 1 FROM digests WHERE kind=? AND end=?',(kind,end)).fetchone():
                yield kind,start,end
    def claim(self,kind,start,end,owner,payload):
        if (kind,start,end) not in list(self.due(owner)):return False
        # Snapshot consists of aggregate integers, known keys only (caller builds from Intelligence).
        raw=json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        if len(raw)>16000:raise ValueError('Souhrn je příliš velký.')
        with self.db:
            return self.db.execute("INSERT OR IGNORE INTO digests(kind,start,end,owner,state,created,payload) VALUES(?,?,?,?,'sending',?,?)",
                (kind,start,end,str(owner),self.now(),raw)).rowcount==1
    def finish(self,kind,end,state):
        if state not in ('sent','unavailable','uncertain'):raise ValueError('Neplatný výsledek doručení.')
        with self.db:self.db.execute("UPDATE digests SET state=?,finished=? WHERE kind=? AND end=? AND state='sending'",(state,self.now(),kind,end))
    def recover(self):
        with self.db:return self.db.execute("UPDATE digests SET state='uncertain',finished=? WHERE state='sending'",(self.now(),)).rowcount
    def history(self,owner,limit=8):
        return [dict(r) for r in self.db.execute('SELECT kind,start,end,state,created,finished FROM digests WHERE owner=? ORDER BY end DESC,kind LIMIT ?',(str(owner),limit))]
