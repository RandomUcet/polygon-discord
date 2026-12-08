"""Durable, independently reviewed editorial queue; no Discord dependency."""
import sqlite3
import time
from pathlib import Path
from core import PUBLISH, snowflake
from experience import valid_source

class Editorial:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('''CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, service TEXT NOT NULL,
            author TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
            source TEXT NOT NULL, status TEXT NOT NULL, created INTEGER NOT NULL,
            reviewer TEXT, reviewed INTEGER, reason TEXT, publish_at INTEGER,
            message_id TEXT, channel_id TEXT)''')
        if 'revision' not in {r['name'] for r in self.db.execute('PRAGMA table_info(articles)')}:
            self.db.execute('ALTER TABLE articles ADD COLUMN revision INTEGER NOT NULL DEFAULT 1')
        self.db.execute('''CREATE TABLE IF NOT EXISTS article_revisions(
            article_id INTEGER NOT NULL, revision INTEGER NOT NULL, snapshot TEXT NOT NULL,
            changed INTEGER NOT NULL, PRIMARY KEY(article_id,revision))''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS article_reconciliation(
            article_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, actor TEXT NOT NULL,
            channel_id TEXT NOT NULL, message_id TEXT NOT NULL UNIQUE, verified INTEGER NOT NULL)''')
        self.db.commit()

    def get(self, aid):
        row = self.db.execute('SELECT * FROM articles WHERE id=?', (aid,)).fetchone()
        if row is None:
            raise ValueError('Článek neexistuje.')
        return dict(row)

    def submit(self, service, author, title, body, source='', now=None):
        if service not in PUBLISH:
            raise ValueError('Neplatná redakční služba.')
        author = str(snowflake(author))
        title, body = title.strip(), body.strip()
        if not (1 <= len(title) <= 200 and 1 <= len(body) <= 3500):
            raise ValueError('Nadpis 1–200 znaků, text 1–3500 znaků.')
        source = valid_source(source)
        if service in ('brief', 'security') and not source:
            raise ValueError('U technologických a bezpečnostních zpráv je veřejný zdroj povinný.')
        with self.db:
            cur = self.db.execute('''INSERT INTO articles(service,author,title,body,source,status,created)
                VALUES(?,?,?,?,?,'pending',?)''', (service,author,title,body,source,int(time.time() if now is None else now)))
        return self.get(cur.lastrowid)

    def review(self, aid, reviewer, approve, reason='', publish_at=None, now=None, expected_revision=None):
        reviewer = str(snowflake(reviewer))
        now = int(time.time() if now is None else now)
        article = self.get(aid)
        if expected_revision is not None and article['revision']!=expected_revision:raise ValueError('Koncept byl upraven; otevři nový náhled.')
        if article['author'] == reviewer:
            raise ValueError('Vlastní článek nesmíš schválit ani zamítnout jako recenzent.')
        reason = reason.strip()
        if not approve and not (3 <= len(reason) <= 500):
            raise ValueError('U zamítnutí uveď důvod (3–500 znaků).')
        if len(reason) > 500:
            raise ValueError('Poznámka může mít nejvýše 500 znaků.')
        due = int(publish_at) if publish_at is not None else now
        if approve and not now <= due <= now + 30*86400:
            raise ValueError('Termín publikace musí být v příštích 30 dnech.')
        with self.db:
            cur = self.db.execute('''UPDATE articles SET status=?,reviewer=?,reviewed=?,reason=?,publish_at=?
                WHERE id=? AND status='pending' AND revision=? ''', ('approved' if approve else 'rejected',reviewer,now,reason,due if approve else None,aid,article['revision']))
            if cur.rowcount != 1:
                raise ValueError('Článek už není ve frontě ke schválení.')
        return self.get(aid)

    def revision_content(self,aid,actor,body,title=None,source=None):
        article=self.get(aid)
        if str(snowflake(actor))!=article['author'] or article['status'] not in ('rejected','withdrawn'):
            raise ValueError('Upravit lze pouze vlastní vrácený nebo stažený koncept.')
        # Weekly digest retains its original source selection and period.
        has_digests=self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='observatory_digests'").fetchone()
        digest=has_digests and self.db.execute('SELECT 1 FROM observatory_digests WHERE article_id=?',(aid,)).fetchone()
        body=body.strip()
        if digest:
            marker='\n\n**Výběr ze zdroje — nikoli úplný soupis**'
            if title is not None or source is not None or not 20<=len(body)<=1200 or marker in body:
                raise ValueError('U digestu uprav pouze český kontext (20–1200 znaků).')
            _,sep,tail=article['body'].partition(marker)
            if not sep:raise ValueError('Původní zdrojový výběr nelze ověřit.')
            body=body+sep+tail
        title=article['title'] if title is None else title.strip()
        source=article['source'] if source is None else valid_source(source)
        if not 1<=len(title)<=200 or not 1<=len(body)<=3500:raise ValueError('Nadpis 1–200 znaků, text 1–3500 znaků.')
        if article['service'] in ('brief','security') and not source:raise ValueError('Veřejný zdroj je povinný.')
        return article,title,body,source
    def revise(self,aid,actor,body,title=None,source=None,expected_revision=None,now=None):
        import json
        with self.db:
            r,title,body,source=self.revision_content(aid,actor,body,title,source)
            if expected_revision!=r['revision']:raise ValueError('Koncept se změnil; otevři nový náhled.')
            if (title,body,source)==(r['title'],r['body'],r['source']):raise ValueError('Obsah nebyl změněn.')
            self.db.execute('INSERT INTO article_revisions VALUES(?,?,?,?)',(aid,r['revision'],json.dumps(r,ensure_ascii=False),int(time.time() if now is None else now)))
            cur=self.db.execute("UPDATE articles SET title=?,body=?,source=?,revision=revision+1,status='pending',reviewer=NULL,reviewed=NULL,reason=NULL,publish_at=NULL WHERE id=? AND revision=? AND status IN ('rejected','withdrawn')",
                (title,body,source,aid,r['revision']))
            if cur.rowcount!=1:raise ValueError('Koncept se změnil.')
        return self.get(aid)
    def list(self, services, author=None, pending_only=False, limit=15):
        services = tuple(services)
        if not services:
            return []
        q = 'SELECT * FROM articles WHERE service IN (' + ','.join('?' for _ in services) + ')'
        args = list(services)
        if author is not None:
            q += ' AND author=?'; args.append(str(snowflake(author)))
        if pending_only:
            q += " AND status='pending'"
        q += ' ORDER BY id DESC LIMIT ?'; args.append(min(max(int(limit),1),25))
        return [dict(r) for r in self.db.execute(q,args)]

    def withdraw(self, aid, actor, reason, override=False):
        actor = str(snowflake(actor))
        article = self.get(aid)
        if actor != article['author'] and not override:
            raise ValueError('Stažení je dostupné autorovi nebo správci.')
        reason = reason.strip()
        if not 3 <= len(reason) <= 500:
            raise ValueError('Uveď důvod stažení (3–500 znaků).')
        with self.db:
            cur = self.db.execute("UPDATE articles SET status='withdrawn',reason=? WHERE id=? AND status IN ('pending','approved')",(reason,aid))
            if cur.rowcount != 1:
                raise ValueError('Článek již nelze stáhnout. Ověř stav publikace.')
        return self.get(aid)

    def due(self, now=None):
        now = int(time.time() if now is None else now)
        return [dict(r) for r in self.db.execute("SELECT * FROM articles WHERE status='approved' AND publish_at<=? ORDER BY publish_at,id LIMIT 5",(now,))]

    def claim(self, aid, now=None):
        now = int(time.time() if now is None else now)
        with self.db:
            cur = self.db.execute("UPDATE articles SET status='sending' WHERE id=? AND status='approved' AND publish_at<=?",(aid,now))
        return cur.rowcount == 1

    def finish(self, aid, channel_id, message_id):
        with self.db:
            cur = self.db.execute("UPDATE articles SET status='published',channel_id=?,message_id=? WHERE id=? AND status='sending'",(str(snowflake(channel_id)),str(snowflake(message_id)),aid))
            if cur.rowcount != 1: raise ValueError('Článek není ve stavu odesílání.')

    def reconcile_delivered(self,aid,revision,actor,channel_id,message_id,now=None):
        """Persist a positively verified receipt. Caller must validate remote identity/content."""
        actor,channel_id,message_id=map(lambda x:str(snowflake(x)),(actor,channel_id,message_id))
        r=self.get(aid)
        if r['status']!='blocked' or r['revision']!=revision or not r['reviewer'] or r['reviewer']==r['author']:
            raise ValueError('Článek nečeká na ověření doručení.')
        with self.db:
            if self.db.execute('SELECT 1 FROM articles WHERE message_id=?',(message_id,)).fetchone():
                raise ValueError('Zpráva už je evidovaná.')
            cur=self.db.execute("UPDATE articles SET status='published',channel_id=?,message_id=? WHERE id=? AND revision=? AND status='blocked'",
                (channel_id,message_id,aid,revision))
            if cur.rowcount!=1:raise ValueError('Stav článku se změnil.')
            self.db.execute('INSERT INTO article_reconciliation VALUES(?,?,?,?,?,?)',(aid,revision,actor,channel_id,message_id,int(time.time() if now is None else now)))
        return self.get(aid)
    def fail(self, aid, reason):
        # Never retry automatically after an uncertain network send.
        with self.db:
            self.db.execute("UPDATE articles SET status='blocked',reason=? WHERE id=? AND status='sending'",(reason[:500],aid))

    def recover(self):
        with self.db:
            self.db.execute("UPDATE articles SET status='blocked',reason='Přerušené odeslání; zkontroluj cílový kanál před dalším pokusem.' WHERE status='sending'")
    def discard_blocked(self, aid, actor, reason):
        """Explicit owner/admin closure of a blocked article verified as NOT delivered in Discord."""
        actor = str(snowflake(actor))
        reason = reason.strip()
        if not 3 <= len(reason) <= 500:
            raise ValueError('Uveď důvod uzavření blokovaného článku (3–500 znaků).')
        with self.db:
            r = self.get(aid)
            if r['status'] != 'blocked':
                raise ValueError('Uzavřít lze pouze blokovaný článek po kontrole cílového kanálu.')
            cur = self.db.execute("UPDATE articles SET status='withdrawn',reason=? WHERE id=? AND status='blocked'", (f'Neodesláno (ověřeno {actor}): {reason}'[:500], aid))
            if cur.rowcount != 1:
                raise ValueError('Stav článku se mezitím změnil.')
        return self.get(aid)
