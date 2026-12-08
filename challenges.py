"""Reviewed educational challenges, private submissions, and opt-in scoreboard."""
import sqlite3,time,unicodedata
from pathlib import Path
from core import snowflake

LEVELS={'beginner':'Začátečník','intermediate':'Pokročilý','advanced':'Expert'}
TOPICS={'net':'Sítě','systems':'Systémy','dev':'Vývoj','dfir':'Digitální forenzika','data':'Data','other':'Ostatní'}
POINTS={'beginner':100,'intermediate':200,'advanced':300}
def clean(s,limit,minimum=1):
    s=s.strip()
    if not minimum<=len(s)<=limit or any(unicodedata.category(c) in ('Cc','Cf') and c not in '\n\t' for c in s):
        raise ValueError(f'Vyplň text o {minimum}–{limit} znacích bez citlivých údajů.')
    return s

class Challenges:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS challenges(
          id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, reviewer TEXT,
          title TEXT NOT NULL, task TEXT NOT NULL, scope TEXT NOT NULL, rubric TEXT NOT NULL,
          topic TEXT NOT NULL, level TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
          note TEXT, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS attempts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, challenge INTEGER NOT NULL REFERENCES challenges(id),
          member TEXT NOT NULL, answer TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
          reviewer TEXT, feedback TEXT, created INTEGER NOT NULL, reviewed INTEGER
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON attempts(challenge,member) WHERE status='pending';
        CREATE UNIQUE INDEX IF NOT EXISTS one_solved ON attempts(challenge,member) WHERE status='accepted';
        CREATE TABLE IF NOT EXISTS leaderboard_members(member TEXT PRIMARY KEY);
        """)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS challenge_prerequisites(
          challenge INTEGER NOT NULL REFERENCES challenges(id),
          required INTEGER NOT NULL REFERENCES challenges(id),
          PRIMARY KEY(challenge,required), CHECK(challenge<>required)
        );
        CREATE INDEX IF NOT EXISTS challenge_required ON challenge_prerequisites(required);
        """)
        if 'revision' not in {r['name'] for r in self.db.execute('PRAGMA table_info(challenges)')}:
            self.db.execute('ALTER TABLE challenges ADD COLUMN revision INTEGER NOT NULL DEFAULT 1')
        self.db.commit()
    def prerequisites(self,cid,member=None):
        return [dict(r) for r in self.db.execute("""SELECT c.id,c.title,c.status,
          EXISTS(SELECT 1 FROM attempts a WHERE a.challenge=c.id AND a.member=? AND a.status='accepted') solved
          FROM challenge_prerequisites p JOIN challenges c ON c.id=p.required
          WHERE p.challenge=? ORDER BY c.id""",(str(member),cid))]
    def set_prerequisites(self,cid,actor,required,expected):
        actor=str(snowflake(actor))
        if len(required)>3 or len(set(required))!=len(required) or any(type(x) is not int or x<=0 or x==cid for x in required):
            raise ValueError('Vyber nejvýše tři různé zveřejněné výzvy.')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.get(cid)
            if r['author']!=actor or r['status']!='draft' or r['revision']!=expected:
                raise ValueError('Upravit lze pouze vlastní aktuální koncept.')
            # Prerequisites must already be published. Published edges are
            # immutable, so the resulting graph cannot contain a cycle.
            for other in required:
                if self.get(other)['status']!='open':raise ValueError('Předchozí výzva musí být otevřená.')
            self.db.execute('DELETE FROM challenge_prerequisites WHERE challenge=?',(cid,))
            self.db.executemany('INSERT INTO challenge_prerequisites VALUES(?,?)',[(cid,x) for x in required])
            self.db.execute('UPDATE challenges SET revision=revision+1 WHERE id=?',(cid,))
    def revise(self,cid,actor,expected,title,task,scope,rubric):
        actor=str(snowflake(actor))
        fields=[clean(title,100,3),clean(task,1800,20),clean(scope,500,10),clean(rubric,1000,10)]
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.get(cid)
            if r['author']!=actor or r['status'] not in ('draft','returned') or r['revision']!=expected:
                raise ValueError('Koncept byl mezitím změněn nebo není tvůj.')
            self.db.execute("""UPDATE challenges SET title=?,task=?,scope=?,rubric=?,status='draft',
              note=NULL,reviewer=NULL,revision=revision+1 WHERE id=?""",(*fields,cid))
        return self.get(cid)
    def learning_state(self,cid,member):
        r=self.get(cid)
        status=self.db.execute("""SELECT status FROM attempts WHERE challenge=? AND member=?
          AND status IN ('accepted','pending') ORDER BY id DESC LIMIT 1""",(cid,str(member))).fetchone()
        if status:return 'solved' if status[0]=='accepted' else 'pending'
        if r['status']!='open':return 'closed'
        if str(member) in (r['author'],r['reviewer']):return 'staff'
        return 'locked' if any(not p['solved'] for p in self.prerequisites(cid,member)) else 'ready'
    def learning(self,member,page=1,topic=None,level=None,ready_only=False):
        if type(page) is not int or not 1<=page<=100:raise ValueError('Neplatná strana.')
        where=["c.status='open'"];params=[]
        if topic is not None:
            if topic not in TOPICS:raise ValueError('Neplatná oblast.')
            where.append('c.topic=?');params.append(topic)
        if level is not None:
            if level not in LEVELS:raise ValueError('Neplatná obtížnost.')
            where.append('c.level=?');params.append(level)
        if ready_only:
            where.append("c.author<>? AND c.reviewer<>?");params.extend([str(member),str(member)])
            where.append("NOT EXISTS(SELECT 1 FROM attempts a WHERE a.challenge=c.id AND a.member=? AND a.status IN ('accepted','pending'))");params.append(str(member))
            where.append("""NOT EXISTS(SELECT 1 FROM challenge_prerequisites p WHERE p.challenge=c.id AND NOT EXISTS(
              SELECT 1 FROM attempts a WHERE a.challenge=p.required AND a.member=? AND a.status='accepted'))""");params.append(str(member))
        rows=self.db.execute("SELECT c.id,c.title,c.topic,c.level FROM challenges c WHERE "+' AND '.join(where)+
          " ORDER BY CASE c.level WHEN 'beginner' THEN 0 WHEN 'intermediate' THEN 1 ELSE 2 END,c.id LIMIT 10 OFFSET ?",params+[(page-1)*10])
        return [dict(r,learning_state=self.learning_state(r['id'],member)) for r in rows]
    def get(self,cid):
        r=self.db.execute('SELECT * FROM challenges WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('Výzva není dostupná.')
        return dict(r)
    def create(self,author,title,task,scope,rubric,topic,level):
        if topic not in TOPICS or level not in LEVELS:raise ValueError('Neplatná oblast nebo obtížnost.')
        author=str(snowflake(author))
        fields=[clean(title,100,3),clean(task,1800,20),clean(scope,500,10),clean(rubric,1000,10)]
        with self.db:
            c=self.db.execute('INSERT INTO challenges(author,title,task,scope,rubric,topic,level,created) VALUES(?,?,?,?,?,?,?,?)',(author,*fields,topic,level,int(time.time())))
        return self.get(c.lastrowid)
    def publish(self,cid,actor,approve,note,expected=None):
        actor=str(snowflake(actor));note=clean(note,500)
        with self.db:
            r=self.get(cid)
            if r['author']==actor or r['status']!='draft' or (expected is not None and r['revision']!=expected):raise ValueError('Posoudit lze pouze cizí aktuální koncept.')
            if approve and any(p['status']!='open' for p in self.prerequisites(cid)):raise ValueError('Předchozí výzva již není otevřená.')
            self.db.execute('UPDATE challenges SET status=?,reviewer=?,note=? WHERE id=?',('open' if approve else 'returned',actor,note,cid))
    def retire(self,cid,actor,note,override=False):
        note=clean(note,500);actor=str(snowflake(actor))
        with self.db:
            r=self.get(cid)
            if r['status']!='open' or (r['author']!=actor and not override):raise ValueError('Výzvu může uzavřít autor nebo správce.')
            if self.db.execute("SELECT 1 FROM challenge_prerequisites p JOIN challenges c ON c.id=p.challenge WHERE p.required=? AND c.status='open' LIMIT 1",(cid,)).fetchone():
                raise ValueError('Nejprve uzavři zveřejněné navazující výzvy.')
            self.db.execute("UPDATE challenges SET status='retired',note=? WHERE id=?",(note,cid))
    def listing(self,mode,page=1,author=None,topic=None,level=None):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,params="status='open'",[]
        elif mode=='draft':where,params="status='draft'",[]
        elif mode=='mine':where,params='author=?',[str(author)]
        else:raise ValueError('Neplatný přehled.')
        if topic is not None:
            if topic not in TOPICS:raise ValueError('Neplatná oblast.')
            where+=' AND topic=?';params.append(topic)
        if level is not None:
            if level not in LEVELS:raise ValueError('Neplatná obtížnost.')
            where+=' AND level=?';params.append(level)
        return [dict(r) for r in self.db.execute('SELECT * FROM challenges WHERE '+where+' ORDER BY id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def attempt(self,aid):
        r=self.db.execute('SELECT * FROM attempts WHERE id=?',(aid,)).fetchone()
        if not r:raise ValueError('Řešení není dostupné.')
        return dict(r)
    def submit(self,cid,member,answer,now=None):
        member=str(snowflake(member));answer=clean(answer,1800,10)
        now=int(time.time()) if now is None else now
        try:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.get(cid)
            if r['status']!='open' or member in (r['author'],r['reviewer']):raise ValueError('Řešení této výzvy není dostupné.')
            if any(not p['solved'] for p in self.prerequisites(cid,member)):raise ValueError('Nejprve dokonči předchozí výzvy.')
            if self.db.execute("SELECT 1 FROM attempts WHERE challenge=? AND member=? AND status IN ('pending','accepted')",(cid,member)).fetchone():
                raise ValueError('Řešení již čeká na posouzení nebo bylo uznáno.')
            if self.db.execute('SELECT COUNT(*) FROM attempts WHERE member=? AND created>?',(member,now-86400)).fetchone()[0]>=5:
                raise ValueError('Denní limit je pět odevzdání napříč výzvami.')
            cur=self.db.execute('INSERT INTO attempts(challenge,member,answer,created) VALUES(?,?,?,?)',(cid,member,answer,now))
            self.db.commit();return cur.lastrowid
        except Exception:self.db.rollback();raise
    def grade(self,aid,reviewer,accepted,feedback):
        reviewer=str(snowflake(reviewer));feedback=clean(feedback,1000)
        with self.db:
            a=self.attempt(aid)
            if a['member']==reviewer or a['status']!='pending':raise ValueError('Vlastní nebo již hodnocené řešení nelze posoudit.')
            self.db.execute('UPDATE attempts SET status=?,reviewer=?,feedback=?,reviewed=? WHERE id=?',('accepted' if accepted else 'returned',reviewer,feedback,int(time.time()),aid))
    def attempts(self,member=None,pending=False,page=1):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if pending:where,params="a.status='pending'",[]
        elif member is not None:where,params='a.member=?',[str(member)]
        else:raise ValueError('Neplatný přehled.')
        return [dict(r) for r in self.db.execute('SELECT a.*,c.title,c.level FROM attempts a JOIN challenges c ON c.id=a.challenge WHERE '+where+' ORDER BY a.id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def withdraw(self,aid,member):
        with self.db:
            a=self.attempt(aid)
            if a['member']!=str(member) or a['status']!='pending':raise ValueError('Stáhnout lze vlastní čekající řešení.')
            self.db.execute("UPDATE attempts SET status='withdrawn',answer='' WHERE id=?",(aid,))
    def visibility(self,member,enabled):
        member=str(snowflake(member))
        with self.db:
            if enabled:self.db.execute('INSERT OR IGNORE INTO leaderboard_members VALUES(?)',(member,))
            else:self.db.execute('DELETE FROM leaderboard_members WHERE member=?',(member,))
    def progress(self,member):
        rows=self.db.execute("SELECT c.level,COUNT(*) n FROM attempts a JOIN challenges c ON c.id=a.challenge WHERE a.member=? AND a.status='accepted' GROUP BY c.level",(str(member),)).fetchall()
        counts={k:0 for k in LEVELS}
        counts.update({r['level']:r['n'] for r in rows})
        return counts,sum(POINTS[k]*v for k,v in counts.items()),bool(self.db.execute('SELECT 1 FROM leaderboard_members WHERE member=?',(str(member),)).fetchone())
    def scoreboard(self):
        # Only explicit opt-in; awards are once per challenge, not per attempt.
        return [dict(r) for r in self.db.execute("""SELECT a.member,COUNT(*) solved,
          SUM(CASE c.level WHEN 'beginner' THEN 100 WHEN 'intermediate' THEN 200 ELSE 300 END) points
          FROM attempts a JOIN challenges c ON c.id=a.challenge JOIN leaderboard_members l ON l.member=a.member
          WHERE a.status='accepted' GROUP BY a.member ORDER BY points DESC,solved DESC,a.member LIMIT 20""")]
