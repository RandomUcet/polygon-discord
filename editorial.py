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

    def review(self, aid, reviewer, approve, reason='', publish_at=None, now=None):
        reviewer = str(snowflake(reviewer))
        now = int(time.time() if now is None else now)
        article = self.get(aid)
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
                WHERE id=? AND status='pending' ''', ('approved' if approve else 'rejected',reviewer,now,reason,due if approve else None,aid))
            if cur.rowcount != 1:
                raise ValueError('Článek už není ve frontě ke schválení.')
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

    def fail(self, aid, reason):
        # Never retry automatically after an uncertain network send.
        with self.db:
            self.db.execute("UPDATE articles SET status='blocked',reason=? WHERE id=? AND status='sending'",(reason[:500],aid))

    def recover(self):
        with self.db:
            self.db.execute("UPDATE articles SET status='blocked',reason='Přerušené odeslání; zkontroluj cílový kanál před dalším pokusem.' WHERE status='sending'")
