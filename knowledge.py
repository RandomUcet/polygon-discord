"""Opt-in reviewed resource catalogue. No remote fetch or message copying."""
import sqlite3, time, unicodedata, re
from pathlib import Path
from audit_sources import emit
from urllib.parse import urlsplit, urlunsplit

TOPICS={'security':'Kyberbezpečnost','network':'Sítě','systems':'Linux a infrastruktura','dev':'Vývoj softwaru','data':'Data a AI','hardware':'Hardware a IoT','society':'Technologie a společnost','other':'Ostatní'}
LANGUAGES={'cs':'Čeština','sk':'Slovenčina'}
KINDS={'own':'Vlastní materiál','reference':'Doporučený zdroj'}
STATES={'pending':'Čeká na posouzení','published':'Schváleno','returned':'Vráceno k úpravě'}

def clean(value,limit,required=True):
    value=str(value).strip()
    if (required and not value) or len(value)>limit:
        raise ValueError(f'Vyplň text v rozsahu nejvýše {limit} znaků.')
    if any(unicodedata.category(c) in ('Cc','Cf') and c not in '\n\t' for c in value):
        raise ValueError('Text obsahuje nepovolené znaky.')
    return value

def public_link(value):
    value=clean(value,500)
    try:
        if any(c.isspace() or c in '<>\\' for c in value):raise ValueError()
        u=urlsplit(value);host=(u.hostname or '').encode('idna').decode('ascii').lower()
        if u.scheme!='https' or u.username is not None or u.password is not None or u.port not in (443,None) or u.query or u.fragment:raise ValueError()
        if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*',host) or host.endswith(('.local','.internal','.localhost','.test','.invalid','.onion')):raise ValueError()
        return urlunsplit(('https',host,u.path or '/','',''))
    except (ValueError,UnicodeError):
        raise ValueError('Použij veřejný HTTPS odkaz bez přihlašovacích údajů, parametrů a fragmentu. Dostupnost ověří recenzent.') from None

def folded(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c))

class Knowledge:
    def __init__(self,path):
        self.audit=None
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.create_function('folded',1,folded,deterministic=True)
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS knowledge(
          id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL,
          title TEXT NOT NULL, summary TEXT NOT NULL, url TEXT NOT NULL,
          topic TEXT NOT NULL, language TEXT NOT NULL, kind TEXT NOT NULL,
          attribution TEXT NOT NULL, rights TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', reviewer TEXT, note TEXT,
          created INTEGER NOT NULL, updated INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS knowledge_status ON knowledge(status,updated);
        CREATE UNIQUE INDEX IF NOT EXISTS knowledge_active_url ON knowledge(url)
          WHERE status IN ('pending','published');
        """)
        existing={r['name'] for r in self.db.execute('PRAGMA table_info(knowledge)')}
        for name,definition in [('revision','INTEGER NOT NULL DEFAULT 1'),('consented','INTEGER'),('rights_reviewed','INTEGER'),('body',"TEXT NOT NULL DEFAULT ''")]:
            if name not in existing:self.db.execute(f'ALTER TABLE knowledge ADD COLUMN {name} {definition}')
        self.db.execute("""CREATE TABLE IF NOT EXISTS knowledge_catalog(
          pack TEXT NOT NULL, slug TEXT NOT NULL,
          knowledge_id INTEGER NOT NULL UNIQUE REFERENCES knowledge(id) ON DELETE CASCADE,
          PRIMARY KEY(pack,slug)
        )""")
        self.db.commit()
    def get(self,aid):
        row=self.db.execute('SELECT * FROM knowledge WHERE id=?',(aid,)).fetchone()
        if row is None:raise ValueError('Položka není dostupná.')
        return dict(row)
    def submit(self,author,title,summary,url,topic,language,kind,attribution,rights,consent):
        if consent is not True:raise ValueError('Bez výslovného souhlasu návrh nevytvoříme.')
        if topic not in TOPICS or language not in LANGUAGES or kind not in KINDS:raise ValueError('Neplatná kategorie, jazyk nebo typ.')
        title,summary=clean(title,100),clean(summary,700)
        url=public_link(url);attribution,rights=clean(attribution,80,False),clean(rights,100)
        now=int(time.time())
        try:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute("SELECT COUNT(*) FROM knowledge WHERE author=? AND status='pending'",(str(author),)).fetchone()[0]>=5:raise ValueError('Máš pět návrhů čekajících na posouzení.')
            cur=self.db.execute("""INSERT INTO knowledge(author,title,summary,url,topic,language,kind,attribution,rights,created,updated,consented)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",(str(author),title,summary,url,topic,language,kind,attribution,rights,now,now,now))
            self.db.commit();return self.get(cur.lastrowid)
        except sqlite3.IntegrityError:
            self.db.rollback();raise ValueError('Odkaz už je v katalogu nebo čeká na posouzení.') from None
        except Exception:
            self.db.rollback();raise
    def revise(self,aid,author,expected_revision,title,summary,url,attribution,rights,consent):
        if consent is not True:raise ValueError('Bez výslovného souhlasu návrh nezměníme.')
        title,summary=clean(title,100),clean(summary,700)
        url=public_link(url);attribution,rights=clean(attribution,80,False),clean(rights,100)
        now=int(time.time())
        try:
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                row=self.get(aid)
                if row['author']!=str(author) or row['status']!='returned' or row['revision']!=expected_revision:raise ValueError('Vrácený návrh nebo jeho revize už není dostupná.')
                if self.db.execute("SELECT COUNT(*) FROM knowledge WHERE author=? AND status='pending'",(str(author),)).fetchone()[0]>=5:raise ValueError('Máš pět návrhů čekajících na posouzení.')
                self.db.execute("UPDATE knowledge SET title=?,summary=?,url=?,attribution=?,rights=?,status='pending',reviewer=NULL,note=NULL,revision=revision+1,consented=?,rights_reviewed=NULL,updated=? WHERE id=?",(title,summary,url,attribution,rights,now,now,aid))
        except sqlite3.IntegrityError:raise ValueError('Odkaz už je v katalogu nebo čeká na posouzení.') from None
        return self.get(aid)
    def review(self,aid,reviewer,approve,note='',expected_revision=None,rights_checked=False):
        note=clean(note,500,required=not approve)
        with self.db:
            row=self.get(aid)
            if row['author']==str(reviewer):raise ValueError('Vlastní návrh nemůžeš posoudit.')
            if row['status']!='pending' or (expected_revision is not None and row['revision']!=expected_revision):raise ValueError('Návrh nebo jeho revize už není ve frontě.')
            if approve and rights_checked is not True:raise ValueError('Před schválením výslovně ověř licenci a oprávnění.')
            now=int(time.time())
            cur=self.db.execute("""UPDATE knowledge SET status=?,reviewer=?,note=?,updated=?,rights_reviewed=?
            WHERE id=? AND status='pending' AND author<>? AND revision=?""",('published' if approve else 'returned',str(reviewer),note,now,now if approve else None,aid,str(reviewer),row['revision']))
            if cur.rowcount!=1:raise ValueError('Stav návrhu se mezitím změnil.')
        if approve:emit(self.audit,'resources','resource_published',object_id=aid)
        return self.get(aid)
    def remove(self,aid,actor,staff=False,expected_revision=None):
        with self.db:
            row=self.get(aid)
            if (row['author']!=str(actor) and not staff) or (expected_revision is not None and row['revision']!=expected_revision):raise ValueError('Položka nebo její revize není dostupná.')
            self.db.execute('DELETE FROM knowledge WHERE id=?',(aid,))
        if row['status']=='published':emit(self.audit,'resources','resource_removed',object_id=aid)
    def search(self,query='',topic=None,language=None,page=1):
        query=clean(query,100,False)
        if (topic is not None and topic not in TOPICS) or (language is not None and language not in LANGUAGES):raise ValueError('Neplatný filtr.')
        if not 1<=page<=100:raise ValueError('Strana musí být v rozsahu 1 až 100.')
        clauses,params=["status='published'"],[]
        for field,value in [('topic',topic),('language',language)]:
            if value is not None:clauses.append(field+'=?');params.append(value)
        for word in folded(query).split():
            clauses.append("instr(folded(title||' '||summary),?)>0");params.append(word)
        return [dict(r) for r in self.db.execute('SELECT * FROM knowledge WHERE '+' AND '.join(clauses)+' ORDER BY updated DESC,id DESC LIMIT ? OFFSET ?',params+[5,(page-1)*5])]
    def listing(self,*,author=None,pending=False,page=1):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        if pending:where,params="status='pending'",[]
        elif author is not None:where,params='author=?',[str(author)]
        else:raise ValueError('Vyber vlastní záznamy nebo frontu.')
        return [dict(r) for r in self.db.execute('SELECT * FROM knowledge WHERE '+where+' ORDER BY id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
