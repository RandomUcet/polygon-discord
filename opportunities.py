"""Reviewed free external opportunities; no fetch, registration or external data collection."""
import time,ipaddress,re
from urllib.parse import urlsplit,urlunsplit
from events import clean,TYPES
from core import snowflake

def public_link(value):
    value=value.strip()
    if not 1<=len(value)<=500 or any(c.isspace() or c in '<>\\' or ord(c)<32 for c in value):raise ValueError('Použij veřejný HTTPS odkaz pořadatele bez tajných parametrů.')
    u=urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443) or u.query or u.fragment:
        raise ValueError('Odkaz musí být HTTPS bez přihlašovacích údajů, parametrů a fragmentu.')
    host=u.hostname.lower()
    try:ipaddress.ip_address(host)
    except ValueError:pass
    else:raise ValueError('Použij veřejnou doménu pořadatele, ne IP adresu.')
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host) or host.endswith(('.local','.internal','.localhost','.test','.invalid','.example','.onion')):
        raise ValueError('Použij veřejnou doménu pořadatele.')
    return urlunsplit(('https',host,u.path or '/','',''))

class Opportunities:
    def __init__(self,events):
        self.db=events.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS opportunities(
          id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, kind TEXT NOT NULL,
          title TEXT NOT NULL, body TEXT NOT NULL, organizer TEXT NOT NULL, url TEXT NOT NULL,
          starts INTEGER NOT NULL, deadline INTEGER NOT NULL, created INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', reviewer TEXT, reviewed INTEGER, note TEXT,
          UNIQUE(url,starts)
        );
        CREATE INDEX IF NOT EXISTS opportunities_state ON opportunities(status,deadline);
        """)
        self.db.commit()
    def get(self,oid):
        r=self.db.execute('SELECT * FROM opportunities WHERE id=?',(oid,)).fetchone()
        if not r:raise ValueError('Příležitost není dostupná.')
        return dict(r)
    def create(self,author,kind,title,body,organizer,url,starts,deadline,free,now=None):
        now=int(time.time()) if now is None else now
        if free is not True:raise ValueError('Katalog je určen pouze pro bezplatné příležitosti.')
        if kind not in TYPES or not now<deadline<=starts<=now+366*86400:raise ValueError('Ověř budoucí termín a uzávěrku registrace do jednoho roku.')
        author=str(snowflake(author));title=clean(title,100);body=clean(body,1200);organizer=clean(organizer,120);url=public_link(url)
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM opportunities WHERE author=? AND status='pending' AND deadline>?",(author,now)).fetchone()[0]>=5:raise ValueError('Nejprve vyřeš rozpracované návrhy (max. 5).')
            c=self.db.execute('INSERT OR IGNORE INTO opportunities(author,kind,title,body,organizer,url,starts,deadline,created) VALUES(?,?,?,?,?,?,?,?,?)',(author,kind,title,body,organizer,url,starts,deadline,now))
            if c.rowcount!=1:raise ValueError('Tento odkaz a termín už jsou evidované.')
        return self.get(c.lastrowid)
    def review(self,oid,reviewer,approve,note='',now=None):
        now=int(time.time()) if now is None else now;reviewer=str(snowflake(reviewer))
        note=note.strip()
        if len(note)>500 or (not approve and len(note)<3):raise ValueError('U zamítnutí uveď důvod (3–500 znaků).')
        r=self.get(oid)
        if r['author']==reviewer or r['status']!='pending' or r['deadline']<=now:raise ValueError('Posoudit lze pouze aktuální návrh jiného redaktora.')
        with self.db:
            c=self.db.execute("UPDATE opportunities SET status=?,reviewer=?,reviewed=?,note=? WHERE id=? AND status='pending' AND deadline>?",('published' if approve else 'rejected',reviewer,now,note,oid,now))
            if c.rowcount!=1:raise ValueError('Návrh již není dostupný.')
        return self.get(oid)
    def withdraw(self,oid,actor,note,override=False):
        note=clean(note,500);actor=str(snowflake(actor));r=self.get(oid)
        if r['author']!=actor and not override:raise ValueError('Příležitost není dostupná.')
        with self.db:
            if self.db.execute("UPDATE opportunities SET status='withdrawn',note=? WHERE id=? AND status IN ('pending','published')",(note,oid)).rowcount!=1:raise ValueError('Příležitost již není aktivní.')
    def list(self,mode,uid,page=1,now=None):
        now=int(time.time()) if now is None else now
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,args="status='published' AND deadline>?",[now]
        elif mode=='pending':where,args="status='pending' AND deadline>?",[now]
        elif mode=='mine':where,args='author=?',[str(uid)]
        else:raise ValueError('Neplatný přehled.')
        return [dict(r) for r in self.db.execute('SELECT * FROM opportunities WHERE '+where+' ORDER BY deadline,id LIMIT 10 OFFSET ?',args+[(page-1)*10])]
