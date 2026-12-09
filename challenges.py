"""Reviewed educational challenges, learning paths, private submissions, Open Lab requests and opt-in scoreboard."""
import re,sqlite3,time,unicodedata
from pathlib import Path
from urllib.parse import urlsplit
from core import snowflake

LEVELS={'beginner':'Začátečník','intermediate':'Pokročilý','advanced':'Expert'}
TOPICS={
    'net':'Sítě',
    'systems':'Systémy',
    'dev':'Vývoj',
    'dfir':'Digitální forenzika',
    'data':'Data',
    'web':'Webová bezpečnost',
    'crypto':'Kryptografie',
    'reverse':'Reverzní inženýrství',
    'other':'Ostatní',
}
POINTS={'beginner':100,'intermediate':200,'advanced':300}
PATHS={
    'cyber_basics':('Základy kyberbezpečnosti','Bezpečné návyky, síťová hygiena a základy analýzy v izolovaném prostředí.'),
    'net_ops':('Síťová a systémová infrastruktura','Linux, DNS, směrování, kontejnery a provozní diagnostika.'),
    'dfir_lab':('Forenzní analýza a DFIR','Analýza logů, síťového provozu a bezpečnostních incidentů.'),
    'dev_sec':('Bezpečný vývoj a automatizace','Bezpečný kód, webové zranitelnosti a automatizace testování.'),
}
LAB_ENVS={
    'sandbox':'Izolovaný Linux sandbox',
    'network':'Síťová topologie',
    'ad_lab':'Active Directory cvičné prostředí',
    'ctf_target':'CTF cvičný cíl',
}
LAB_STATES={'pending':'Čeká na schválení','approved':'Schváleno pro operátora','rejected':'Zamítnuto','withdrawn':'Staženo','completed':'Dokončeno'}
EXTERNAL_PLATFORMS={'local_lab':'Vlastní lokální prostředí','cylab_ctf':'CYLAB Intranet CTF','self_hosted':'Veřejná cvičná platforma'}
SLUG_RE=re.compile(r'^[a-z0-9][a-z0-9:_-]{1,80}$')

def clean(s,limit,minimum=1):
    s=s.strip()
    if not minimum<=len(s)<=limit or any(unicodedata.category(c) in ('Cc','Cf') and c not in '\n\t' for c in s):
        raise ValueError(f'Vyplň text o {minimum}–{limit} znacích bez citlivých údajů.')
    return s

def external_ref_value(value):
    if value is None:return None
    s=value.strip()
    if not s:return None
    if len(s)>200:raise ValueError('Odkaz nebo identifikátor je příliš dlouhý (max 200 znaků).')
    if SLUG_RE.fullmatch(s):return s
    u=urlsplit(s)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or any(c.isspace() or c in '<>\\' for c in s):
        raise ValueError('Externí odkaz musí být veřejné HTTPS URL bez přihlašovacích údajů nebo bezpečný slug (např. cylab:web-01).')
    return s

class CylabCtfBoundary:
    """Explicitly disabled integration boundary for RandomUcet/intranet.cylab.local CTF module.

    Verified against intranet.cylab.local main (src/modules/ctf/api/handler.ts):
    all /api/modules/ctf/* routes require browser session RBAC (STUDENT/INSTRUCTOR/ADMIN)
    and return user-specific solve state. Polygon never uses student sessions or scrapes HTML.
    """
    ENABLED=False
    STATE='disabled_missing_contract'
    REQUIRED_CONTRACT=(
        'Read-only service endpoint GET /api/integrations/polygon/ctf/catalog '
        'authenticated with a dedicated scoped service bearer token (non-student), '
        'returning only active public challenge metadata (id, slug, title, category, difficulty, points) '
        'without flags, hints, or student PII.'
    )
    @classmethod
    def status(cls):
        return {
            'enabled':cls.ENABLED,
            'state':cls.STATE,
            'source_repo':'RandomUcet/intranet.cylab.local',
            'verified_blocker':'CYLAB CTF API vyžaduje přihlášenou relaci (RBAC STUDENT/INSTRUCTOR/ADMIN) bez servisního read-only kontraktu.',
            'required_contract':cls.REQUIRED_CONTRACT,
        }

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
        CREATE TABLE IF NOT EXISTS lab_requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT, requester TEXT NOT NULL, env_type TEXT NOT NULL,
          purpose TEXT NOT NULL, duration_hours INTEGER NOT NULL, challenge_id INTEGER REFERENCES challenges(id),
          status TEXT NOT NULL DEFAULT 'pending', reviewer TEXT, note TEXT,
          created INTEGER NOT NULL, reviewed INTEGER
        );
        CREATE INDEX IF NOT EXISTS lab_requests_status ON lab_requests(status,id);
        CREATE TABLE IF NOT EXISTS lab_service_policy(
          id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
          actor TEXT NOT NULL, changed INTEGER NOT NULL
        );
        """)
        cols={r['name'] for r in self.db.execute('PRAGMA table_info(challenges)')}
        for name,defn in (
            ('prerequisite','INTEGER REFERENCES challenges(id)'),
            ('path','TEXT'),
            ('external_platform','TEXT'),
            ('external_ref','TEXT'),
            ('revision','INTEGER NOT NULL DEFAULT 1'),
        ):
            if name not in cols:self.db.execute(f'ALTER TABLE challenges ADD COLUMN {name} {defn}')
        self.db.commit()
        from learning_practice import initialize
        initialize(self.db)
        from learning_drills import initialize as initialize_drills
        initialize_drills(self.db)
        from challenge_catalog import initialize as initialize_catalog
        initialize_catalog(self.db)
        from learning_journey import initialize as initialize_journey
        initialize_journey(self.db)
        from challenge_forum import initialize as initialize_forum
        initialize_forum(self.db)
        from learning_review import initialize as initialize_review
        initialize_review(self.db)
    def get(self,cid):
        r=self.db.execute('SELECT * FROM challenges WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('Výzva není dostupná.')
        return dict(r)
    def _validate_meta(self,prerequisite,path,external_platform,external_ref,self_id=None):
        if path is not None and path not in PATHS:raise ValueError('Neplatná studijní trasa.')
        if external_platform is not None and external_platform not in EXTERNAL_PLATFORMS:
            raise ValueError('Neplatná externí platforma.')
        ref=external_ref_value(external_ref)
        if prerequisite is not None:
            if type(prerequisite) is not int or prerequisite<=0:raise ValueError('Neplatná prerekvizita.')
            if self_id is not None and prerequisite==self_id:raise ValueError('Výzva nemůže být prerekvizitou sama sobě.')
            target=self.get(prerequisite)
            # Prevent prerequisite cycles.
            seen={self_id} if self_id is not None else set()
            cur=target
            while cur is not None:
                if cur['id'] in seen:raise ValueError('Prerekvizity nesmí tvořit cyklus.')
                seen.add(cur['id'])
                pid=cur.get('prerequisite')
                cur=self.get(pid) if pid is not None else None
        return prerequisite,path,external_platform,ref
    def create(self,author,title,task,scope,rubric,topic,level,*,prerequisite=None,path=None,external_platform=None,external_ref=None):
        if topic not in TOPICS or level not in LEVELS:raise ValueError('Neplatná oblast nebo obtížnost.')
        author=str(snowflake(author))
        fields=[clean(title,100,3),clean(task,1800,20),clean(scope,500,10),clean(rubric,1000,10)]
        pre,path,plat,ref=self._validate_meta(prerequisite,path,external_platform,external_ref)
        with self.db:
            c=self.db.execute('INSERT INTO challenges(author,title,task,scope,rubric,topic,level,created,prerequisite,path,external_platform,external_ref,revision) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1)',(author,*fields,topic,level,int(time.time()),pre,path,plat,ref))
        return self.get(c.lastrowid)
    def revise(self,cid,author,title,task,scope,rubric,topic=None,level=None,*,prerequisite=None,path=None,external_platform=None,external_ref=None):
        """Allow original author to revise a returned draft under the same ID for fresh independent review."""
        author=str(snowflake(author))
        with self.db:
            r=self.get(cid)
            if r['author']!=author or r['status']!='returned':
                raise ValueError('Upravit lze pouze vlastní vrácený koncept.')
            new_topic=r['topic'] if topic is None else topic
            new_level=r['level'] if level is None else level
            if new_topic not in TOPICS or new_level not in LEVELS:raise ValueError('Neplatná oblast nebo obtížnost.')
            fields=[clean(title,100,3),clean(task,1800,20),clean(scope,500,10),clean(rubric,1000,10)]
            pre,path_v,plat,ref=self._validate_meta(
                r.get('prerequisite') if prerequisite is None else prerequisite,
                r.get('path') if path is None else path,
                r.get('external_platform') if external_platform is None else external_platform,
                r.get('external_ref') if external_ref is None else external_ref,
                self_id=cid,
            )
            self.db.execute(
                "UPDATE challenges SET title=?,task=?,scope=?,rubric=?,topic=?,level=?,prerequisite=?,path=?,external_platform=?,external_ref=?,status='draft',reviewer=NULL,note=NULL,revision=revision+1 WHERE id=? AND status='returned'",
                (*fields,new_topic,new_level,pre,path_v,plat,ref,cid),
            )
        return self.get(cid)
    def publish(self,cid,actor,approve,note,expected=None):
        actor=str(snowflake(actor));note=clean(note,500)
        with self.db:
            r=self.get(cid)
            if r['author']==actor or r['status']!='draft' or (expected is not None and r['revision']!=expected):raise ValueError('Posoudit lze pouze cizí aktuální koncept.')
            if approve and r['prerequisite'] is not None and self.get(r['prerequisite'])['status']!='open':raise ValueError('Nejprve zveřejni předchozí výzvu.')
            self.db.execute('UPDATE challenges SET status=?,reviewer=?,note=? WHERE id=?',('open' if approve else 'returned',actor,note,cid))
    def retire(self,cid,actor,note,override=False):
        note=clean(note,500);actor=str(snowflake(actor))
        with self.db:
            r=self.get(cid)
            if r['status']!='open' or (r['author']!=actor and not override):raise ValueError('Výzvu může uzavřít autor nebo správce.')
            if self.db.execute("SELECT 1 FROM challenges WHERE prerequisite=? AND status='open' LIMIT 1",(cid,)).fetchone():
                raise ValueError('Nejprve uzavři zveřejněné navazující výzvy.')
            self.db.execute("UPDATE challenges SET status='retired',note=? WHERE id=?",(note,cid))
    def listing(self,mode,page=1,author=None,topic=None,level=None,path=None):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if mode=='public':where,params="status='open'",[]
        elif mode=='draft':where,params="status='draft'",[]
        elif mode=='returned':where,params="status='returned'",[]
        elif mode=='mine':where,params='author=?',[str(author)]
        else:raise ValueError('Neplatný přehled.')
        if topic is not None:
            if topic not in TOPICS:raise ValueError('Neplatná oblast.')
            where+=' AND topic=?';params.append(topic)
        if level is not None:
            if level not in LEVELS:raise ValueError('Neplatná obtížnost.')
            where+=' AND level=?';params.append(level)
        if path is not None:
            if path not in PATHS:raise ValueError('Neplatná studijní trasa.')
            where+=' AND path=?';params.append(path)
        return [dict(r) for r in self.db.execute('SELECT * FROM challenges WHERE '+where+' ORDER BY id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def solved_ids(self,member):
        return {r[0] for r in self.db.execute("SELECT challenge FROM attempts WHERE member=? AND status='accepted'",(str(member),))}
    def path_progress(self,member,path=None):
        """Return curated learning paths with ordered open challenges and member progress."""
        solved=self.solved_ids(member)
        pending={r[0] for r in self.db.execute("SELECT challenge FROM attempts WHERE member=? AND status='pending'",(str(member),))}
        keys=[path] if path is not None else list(PATHS)
        if path is not None and path not in PATHS:raise ValueError('Neplatná studijní trasa.')
        out=[]
        level_order={'beginner':0,'intermediate':1,'advanced':2}
        for key in keys:
            rows=[dict(r) for r in self.db.execute("SELECT * FROM challenges WHERE status='open' AND path=? ORDER BY id ASC",(key,))]
            rows.sort(key=lambda r:(level_order.get(r['level'],9),r['id']))
            done=[r['id'] for r in rows if r['id'] in solved]
            nxt=next((r for r in rows if r['id'] not in solved and r['id'] not in pending and str(member) not in (r['author'],r['reviewer']) and (not r.get('prerequisite') or r['prerequisite'] in solved)),None)
            out.append({'key':key,'title':PATHS[key][0],'summary':PATHS[key][1],'total':len(rows),'solved':len(done),'challenges':rows,'next':nxt})
        return out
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
            if r.get('prerequisite') is not None:
                if not self.db.execute("SELECT 1 FROM attempts WHERE challenge=? AND member=? AND status='accepted'",(r['prerequisite'],member)).fetchone():
                    raise ValueError(f"Nejprve je nutné úspěšně vyřešit prerekvizitní výzvu #{r['prerequisite']}.")
            if self.db.execute("SELECT 1 FROM attempts WHERE challenge=? AND member=? AND status IN ('pending','accepted')",(cid,member)).fetchone():
                raise ValueError('Řešení již čeká na posouzení nebo bylo uznáno.')
            if self.db.execute('SELECT COUNT(*) FROM attempts WHERE member=? AND created>?',(member,now-86400)).fetchone()[0]>=5:
                raise ValueError('Denní limit je pět odevzdání napříč výzvami.')
            cur=self.db.execute('INSERT INTO attempts(challenge,member,answer,created) VALUES(?,?,?,?)',(cid,member,answer,now))
            self.db.commit();return cur.lastrowid
        except Exception:self.db.rollback();raise
    def grade(self,aid,reviewer,accepted,feedback):
        reviewer=str(snowflake(reviewer));feedback=clean(feedback,1000)
        from learning_review import ensure_available
        try:
            self.db.execute('BEGIN IMMEDIATE')
            a=self.attempt(aid)
            if a['member']==reviewer or a['status']!='pending':raise ValueError('Vlastní nebo již hodnocené řešení nelze posoudit.')
            ensure_available(self.db,aid,reviewer)
            self.db.execute('UPDATE attempts SET status=?,reviewer=?,feedback=?,reviewed=? WHERE id=?',('accepted' if accepted else 'returned',reviewer,feedback,int(time.time()),aid))
            self.db.execute('DELETE FROM challenge_review_claims WHERE attempt=?',(aid,))
            self.db.commit()
        except Exception:self.db.rollback();raise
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
            self.db.execute('DELETE FROM challenge_review_claims WHERE attempt=?',(aid,))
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
    def lab_enabled(self):
        row=self.db.execute('SELECT enabled FROM lab_service_policy WHERE id=1').fetchone()
        return bool(row['enabled']) if row else True
    def set_lab_enabled(self,enabled,actor):
        if type(enabled) is not bool:raise ValueError('Neplatný režim Open Lab.')
        actor=str(snowflake(actor))
        with self.db:
            self.db.execute('INSERT INTO lab_service_policy(id,enabled,actor,changed) VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled,actor=excluded.actor,changed=excluded.changed',(int(enabled),actor,int(time.time())))
    def create_lab_request(self,requester,env_type,purpose,duration_hours,challenge_id=None):
        """Record an authorized Open Lab resource request; never auto-provisions VMs."""
        requester=str(snowflake(requester))
        if env_type not in LAB_ENVS:raise ValueError('Neplatný typ laboratorního prostředí.')
        purpose=clean(purpose,1000,15)
        if type(duration_hours) is not int or not 1<=duration_hours<=168:raise ValueError('Délka rezervace musí být 1 až 168 hodin.')
        if challenge_id is not None:
            ch=self.get(challenge_id)
            if ch['status']!='open':raise ValueError('Lze navázat pouze otevřenou výzvu.')
        with self.db:
            if not self.lab_enabled():raise ValueError('Open Lab je dočasně pozastaven. Nové žádosti nepřijímáme.')
            if self.db.execute("SELECT COUNT(*) FROM lab_requests WHERE requester=? AND status='pending'",(requester,)).fetchone()[0]>=2:
                raise ValueError('Můžeš mít nejvýše dvě čekající laboratorní žádosti.')
            cur=self.db.execute('INSERT INTO lab_requests(requester,env_type,purpose,duration_hours,challenge_id,created) VALUES(?,?,?,?,?,?)',
                (requester,env_type,purpose,duration_hours,challenge_id,int(time.time())))
        return self.lab_request(cur.lastrowid)
    def lab_request(self,rid):
        r=self.db.execute('SELECT * FROM lab_requests WHERE id=?',(rid,)).fetchone()
        if not r:raise ValueError('Laboratorní žádost není dostupná.')
        return dict(r)
    def list_lab_requests(self,*,requester=None,status=None,page=1):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        clauses=[];params=[]
        if requester is not None:clauses.append('requester=?');params.append(str(requester))
        if status is not None:
            if status not in LAB_STATES:raise ValueError('Neplatný stav žádosti.')
            clauses.append('status=?');params.append(status)
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        return [dict(r) for r in self.db.execute('SELECT * FROM lab_requests'+where+' ORDER BY id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def review_lab_request(self,rid,reviewer,approve,note):
        reviewer=str(snowflake(reviewer));note=clean(note,500)
        with self.db:
            if approve and not self.lab_enabled():raise ValueError('Open Lab je pozastaven. Žádost nyní nelze schválit.')
            r=self.lab_request(rid)
            if r['status']!='pending' or r['requester']==reviewer:
                raise ValueError('Posoudit lze pouze cizí čekající laboratorní žádost.')
            self.db.execute('UPDATE lab_requests SET status=?,reviewer=?,note=?,reviewed=? WHERE id=?',
                ('approved' if approve else 'rejected',reviewer,note,int(time.time()),rid))
        return self.lab_request(rid)
    def withdraw_lab_request(self,rid,requester):
        requester=str(snowflake(requester))
        with self.db:
            r=self.lab_request(rid)
            if r['requester']!=requester or r['status']!='pending':
                raise ValueError('Stáhnout lze pouze vlastní čekající žádost.')
            self.db.execute("UPDATE lab_requests SET status='withdrawn' WHERE id=?",(rid,))
        return self.lab_request(rid)
