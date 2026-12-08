"""Opt-in community proposals and reversible votes, independent of Discord."""
import sqlite3,time,unicodedata
from pathlib import Path

TOPICS={'community':'Komunita','education':'Vzdělávání','lab':'Laboratoř','events':'Akce','technical':'Technické zlepšení','other':'Ostatní'}
STATES={'pending':'Čeká na zveřejnění','returned':'Vráceno k úpravě','open':'Otevřeno hlasování','review':'V posouzení','accepted':'Přijato','declined':'Nepřijato','implemented':'Realizováno','withdrawn':'Staženo','hidden':'Skryto moderací'}
TRANSITIONS={'open':{'review'},'review':{'accepted','declined','open'},'accepted':{'implemented','review'}}
VOTES={'yes':'Podporuji','no':'Nepodporuji','abstain':'Zdržuji se'}

def clean(value,limit,minimum=1):
    value=value.strip()
    if not minimum<=len(value)<=limit or any(unicodedata.category(c) in ('Cc','Cf') and c not in '\n\t' for c in value):
        raise ValueError(f'Vyplň text o {minimum}–{limit} znacích bez citlivých údajů.')
    return value

class Culture:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS proposals(
          id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, topic TEXT NOT NULL,
          title TEXT NOT NULL, body TEXT NOT NULL, credit INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', note TEXT, created INTEGER NOT NULL, updated INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS proposal_votes(
          proposal INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
          voter TEXT NOT NULL, choice TEXT NOT NULL, PRIMARY KEY(proposal,voter)
        );
        CREATE TABLE IF NOT EXISTS proposal_events(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, proposal INTEGER NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
          actor TEXT NOT NULL, action TEXT NOT NULL, note TEXT, created INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS proposal_status ON proposals(status,updated);
        """)
        self.db.commit()
    def event(self,pid,actor,action,note=None):
        self.db.execute('INSERT INTO proposal_events(proposal,actor,action,note,created) VALUES(?,?,?,?,?)',(pid,str(actor),action,note,int(time.time())))
    def get(self,pid):
        row=self.db.execute('SELECT * FROM proposals WHERE id=?',(pid,)).fetchone()
        if row is None:raise ValueError('Návrh není dostupný.')
        return dict(row)
    def submit(self,author,topic,title,body,credit,consent):
        if consent is not True:raise ValueError('Bez souhlasu návrh neuložíme.')
        if topic not in TOPICS or type(credit) is not bool:raise ValueError('Neplatná kategorie nebo volba autora.')
        title,body=clean(title,100,3),clean(body,1200,20)
        now=int(time.time())
        try:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute("SELECT COUNT(*) FROM proposals WHERE author=? AND status='pending'",(str(author),)).fetchone()[0]>=3:
                raise ValueError('Máš tři návrhy čekající na kontrolu.')
            if self.db.execute('SELECT COUNT(*) FROM proposals WHERE author=? AND created>?',(str(author),now-86400)).fetchone()[0]>=5:
                raise ValueError('Denní limit je pět návrhů.')
            cur=self.db.execute('INSERT INTO proposals(author,topic,title,body,credit,created,updated) VALUES(?,?,?,?,?,?,?)',(str(author),topic,title,body,int(credit),now,now))
            self.event(cur.lastrowid,author,'submitted');self.db.commit();return self.get(cur.lastrowid)
        except Exception:self.db.rollback();raise
    def revise(self,pid,author,title,body,credit,consent):
        """Allow original author to revise a returned proposal under the same ID for fresh independent review."""
        if consent is not True:raise ValueError('Bez souhlasu návrh neuložíme.')
        if type(credit) is not bool:raise ValueError('Neplatná volba autora.')
        title,body=clean(title,100,3),clean(body,1200,20)
        now=int(time.time())
        with self.db:
            r=self.get(pid)
            if r['author']!=str(author) or r['status']!='returned':
                raise ValueError('Upravit lze pouze vlastní vrácený návrh.')
            if self.db.execute("SELECT COUNT(*) FROM proposals WHERE author=? AND status='pending'",(str(author),)).fetchone()[0]>=3:
                raise ValueError('Máš tři návrhy čekající na kontrolu.')
            self.db.execute("UPDATE proposals SET title=?,body=?,credit=?,status='pending',note=NULL,updated=? WHERE id=? AND status='returned'",(title,body,int(credit),now,pid))
            self.event(pid,author,'revised')
        return self.get(pid)
    def review(self,pid,actor,approve,note):
        note=clean(note,500)
        with self.db:
            r=self.get(pid)
            if r['author']==str(actor) or r['status']!='pending':raise ValueError('Posoudit lze pouze cizí čekající návrh.')
            state='open' if approve else 'returned'
            cur=self.db.execute("UPDATE proposals SET status=?,note=?,updated=? WHERE id=? AND status='pending'",(state,note,int(time.time()),pid))
            if cur.rowcount!=1:raise ValueError('Stav návrhu se mezitím změnil.')
            self.event(pid,actor,state,note)
        return self.get(pid)
    def vote(self,pid,voter,choice):
        if choice not in VOTES and choice!='remove':raise ValueError('Neplatný hlas.')
        with self.db:
            r=self.get(pid)
            if r['status']!='open':raise ValueError('Hlasování není otevřené.')
            if choice=='remove':self.db.execute('DELETE FROM proposal_votes WHERE proposal=? AND voter=?',(pid,str(voter)))
            else:self.db.execute('INSERT INTO proposal_votes VALUES(?,?,?) ON CONFLICT(proposal,voter) DO UPDATE SET choice=excluded.choice',(pid,str(voter),choice))
        return self.counts(pid)
    def counts(self,pid):
        counts=dict.fromkeys(VOTES,0)
        for r in self.db.execute('SELECT choice,COUNT(*) n FROM proposal_votes WHERE proposal=? GROUP BY choice',(pid,)):
            counts[r['choice']]=r['n']
        return counts
    def decide(self,pid,actor,state,note):
        note=clean(note,500)
        with self.db:
            r=self.get(pid)
            if r['author']==str(actor) or state not in TRANSITIONS.get(r['status'],set()):
                raise ValueError('Toto rozhodnutí není dostupné; vlastní návrh musí posoudit jiný člen týmu.')
            cur=self.db.execute('UPDATE proposals SET status=?,note=?,updated=? WHERE id=? AND status=?',(state,note,int(time.time()),pid,r['status']))
            if cur.rowcount!=1:raise ValueError('Stav návrhu se mezitím změnil.')
            self.event(pid,actor,state,note)
        return self.get(pid)
    def withdraw(self,pid,author):
        with self.db:
            r=self.get(pid)
            if r['author']!=str(author) or r['status'] not in ('pending','returned','open','review'):
                raise ValueError('Tento návrh nelze stáhnout.')
            self.db.execute("UPDATE proposals SET status='withdrawn',title='',body='',credit=0,note=NULL,updated=? WHERE id=?",(int(time.time()),pid))
            self.db.execute('DELETE FROM proposal_votes WHERE proposal=?',(pid,))
            self.db.execute('DELETE FROM proposal_events WHERE proposal=?',(pid,))
            self.event(pid,author,'withdrawn')
    def hide(self,pid,actor,note):
        note=clean(note,500)
        with self.db:
            r=self.get(pid)
            if r['author']==str(actor) or r['status'] not in ('open','review','accepted','declined','implemented'):
                raise ValueError('Skrýt lze pouze zveřejněný cizí návrh.')
            self.db.execute("UPDATE proposals SET status='hidden',note=?,updated=? WHERE id=?",(note,int(time.time()),pid))
            self.event(pid,actor,'hidden',note)
        return self.get(pid)
    def listing(self,mode,page=1,author=None):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,params="status IN ('open','review','accepted','declined','implemented')",[]
        elif mode=='pending':where,params="status='pending'",[]
        elif mode=='mine' and author is not None:where,params='author=?',[str(author)]
        else:raise ValueError('Neplatný přehled.')
        return [dict(r) for r in self.db.execute('SELECT * FROM proposals WHERE '+where+' ORDER BY updated DESC,id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
