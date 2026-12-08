"""Minimal metadata audit outbox; shared moderation DB, no content or webhook tokens."""
import time
from collections import OrderedDict,deque

STREAMS={
 'warnings':('「⚠️」warnings','Varování'),
 'reports':('「🛡️」reports','Bezpečnostní signály'),
 'messages':('「📝」messages','Úpravy a odstranění zpráv'),
 'voice':('「🔊」voice','Změny hlasových místností'),
 'entrance':('「🚪」entrance','Vstupy a odchody'),
 'modlogs':('「📋」modlogs','Moderátorská rozhodnutí'),
 'roles':('「🔴」roles','Změny rolí členů'),
 'tickets':('「🎫」tickets','Životní cyklus případů'),
 'incidents':('「🚨」incidents','Posouzení incidentů'),
 'updates':('「🔧」updates','Změny konfigurace'),
 'invites':('「🎟️」invites','Životní cyklus pozvánek'),
 'resources':('「💾」resources','Schválené znalostní zdroje'),
 'ranking':('「🏅」ranking','Komunitní ocenění'),
 'infrastructure':('「📡」infrastructure','Stav externích služeb'),
 'automation':('「⚙️」automation','Stav doručování'),
 'permissions':('「🔑」permissions','Změny oprávnění'),
 'health':('「🩺」health','Stav pracovních smyček'),
}
MAX_PENDING=3000
class AuditStream:
    def __init__(self,moderation,desk,clock=time.time):
        self.db=moderation.db;self.desk=desk.db;self.clock=clock
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS audit_outbox(
          id INTEGER PRIMARY KEY AUTOINCREMENT, stream TEXT NOT NULL, event TEXT NOT NULL,
          subject TEXT, object_id TEXT, actor TEXT, created INTEGER NOT NULL,
          state TEXT NOT NULL DEFAULT 'pending', finished INTEGER
        );
        CREATE TABLE IF NOT EXISTS audit_cursor(source TEXT PRIMARY KEY, seq INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS audit_metrics(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS audit_pending ON audit_outbox(state,id);
        """)
        existing={r['name'] for r in self.db.execute('PRAGMA table_info(audit_outbox)')}
        for name,definition in [('delivery_channel','TEXT'),('delivery_hook','TEXT'),('delivery_message','TEXT'),('retention_retry','INTEGER NOT NULL DEFAULT 0'),('retention_hold','INTEGER NOT NULL DEFAULT 0')]:
            if name not in existing:self.db.execute(f'ALTER TABLE audit_outbox ADD COLUMN {name} {definition}')
        self.db.execute('CREATE INDEX IF NOT EXISTS audit_retention ON audit_outbox(state,finished,retention_retry)')
        self.db.commit()
    def now(self):return int(self.clock())
    def start(self):
        # Only new source events after explicit enablement, never replay historical records.
        with self.db:
            for name,db,table,key in [('mod',self.db,'moderation_events','id'),('desk',self.desk,'desk_events','seq')]:
                n=db.execute(f'SELECT COALESCE(MAX({key}),0) FROM {table}').fetchone()[0]
                if self.paused():self.db.execute('INSERT INTO audit_cursor VALUES(?,?) ON CONFLICT(source) DO UPDATE SET seq=excluded.seq',(name,n))
                else:self.db.execute('INSERT OR IGNORE INTO audit_cursor VALUES(?,?)',(name,n))
            self.db.execute("INSERT INTO audit_metrics VALUES('paused',0) ON CONFLICT(key) DO UPDATE SET value=0")
    def ready(self):
        return self.db.execute('SELECT COUNT(*) FROM audit_cursor').fetchone()[0]==2 and not self.paused()
    def paused(self):
        r=self.db.execute("SELECT value FROM audit_metrics WHERE key='paused'").fetchone()
        return bool(r and r[0])
    def pause(self):
        with self.db:
            self.db.execute("INSERT INTO audit_metrics VALUES('paused',1) ON CONFLICT(key) DO UPDATE SET value=1")
            self.db.execute("UPDATE audit_outbox SET state='expired',finished=? WHERE state='pending'",(self.now(),))
    def _record(self,stream,event,subject=None,object_id=None,actor=None,created=None):
        if stream not in STREAMS:raise ValueError('Unknown audit stream')
        if self.db.execute("SELECT COUNT(*) FROM audit_outbox WHERE state='pending'").fetchone()[0]>=MAX_PENDING:
            self.db.execute("INSERT INTO audit_metrics VALUES('dropped',1) ON CONFLICT(key) DO UPDATE SET value=value+1")
            return False
        self.db.execute('INSERT INTO audit_outbox(stream,event,subject,object_id,actor,created) VALUES(?,?,?,?,?,?)',
            (stream,event,str(subject) if subject is not None else None,str(object_id) if object_id is not None else None,str(actor) if actor is not None else None,self.now() if created is None else created))
        return True
    def record(self,*args,**kwargs):
        if not self.ready():return False
        with self.db:return self._record(*args,**kwargs)
    def project(self):
        if not self.ready():return
        for source,db,sql in [
            ('mod',self.db,'SELECT e.id seq,e.case_id object_id,e.actor,e.event action,e.created,s.target subject FROM moderation_events e JOIN sanctions s ON s.id=e.case_id WHERE e.id>? ORDER BY e.id LIMIT 100'),
            ('desk',self.desk,'SELECT seq,id object_id,actor,action,created,NULL subject FROM desk_events WHERE seq>? ORDER BY seq LIMIT 100')]:
            cursor=self.db.execute('SELECT seq FROM audit_cursor WHERE source=?',(source,)).fetchone()[0]
            rows=db.execute(sql,(cursor,)).fetchall()
            with self.db:
                for r in rows:
                    stream='tickets' if source=='desk' else 'warnings' if r['action']=='warning_recorded' else 'modlogs'
                    self._record(stream,r['action'],r['subject'],r['object_id'],r['actor'],r['created'])
                    self.db.execute('UPDATE audit_cursor SET seq=? WHERE source=?',(r['seq'],source))
    def recover(self):
        with self.db:self.db.execute("UPDATE audit_outbox SET state='uncertain',finished=? WHERE state='sending'",(self.now(),))
    def due(self,limit=20):
        with self.db:self.db.execute("UPDATE audit_outbox SET state='expired',finished=? WHERE state='pending' AND created<?",(self.now(),self.now()-86400))
        return [dict(r) for r in self.db.execute("SELECT * FROM (SELECT *,ROW_NUMBER() OVER (PARTITION BY stream ORDER BY id) stream_rank FROM audit_outbox WHERE state='pending') ORDER BY stream_rank,id LIMIT ?",(limit,))]
    def claim(self,r):
        with self.db:return self.db.execute("UPDATE audit_outbox SET state='sending' WHERE id=? AND state='pending'",(r['id'],)).rowcount==1
    def finish(self,r,state,receipt=None):
        if state not in ('sent','uncertain'):raise ValueError('Unknown outcome')
        ids=(None,None,None)
        if receipt is not None:
            if state!='sent' or len(receipt)!=3 or any(type(v) is not int or v<=0 for v in receipt):raise ValueError('Invalid delivery receipt')
            ids=tuple(str(v) for v in receipt)
        with self.db:self.db.execute("UPDATE audit_outbox SET state=?,finished=?,delivery_channel=?,delivery_hook=?,delivery_message=? WHERE id=? AND state='sending'",(state,self.now(),*ids,r['id']))
    def counts(self):
        result={r['state']:r['n'] for r in self.db.execute('SELECT state,COUNT(*) n FROM audit_outbox GROUP BY state')}
        row=self.db.execute("SELECT value FROM audit_metrics WHERE key='dropped'").fetchone()
        result['dropped']=row[0] if row else 0
        return result
    def uncertain_rows(self,limit=20):
        return [dict(r) for r in self.db.execute("SELECT id,stream,event,object_id,created,finished FROM audit_outbox WHERE state='uncertain' ORDER BY id ASC LIMIT ?",(limit,))]
    def resolve_uncertain(self,row_id,actor,outcome):
        """Explicit owner reconciliation of an uncertain webhook delivery; never resends automatically."""
        if outcome not in ('sent','expired'):raise ValueError('Neplatný stav ověření.')
        with self.db:
            cur=self.db.execute("UPDATE audit_outbox SET state=?,finished=? WHERE id=? AND state='uncertain'",(outcome,self.now(),row_id))
            if cur.rowcount!=1:raise ValueError('Neověřený auditní záznam nebyl nalezen.')
            if self.ready():self._record('updates','audit_uncertain_resolved',object_id=row_id,actor=actor)
        return outcome

class FloodGuard:
    """Bounded in-memory rate signal, never a punishment; no message text."""
    def __init__(self,clock=time.monotonic,threshold=8,window=8,cooldown=60,capacity=5000):
        self.clock=clock;self.threshold=threshold;self.window=window;self.cooldown=cooldown;self.capacity=capacity;self.members=OrderedDict()
    def observe(self,uid):
        now=self.clock()
        q,last=self.members.pop(uid,(deque(maxlen=self.threshold),None))
        while q and now-q[0]>self.window:q.popleft()
        q.append(now)
        hit=len(q)>=self.threshold and (last is None or now-last>=self.cooldown)
        self.members[uid]=(q,now if hit else last)
        if len(self.members)>self.capacity:self.members.popitem(last=False)
        return hit
