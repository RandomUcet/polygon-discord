"""Free community events: durable registration and FIFO waitlist."""
import sqlite3,time,unicodedata
from datetime import datetime,timezone
from pathlib import Path
from event_notifications import schema,enqueue

TYPES={'workshop':'Workshop','talk':'Přednáška','meetup':'Komunitní setkání','ctf':'CTF / soutěž','other':'Ostatní'}
STATES={'draft':'Koncept','open':'Registrace otevřena','cancelled':'Zrušeno','finished':'Ukončeno'}
def clean(s,limit):
    s=s.strip()
    if not s or len(s)>limit or any(unicodedata.category(c) in ('Cc','Cf') and c not in '\n\t' for c in s):
        raise ValueError(f'Vyplň text o 1–{limit} znacích bez citlivých údajů.')
    return s
def parse_time(value):
    try:
        dt=datetime.fromisoformat(value)
        if dt.tzinfo is None or dt.utcoffset() is None:raise ValueError()
        return int(dt.timestamp())
    except (ValueError,OverflowError,OSError):
        raise ValueError('Použij datum a čas s časovým posunem, např. 2027-01-15T17:00+01:00.') from None

class Events:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, kind TEXT NOT NULL,
          title TEXT NOT NULL, body TEXT NOT NULL, place TEXT NOT NULL,
          starts INTEGER NOT NULL, ends INTEGER NOT NULL, capacity INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'draft', reviewer TEXT, note TEXT,
          created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS event_regs(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, event INTEGER NOT NULL REFERENCES events(id),
          member TEXT NOT NULL, status TEXT NOT NULL, UNIQUE(event,member)
        );
        CREATE INDEX IF NOT EXISTS events_state ON events(status,starts);
        """)
        schema(self.db)
        self.db.commit()
    def get(self,eid):
        r=self.db.execute('SELECT * FROM events WHERE id=?',(eid,)).fetchone()
        if r is None:raise ValueError('Akce není dostupná.')
        return dict(r)
    def create(self,author,kind,title,body,place,starts,ends,capacity,now=None):
        now=int(time.time()) if now is None else now
        if kind not in TYPES or not 1<=capacity<=250 or not now<starts<ends or starts>now+366*86400 or ends-starts>7*86400:
            raise ValueError('Zkontroluj typ, termín do jednoho roku, trvání do sedmi dnů a kapacitu 1–250.')
        title,body,place=clean(title,100),clean(body,1200),clean(place,150)
        with self.db:
            c=self.db.execute('INSERT INTO events(author,kind,title,body,place,starts,ends,capacity,created) VALUES(?,?,?,?,?,?,?,?,?)',(str(author),kind,title,body,place,starts,ends,capacity,now))
        return self.get(c.lastrowid)
    def publish(self,eid,reviewer,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            r=self.get(eid)
            if r['author']==str(reviewer) or r['status']!='draft' or r['starts']<=now:
                raise ValueError('Zveřejnit lze pouze budoucí koncept jiného pořadatele.')
            c=self.db.execute("UPDATE events SET status='open',reviewer=? WHERE id=? AND status='draft'",(str(reviewer),eid))
            if c.rowcount!=1:raise ValueError('Stav akce se změnil.')
        return self.get(eid)
    def counts(self,eid):
        out={'confirmed':0,'waiting':0}
        for r in self.db.execute('SELECT status,COUNT(*) n FROM event_regs WHERE event=? GROUP BY status',(eid,)):out[r['status']]=r['n']
        return out
    def registration(self,eid,uid):
        r=self.db.execute('SELECT status FROM event_regs WHERE event=? AND member=?',(eid,str(uid))).fetchone()
        return r['status'] if r else None
    def join(self,eid,uid,now=None):
        now=int(time.time()) if now is None else now
        try:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.get(eid)
            if r['status']!='open' or r['starts']<=now:raise ValueError('Registrace už není otevřena.')
            old=self.registration(eid,uid)
            if old:self.db.commit();return old
            status='confirmed' if self.counts(eid)['confirmed']<r['capacity'] else 'waiting'
            self.db.execute('INSERT INTO event_regs(event,member,status) VALUES(?,?,?)',(eid,str(uid),status))
            self.db.commit();return status
        except Exception:self.db.rollback();raise
    def leave(self,eid,uid,now=None):
        now=int(time.time()) if now is None else now
        try:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.get(eid)
            if r['status']!='open' or r['starts']<=now:raise ValueError('Registraci už nelze změnit. Kontaktuj pořadatele.')
            old=self.registration(eid,uid)
            if not old:self.db.commit();return False
            self.db.execute('DELETE FROM event_regs WHERE event=? AND member=?',(eid,str(uid)))
            if old=='confirmed':
                next_member=self.db.execute("SELECT seq,member FROM event_regs WHERE event=? AND status='waiting' ORDER BY seq LIMIT 1",(eid,)).fetchone()
                if next_member:
                    self.db.execute("UPDATE event_regs SET status='confirmed' WHERE seq=?",(next_member['seq'],))
                    enqueue(self.db,eid,next_member['seq'],next_member['member'],'promotion',now,r['starts'])
            self.db.commit();return True
        except Exception:self.db.rollback();raise
    def close(self,eid,actor,action,note,override=False,now=None):
        now=int(time.time()) if now is None else now
        note=clean(note,500)
        with self.db:
            r=self.get(eid)
            if not override and r['author']!=str(actor):raise ValueError('Tuto akci spravuje pořadatel nebo správce.')
            if action=='cancelled':
                if r['status'] not in ('draft','open'):raise ValueError('Akci nelze zrušit.')
            elif action=='finished':
                if r['status']!='open' or now<r['ends']:raise ValueError('Akci lze ukončit až po jejím termínu.')
            else:raise ValueError('Neplatná změna.')
            self.db.execute('UPDATE events SET status=?,note=? WHERE id=?',(action,note,eid))
            if action=='cancelled' and r['status']=='open':
                for reg in self.db.execute('SELECT seq,member FROM event_regs WHERE event=?',(eid,)).fetchall():
                    enqueue(self.db,eid,reg['seq'],reg['member'],'cancelled',now,now+48*3600)
        return self.get(eid)
    def listing(self,mode,uid,page=1,now=None):
        now=int(time.time()) if now is None else now
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,params="status='open' AND ends>?",[now]
        elif mode=='mine':where,params="id IN (SELECT event FROM event_regs WHERE member=?)",[str(uid)]
        elif mode=='draft':where,params="status='draft'",[]
        elif mode=='organizer':where,params="author=?",[str(uid)]
        else:raise ValueError('Neplatný přehled.')
        return [dict(r) for r in self.db.execute('SELECT * FROM events WHERE '+where+' ORDER BY starts,id LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def roster(self,eid,page=1):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        return [dict(r) for r in self.db.execute('SELECT member,status FROM event_regs WHERE event=? ORDER BY seq LIMIT 20 OFFSET ?',(eid,(page-1)*20))]
