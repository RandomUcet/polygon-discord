"""Durable opt-in event notifications, sharing the event transaction."""
import time

KINDS=('reminder','promotion','cancelled')
def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS event_notice_preferences(member TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS event_notices(
      id INTEGER PRIMARY KEY AUTOINCREMENT, event INTEGER NOT NULL REFERENCES events(id),
      registration INTEGER NOT NULL, member TEXT NOT NULL, kind TEXT NOT NULL,
      due INTEGER NOT NULL, expires INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
      attempted INTEGER, finished INTEGER, message_id TEXT,
      UNIQUE(event,registration,kind)
    );
    CREATE INDEX IF NOT EXISTS event_notice_due ON event_notices(state,due,id);
    CREATE INDEX IF NOT EXISTS event_notice_member ON event_notices(member,attempted);
    """)
    if 'retry_at' not in {r['name'] for r in db.execute('PRAGMA table_info(event_notices)')}:
        db.execute('ALTER TABLE event_notices ADD COLUMN retry_at INTEGER NOT NULL DEFAULT 0')
def enqueue(db,eid,seq,member,kind,due,expires):
    """Caller owns the transaction; no notification for a member without consent."""
    db.execute("""INSERT OR IGNORE INTO event_notices(event,registration,member,kind,due,expires)
      SELECT ?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM event_notice_preferences WHERE member=? AND enabled=1)""",
      (eid,seq,str(member),kind,due,expires,str(member)))

class Notices:
    def __init__(self,events):
        self.events=events;self.db=events.db
    def enabled(self,uid):
        r=self.db.execute('SELECT enabled FROM event_notice_preferences WHERE member=?',(str(uid),)).fetchone()
        return bool(r and r['enabled'])
    def preference(self,uid,enabled,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            self.db.execute('INSERT INTO event_notice_preferences VALUES(?,?) ON CONFLICT(member) DO UPDATE SET enabled=excluded.enabled',(str(uid),int(enabled)))
            if not enabled:self.db.execute("UPDATE event_notices SET state='skipped',finished=? WHERE member=? AND state='pending'",(now,str(uid)))
    def plan(self,now):
        with self.db:
            self.db.execute("""INSERT OR IGNORE INTO event_notices(event,registration,member,kind,due,expires)
              SELECT e.id,r.seq,r.member,'reminder',e.starts-3600,e.starts
              FROM events e JOIN event_regs r ON r.event=e.id JOIN event_notice_preferences p ON p.member=r.member
              WHERE e.status='open' AND r.status='confirmed' AND p.enabled=1 AND e.starts>? AND e.starts<=?""",(now,now+3600))
            self.db.execute("UPDATE event_notices SET state='skipped',finished=? WHERE state='pending' AND expires<=?",(now,now))
    def recover(self,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            return self.db.execute("UPDATE event_notices SET state='uncertain',finished=? WHERE state='sending'",(now,)).rowcount
    def due(self,now,limit=15):
        return [dict(r) for r in self.db.execute("""SELECT * FROM event_notices n
          WHERE state='pending' AND due<=? AND expires>? AND retry_at<=?
          AND (SELECT COUNT(*) FROM event_notices x WHERE x.member=n.member AND x.attempted>?)<5
          ORDER BY CASE kind WHEN 'cancelled' THEN 0 WHEN 'promotion' THEN 1 ELSE 2 END,due,id LIMIT ?""",(now,now,now,now-3600,limit))]
    def valid(self,r,now):
        if not self.enabled(r['member']) or not r['due']<=now<r['expires']:return False
        e=self.events.get(r['event'])
        reg=self.db.execute('SELECT status,member,event FROM event_regs WHERE seq=?',(r['registration'],)).fetchone()
        if not reg or reg['member']!=r['member'] or reg['event']!=r['event']:return False
        if r['kind']=='cancelled':return e['status']=='cancelled'
        return r['kind'] in ('reminder','promotion') and e['status']=='open' and e['starts']>now and reg['status']=='confirmed'
    def claim(self,r,now):
        with self.db:
            if not self.valid(r,now):
                self.db.execute("UPDATE event_notices SET state='skipped',finished=? WHERE id=? AND state='pending'",(now,r['id']))
                return False
            if self.db.execute('SELECT COUNT(*) FROM event_notices WHERE member=? AND attempted>?',(r['member'],now-3600)).fetchone()[0]>=5:return False
            return self.db.execute("UPDATE event_notices SET state='sending',attempted=? WHERE id=? AND state='pending'",(now,r['id'])).rowcount==1
    def defer(self,r,now):
        with self.db:self.db.execute("UPDATE event_notices SET retry_at=? WHERE id=? AND state='pending'",(now+300,r['id']))
    def skip(self,r,now):
        with self.db:self.db.execute("UPDATE event_notices SET state='skipped',finished=? WHERE id=? AND state='pending'",(now,r['id']))
    def finish(self,r,state,now,message_id=None):
        if state not in ('sent','unavailable','uncertain'):raise ValueError('Invalid notification outcome')
        with self.db:self.db.execute("UPDATE event_notices SET state=?,finished=?,message_id=? WHERE id=? AND state='sending'",(state,now,str(message_id) if message_id else None,r['id']))
    def counts(self):
        return {r['state']:r['n'] for r in self.db.execute('SELECT state,COUNT(*) n FROM event_notices GROUP BY state')}
