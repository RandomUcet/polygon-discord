"""Consent-based, link-only community recognition in the existing culture DB."""
import re,time
from core import snowflake
from audit_sources import emit

# Canonical public nomination sources in the physically consolidated topology.
# Legacy text channels (show, discussion, development) remain accepted only if still mapped pre-pruning.
SOURCE_KEYS=('general',)
FORUM_SOURCE_KEYS=('projects','help')
LEGACY_SOURCE_KEYS=('show','discussion','development')
THRESHOLD=3
def parse_link(value,guild):
    m=re.fullmatch(r'https://discord\.com/channels/([0-9]{17,22})/([0-9]{17,22})/([0-9]{17,22})',value.strip())
    if not m or int(m[1])!=guild:raise ValueError('Použij odkaz na zprávu z tohoto serveru.')
    return int(m[2]),int(m[3])

class Recognition:
    def __init__(self,culture):
        self.db=culture.db;self.audit=None
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS highlights(
          id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL, message TEXT NOT NULL UNIQUE,
          author TEXT NOT NULL, consent INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending',
          reviewer TEXT, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS highlight_votes(
          highlight INTEGER NOT NULL REFERENCES highlights(id), voter TEXT NOT NULL,
          active INTEGER NOT NULL DEFAULT 1, created INTEGER NOT NULL, PRIMARY KEY(highlight,voter)
        );
        """)
        if 'reviewed_revision' not in {r['name'] for r in self.db.execute('PRAGMA table_info(highlights)')}:
            self.db.execute('ALTER TABLE highlights ADD COLUMN reviewed_revision TEXT')
        self.db.commit()
    def get(self,cid):
        r=self.db.execute('SELECT * FROM highlights WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('Nominace není dostupná.')
        return dict(r)
    def count(self,cid):
        return self.db.execute('SELECT COUNT(*) FROM highlight_votes WHERE highlight=? AND active=1',(cid,)).fetchone()[0]
    def nominate(self,channel,message,author,voter,now=None):
        channel,message,author,voter=map(lambda x:str(snowflake(x)),(channel,message,author,voter))
        if author==voter:raise ValueError('Vlastní příspěvek nelze nominovat.')
        now=int(time.time()) if now is None else now
        try:
            self.db.execute('BEGIN IMMEDIATE')
            row=self.db.execute('SELECT * FROM highlights WHERE message=?',(message,)).fetchone()
            if row:
                cid=row['id']
                if row['channel']!=channel or row['author']!=author or row['status']=='hidden' or row['consent']==-1:
                    raise ValueError('Nominace není dostupná.')
            else:
                cid=self.db.execute('INSERT INTO highlights(channel,message,author,created) VALUES(?,?,?,?)',(channel,message,author,now)).lastrowid
            existing=self.db.execute('SELECT active FROM highlight_votes WHERE highlight=? AND voter=?',(cid,voter)).fetchone()
            if existing and existing['active']:
                self.db.commit();return cid
            if self.db.execute('SELECT COUNT(*) FROM highlight_votes WHERE voter=? AND created>?',(voter,now-86400)).fetchone()[0]>=5:
                raise ValueError('Denní limit je pět nominací.')
            self.db.execute('INSERT INTO highlight_votes VALUES(?,?,1,?) ON CONFLICT(highlight,voter) DO UPDATE SET active=1,created=excluded.created',(cid,voter,now))
            self.db.commit();return cid
        except Exception:self.db.rollback();raise
    def unvote(self,cid,voter):
        removed=False
        with self.db:
            self.db.execute('UPDATE highlight_votes SET active=0 WHERE highlight=? AND voter=?',(cid,str(voter)))
            if self.count(cid)<THRESHOLD:
                removed=bool(self.db.execute("UPDATE highlights SET status='pending',reviewer=NULL WHERE id=? AND status='published'",(cid,)).rowcount)
        if removed:emit(self.audit,'ranking','highlight_withdrawn',object_id=cid)
    def consent(self,cid,author,yes):
        with self.db:
            r=self.get(cid)
            if r['author']!=str(author) or r['status']=='hidden':raise ValueError('Tato volba není dostupná.')
            desired=1 if yes else -1
            if r['consent']==desired:return
            self.db.execute("UPDATE highlights SET consent=?,status='pending',reviewer=NULL WHERE id=?",(desired,cid))
        if r['status']=='published':emit(self.audit,'ranking','highlight_withdrawn',object_id=cid)
    def approve(self,cid,reviewer,revision='original'):
        with self.db:
            r=self.get(cid)
            if r['author']==str(reviewer) or r['status'] not in ('pending','published') or r['consent']!=1 or self.count(cid)<THRESHOLD:
                raise ValueError('Chybí souhlas, nezávislé posouzení nebo tři nominace.')
            if self.db.execute('SELECT 1 FROM highlight_votes WHERE highlight=? AND voter=? AND active=1',(cid,str(reviewer))).fetchone():
                raise ValueError('Vlastní nominaci musí posoudit jiný člen týmu.')
            self.db.execute("UPDATE highlights SET status='published',reviewer=?,reviewed_revision=? WHERE id=?",(str(reviewer),revision,cid))
        if r['status']!='published':emit(self.audit,'ranking','highlight_published',object_id=cid)
    def hide(self,cid):
        with self.db:
            r=self.get(cid)
            self.db.execute("UPDATE highlights SET status='hidden' WHERE id=?",(cid,))
        if r['status']=='published':emit(self.audit,'ranking','highlight_withdrawn',object_id=cid)
    def listing(self,mode,uid=None,page=1):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,params="h.status='published' AND h.consent=1",[]
        elif mode=='mine':where,params='h.author=?',[str(uid)]
        elif mode=='queue':where,params="h.status IN ('pending','published') AND h.consent=1",[]
        elif mode=='votes':where,params='EXISTS(SELECT 1 FROM highlight_votes v WHERE v.highlight=h.id AND v.voter=? AND v.active=1)',[str(uid)]
        else:raise ValueError('Neplatný přehled.')
        return [dict(r) for r in self.db.execute('SELECT h.*,(SELECT COUNT(*) FROM highlight_votes v WHERE v.highlight=h.id AND v.active=1) n FROM highlights h WHERE '+where+' ORDER BY h.id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
