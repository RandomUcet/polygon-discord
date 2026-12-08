"""Polygon Learning: verified educational catalog, roadmaps and personal progress.

Shares challenges.sqlite3 so existing 8-database backup/restore invariants stay intact.
External completion tracking is strictly self-reported; Polygon never claims
independent verification of external courses or certificates.
"""
import ipaddress,re,time,unicodedata
from urllib.parse import urlsplit,urlunsplit
from core import snowflake

SUBJECTS={
    'cyber':'Kybernetická bezpečnost',
    'network':'Počítačové sítě',
    'linux':'Linux a systémy',
    'dev':'Vývoj softwaru',
    'cloud':'Cloud a kontejnery',
    'dfir':'Digitální forenzika a SOC',
    'ai_data':'AI a práce s daty',
    'certs':'Certifikační cesty',
}
DIFFICULTIES={
    'beginner':'Začátečník',
    'intermediate':'Pokročilý',
    'advanced':'Expert / specializace',
}
LANGUAGES={
    'cs':'Čeština',
    'sk':'Slovenčina',
    'en':'Angličtina',
    'multi':'Více jazyků (vč. EN)',
}
PRICING={
    'free':'Zcela zdarma',
    'free_paid_exam':'Výuka zdarma · zkouška placená',
    'freemium':'Freemium (základ zdarma)',
    'student_offer':'Studentský program / škola',
    'free_trial':'Časově omezená zkouška',
    'paid':'Placený kurz',
}
CREDENTIALS={
    'none':'Bez certifikátu',
    'digital_badge':'Digitální odznak',
    'completion_cert':'Osvědčení o absolvování',
    'pro_cert_paid_exam':'Profesní certifikace (placená zkouška)',
}
PROGRESS_STATES={
    'saved':'Uloženo na později',
    'in_progress':'Právě studuji',
    'completed':'Dokončeno (vlastní záznam)',
}
RESOURCE_STATES={'draft':'Koncept','published':'Zveřejněno','archived':'Archivováno'}

# Curated roadmaps connecting Polygon challenges (challenges.PATHS), Knowledge topics,
# verified external resources and existing Discord profile roles.
ROADMAPS={
    'cyber':{
        'title':'Kybernetická bezpečnost od základů',
        'summary':'Bezpečnostní myšlení, síťová obrana, webové zranitelnosti a praktický trénink v povolených labech.',
        'challenge_path':'cyber_basics',
        'knowledge_topic':'security',
        'roles':('Cybersecurity','Blue Team','Red Team','OSINT'),
        'steps':('netacad-intro-cyber','nukib-osveta','thm-free-rooms','portswigger-wsa','netacad-endpoint-sec'),
    },
    'network':{
        'title':'Počítačové sítě a provoz',
        'summary':'TCP/IP, adresace, směrování, Packet Tracer, analýza provozu a příprava na CCST/CCNA.',
        'challenge_path':'net_ops',
        'knowledge_topic':'network',
        'roles':('Networking','Infrastructure'),
        'steps':('netacad-net-basics','netacad-packet-tracer','wireshark-docs','netacad-ccna-itn','netacad-net-path'),
    },
    'linux':{
        'title':'Linux a správa systémů',
        'summary':'Příkazová řádka, oprávnění, procesy, shell, automatizace a základní bezpečnost serveru.',
        'challenge_path':'net_ops',
        'knowledge_topic':'systems',
        'roles':('Linux','Infrastructure'),
        'steps':('overthewire-bandit','netacad-linux-unhatched','lf-intro-linux','mit-missing-semester','redhat-academy'),
    },
    'dev':{
        'title':'Vývoj softwaru a bezpečný kód',
        'summary':'Python, Git, webové technologie, čistá architektura a bezpečnostní kontrola aplikací.',
        'challenge_path':'dev_sec',
        'knowledge_topic':'dev',
        'roles':('Software Development','Web Development'),
        'steps':('netacad-python-1','github-skills','cs50p-python','freecodecamp','owasp-top10'),
    },
    'cloud':{
        'title':'Cloud, Docker a Kubernetes',
        'summary':'Kontejnerizace, cloudová architektura, IAM a správa produkčních clusterů.',
        'challenge_path':'dev_sec',
        'knowledge_topic':'systems',
        'roles':('Cloud','Infrastructure'),
        'steps':('docker-learn','lf-intro-k8s','ms-learn','aws-skill-builder','gcp-skills'),
    },
    'dfir':{
        'title':'Digitální forenzika a SOC obrana',
        'summary':'Analýza logů, časová osa incidentu, MITRE ATT&CK a obranné vyšetřování.',
        'challenge_path':'dfir_lab',
        'knowledge_topic':'security',
        'roles':('Blue Team','Cybersecurity','OSINT'),
        'steps':('netacad-cyber-threat','mitre-attack','blue-team-labs','picoctf','htb-academy'),
    },
    'ai_data':{
        'title':'AI, strojové učení a data',
        'summary':'Python pro data, základy ML, praktické neuronové sítě a kritické ověřování výstupů.',
        'challenge_path':'dev_sec',
        'knowledge_topic':'data',
        'roles':('AI / Machine Learning','Data & Analytics'),
        'steps':('netacad-python-1','netacad-python-2','kaggle-learn','fast-ai','cs50x'),
    },
    'certs':{
        'title':'Certifikační cesty (výuka vs. zkouška)',
        'summary':'Přehled oficiálních cest: co je dostupné zdarma k přípravě a za jaké profesní zkoušky se platí.',
        'challenge_path':'cyber_basics',
        'knowledge_topic':'security',
        'roles':('Cybersecurity','Networking','Cloud'),
        'steps':('netacad-cyber-path','netacad-net-path','ms-learn-certs','aws-skill-builder','lf-intro-k8s'),
    },
}

def _clean(value,limit,required=True):
    s=' '.join(str(value or '').split())
    s=''.join(c for c in s if not unicodedata.category(c).startswith('C'))
    if (required and not s) or len(s)>limit:
        raise ValueError(f'Vyplň text v rozsahu nejvýše {limit} znaků.')
    return s

def _folded(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(text or '').casefold()) if not unicodedata.combining(c))

def official_url(value):
    s=_clean(value,500)
    if any(c.isspace() or c in '<>\\' for c in s):raise ValueError('Neplatný veřejný HTTPS odkaz.')
    u=urlsplit(s)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443) or u.fragment:
        raise ValueError('Odkaz musí být veřejný HTTPS bez přihlašovacích údajů.')
    host=u.hostname.lower()
    try:ipaddress.ip_address(host)
    except ValueError:pass
    else:raise ValueError('Použij oficiální doménu, ne IP adresu.')
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',host) or host.endswith(('.local','.internal','.localhost','.test','.invalid','.example','.onion')):
        raise ValueError('Použij veřejnou oficiální doménu.')
    return urlunsplit(('https',host,u.path or '/',u.query,''))

class Learning:
    def __init__(self,challenges_store):
        self.db=challenges_store.db
        self.challenges=challenges_store
        self.db.create_function('folded',1,_folded,deterministic=True)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS learning_resources(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          slug TEXT UNIQUE,
          provider TEXT NOT NULL,
          title TEXT NOT NULL,
          summary TEXT NOT NULL,
          url TEXT NOT NULL UNIQUE,
          subject TEXT NOT NULL,
          difficulty TEXT NOT NULL,
          language TEXT NOT NULL,
          duration TEXT NOT NULL,
          prerequisites TEXT NOT NULL,
          access_req TEXT NOT NULL,
          pricing TEXT NOT NULL,
          credential TEXT NOT NULL,
          verified_at TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'published',
          author TEXT NOT NULL,
          reviewer TEXT,
          created INTEGER NOT NULL,
          updated INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS learning_filter ON learning_resources(status,subject,difficulty,pricing);
        CREATE TABLE IF NOT EXISTS learning_progress(
          member TEXT NOT NULL,
          resource_id INTEGER NOT NULL REFERENCES learning_resources(id) ON DELETE CASCADE,
          state TEXT NOT NULL,
          updated INTEGER NOT NULL,
          PRIMARY KEY(member,resource_id)
        );
        CREATE TABLE IF NOT EXISTS learning_catalog(
          pack TEXT NOT NULL,
          slug TEXT NOT NULL,
          resource_id INTEGER NOT NULL UNIQUE REFERENCES learning_resources(id) ON DELETE CASCADE,
          PRIMARY KEY(pack,slug)
        );
        """)
        self.db.commit()

    def get(self,rid):
        r=self.db.execute('SELECT * FROM learning_resources WHERE id=?',(int(rid),)).fetchone()
        if not r:raise ValueError('Vzdělávací zdroj nebyl nalezen.')
        return dict(r)

    def by_slug(self,slug):
        r=self.db.execute("SELECT * FROM learning_resources WHERE slug=? AND status='published'",(slug,)).fetchone()
        return dict(r) if r else None

    def count_published(self):
        return self.db.execute("SELECT COUNT(*) FROM learning_resources WHERE status='published'").fetchone()[0]

    def add(self,*,author,provider,title,summary,url,subject,difficulty,language,duration,prerequisites,access_req,pricing,credential,verified_at,status='draft',reviewer=None,slug=None,now=None):
        if subject not in SUBJECTS or difficulty not in DIFFICULTIES or language not in LANGUAGES or pricing not in PRICING or credential not in CREDENTIALS or status not in RESOURCE_STATES:
            raise ValueError('Neplatná klasifikace zdroje.')
        now=int(time.time()) if now is None else now
        vals=(
            slug,
            _clean(provider,80),
            _clean(title,120),
            _clean(summary,600),
            official_url(url),
            subject,difficulty,language,
            _clean(duration,60),
            _clean(prerequisites,140),
            _clean(access_req,120),
            pricing,credential,
            _clean(verified_at,20),
            status,
            str(snowflake(author)),
            str(snowflake(reviewer)) if reviewer is not None else None,
            now,now,
        )
        with self.db:
            cur=self.db.execute("""INSERT INTO learning_resources
              (slug,provider,title,summary,url,subject,difficulty,language,duration,prerequisites,access_req,pricing,credential,verified_at,status,author,reviewer,created,updated)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",vals)
        return self.get(cur.lastrowid)

    def browse(self,*,subject=None,difficulty=None,free_only=False,certs_only=False,query='',page=1,page_size=8):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        clauses=["status='published'"];params=[]
        if subject:
            if subject not in SUBJECTS:raise ValueError('Neplatný obor.')
            clauses.append('subject=?');params.append(subject)
        if difficulty:
            if difficulty not in DIFFICULTIES:raise ValueError('Neplatná obtížnost.')
            clauses.append('difficulty=?');params.append(difficulty)
        if free_only:
            clauses.append("pricing IN ('free','free_paid_exam','freemium')")
        if certs_only:
            clauses.append("credential IN ('digital_badge','completion_cert','pro_cert_paid_exam')")
        q=_clean(query,100,False)
        for word in _folded(q).split():
            clauses.append("instr(folded(title||' '||provider||' '||summary),?)>0");params.append(word)
        where=' AND '.join(clauses)
        total=self.db.execute('SELECT COUNT(*) FROM learning_resources WHERE '+where,params).fetchone()[0]
        rows=[dict(r) for r in self.db.execute(
            'SELECT * FROM learning_resources WHERE '+where+" ORDER BY CASE difficulty WHEN 'beginner' THEN 0 WHEN 'intermediate' THEN 1 ELSE 2 END, CASE pricing WHEN 'free' THEN 0 WHEN 'free_paid_exam' THEN 1 WHEN 'freemium' THEN 2 ELSE 3 END, id LIMIT ? OFFSET ?",
            params+[page_size,(page-1)*page_size])]
        return rows,total

    def set_progress(self,member,resource_id,state,now=None):
        member=str(snowflake(member));now=int(time.time()) if now is None else now
        r=self.get(resource_id)
        if r['status']!='published':raise ValueError('Zdroj není zveřejněn.')
        with self.db:
            if state is None or state=='remove':
                self.db.execute('DELETE FROM learning_progress WHERE member=? AND resource_id=?',(member,r['id']))
                return None
            if state not in PROGRESS_STATES:raise ValueError('Neplatný stav postupu.')
            self.db.execute('INSERT INTO learning_progress VALUES(?,?,?,?) ON CONFLICT(member,resource_id) DO UPDATE SET state=excluded.state,updated=excluded.updated',(member,r['id'],state,now))
        return state

    def progress_map(self,member):
        return {r['resource_id']:r['state'] for r in self.db.execute('SELECT resource_id,state FROM learning_progress WHERE member=?',(str(member),))}

    def member_items(self,member,state=None,page=1,page_size=10):
        member=str(member)
        if state and state not in PROGRESS_STATES:raise ValueError('Neplatný filtr.')
        where='p.member=? AND r.status=\'published\''+( ' AND p.state=?' if state else '')
        args=[member,state] if state else [member]
        rows=[dict(r) for r in self.db.execute(
            'SELECT r.*, p.state progress_state, p.updated progress_updated FROM learning_progress p JOIN learning_resources r ON r.id=p.resource_id WHERE '+where+' ORDER BY p.updated DESC, r.id LIMIT ? OFFSET ?',
            args+[page_size,(page-1)*page_size])]
        return rows

    def progress_summary(self,member):
        out={'saved':0,'in_progress':0,'completed':0}
        for r in self.db.execute("SELECT p.state,COUNT(*) n FROM learning_progress p JOIN learning_resources r ON r.id=p.resource_id WHERE p.member=? AND r.status='published' GROUP BY p.state",(str(member),)):
            if r['state'] in out:out[r['state']]=r['n']
        return out

    def recommend_for_roles(self,member,role_names,limit=5):
        """Personalized next-step recommendations using existing profile role names only."""
        role_set=set(role_names or ())
        done={rid for rid,st in self.progress_map(member).items() if st=='completed'}
        matched_subjects=[]
        for key,rm in ROADMAPS.items():
            if role_set & set(rm['roles']):matched_subjects.append(key)
        if not matched_subjects:
            matched_subjects=['cyber','network','linux','dev']
        rows=[]
        for subj in matched_subjects:
            items,_=self.browse(subject=subj,free_only=True,page=1,page_size=10)
            for item in items:
                if item['id'] not in done and all(x['id']!=item['id'] for x in rows):
                    rows.append(item)
                    if len(rows)>=limit:return rows,matched_subjects
        if len(rows)<limit:
            items,_=self.browse(free_only=True,page=1,page_size=15)
            for item in items:
                if item['id'] not in done and all(x['id']!=item['id'] for x in rows):
                    rows.append(item)
                    if len(rows)>=limit:break
        return rows,matched_subjects

    def roadmap_detail(self,key,member):
        if key not in ROADMAPS:raise ValueError('Neznámá studijní trasa.')
        rm=ROADMAPS[key]
        prog=self.progress_map(member)
        resources=[]
        for slug in rm['steps']:
            r=self.by_slug(slug)
            if r:
                r['progress_state']=prog.get(r['id'])
                resources.append(r)
        ch_paths=self.challenges.path_progress(member,rm['challenge_path'])
        return {'key':key,**rm,'resources':resources,'challenge_progress':ch_paths[0] if ch_paths else None}
