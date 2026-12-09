"""Durable moderation cases. No automatic punishment or raw evidence retention."""
import sqlite3,time
from pathlib import Path
from dataclasses import dataclass

ACTIONS={'warning':'Evidované varování','timeout':'Dočasné omezení komunikace','kick':'Vyloučení ze serveru','ban':'Zákaz vstupu na server','unmute':'Zrušení timeoutu','unban':'Zrušení zákazu vstupu'}
REVERSALS=frozenset(('unmute','unban'))
STATUS={'executing':'Čeká na ověření zásahu','applied':'Provedeno','uncertain':'Nutná ruční kontrola','not_applied':'Neprovedeno'}
APPEALS={'pending':'Čeká na nezávislé posouzení','upheld':'Rozhodnutí potvrzeno','accepted':'Odvolání uznáno'}
REMEDIES={'warning_invalidated':'Varování zneplatněno','timeout_inactive':'Ověřeno: člen již nemá aktivní timeout'}

def text(value,limit=500):
    value=value.strip()
    if not value or len(value)>limit or any(ord(c)<32 and c not in '\n\t' for c in value):
        raise ValueError(f'Vyplň srozumitelný text (1–{limit} znaků).')
    return value

@dataclass(frozen=True)
class Actor:
    id:int
    position:tuple
    staff:bool=False
    administrator:bool=False
    bot:bool=False
    moderate:bool=False
    kick:bool=False
    ban:bool=False

def validate(actor,target,bot,owner,kind,minutes,active_timeout=False):
    if kind not in ACTIONS or (kind!='timeout' and minutes!=0) or (kind=='timeout' and not 1<=minutes<=1440):
        raise ValueError('Varování nemá délku; timeout musí být 1 až 1440 minut.')
    if actor.bot or (actor.id!=owner and not (actor.staff and actor.moderate)):
        raise ValueError('Chybí oprávnění moderátora.')
    if target.id in (owner,actor.id,bot.id) or target.bot or target.staff or target.administrator:
        raise ValueError('Tento účet nelze tímto nástrojem sankcionovat. Obrať se na vedení.')
    if actor.id!=owner and actor.position<=target.position:
        raise ValueError('Hierarchie moderátora nedovoluje zásah.')
    if kind in ('kick','ban'):
        if actor.id!=owner and not (getattr(actor,kind) or actor.administrator):
            raise ValueError('Chybí konkrétní oprávnění k zásahu.')
        if not (getattr(bot,kind) or bot.administrator) or bot.position<=target.position:
            raise ValueError('Bot nemá potřebné oprávnění nebo postavení.')
    if kind in ('timeout','unmute'):
        if not (bot.moderate or bot.administrator) or bot.position<=target.position:
            raise ValueError('Bot nemá potřebné oprávnění nebo postavení.')
        if kind=='timeout' and active_timeout:
            raise ValueError('Člen už má aktivní timeout. Tento nástroj jej nepřepisuje.')
        if kind=='unmute' and not active_timeout:
            raise ValueError('Člen nemá aktivní timeout.')

class Moderation:
    def __init__(self,path):
        path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS sanctions(
          id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL, actor TEXT NOT NULL,
          kind TEXT NOT NULL, minutes INTEGER NOT NULL, reason TEXT NOT NULL,
          status TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS active_operation ON sanctions(target)
          WHERE status IN ('executing','uncertain');
        CREATE TABLE IF NOT EXISTS appeals(
          case_id INTEGER PRIMARY KEY REFERENCES sanctions(id), author TEXT NOT NULL,
          reason TEXT NOT NULL, status TEXT NOT NULL, reviewer TEXT, decision TEXT,
          created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS moderation_ticket_links(
          case_id INTEGER NOT NULL REFERENCES sanctions(id), ticket TEXT NOT NULL,
          actor TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1)),
          created INTEGER NOT NULL, changed INTEGER NOT NULL,
          PRIMARY KEY(case_id,ticket)
        );
        CREATE INDEX IF NOT EXISTS moderation_ticket_active ON moderation_ticket_links(ticket,active);
        CREATE TABLE IF NOT EXISTS moderation_remedies(
          case_id INTEGER PRIMARY KEY REFERENCES sanctions(id), actor TEXT NOT NULL,
          outcome TEXT NOT NULL CHECK(outcome IN ('warning_invalidated','timeout_inactive')),
          note TEXT NOT NULL, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS moderation_events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER NOT NULL REFERENCES sanctions(id),
          actor TEXT NOT NULL, event TEXT NOT NULL, note TEXT, created INTEGER NOT NULL
        );
        """)
        self.db.commit()
    def event(self,cid,actor,event,note=None):
        self.db.execute('INSERT INTO moderation_events(case_id,actor,event,note,created) VALUES(?,?,?,?,?)',(cid,str(actor),event,note,int(time.time())))
    def get(self,cid):
        row=self.db.execute('SELECT * FROM sanctions WHERE id=?',(cid,)).fetchone()
        if row is None:raise ValueError('Případ není dostupný.')
        return dict(row)
    def create(self,target,actor,kind,minutes,reason):
        reason=text(reason)
        if str(target)==str(actor) or kind not in ACTIONS or (kind!='timeout' and minutes!=0) or (kind=='timeout' and not 1<=minutes<=1440):
            raise ValueError('Neplatný zásah.')
        now=int(time.time())
        try:
            with self.db:
                cur=self.db.execute('INSERT INTO sanctions(target,actor,kind,minutes,reason,status,created,updated) VALUES(?,?,?,?,?,?,?,?)',
                  (str(target),str(actor),kind,minutes,reason,'applied' if kind=='warning' else 'executing',now,now))
                cid=cur.lastrowid
                self.event(cid,actor,'warning_recorded' if kind=='warning' else kind+'_requested')
        except sqlite3.IntegrityError:
            raise ValueError('Pro tohoto člena už existuje neověřený zásah. Nejdříve jej prověř.') from None
        return self.get(cid)
    def recorded_ban(self,target,reason):
        # A non-owner can reverse only an applied ban issued by this bot.
        if not isinstance(reason,str) or not reason.startswith('CYLAB case #'):return False
        suffix=reason.removeprefix('CYLAB case #')
        if not suffix.isascii() or not suffix.isdecimal() or len(suffix)>18:return False
        row=self.db.execute("SELECT id FROM sanctions WHERE id=? AND target=? AND kind='ban' AND status='applied'",(int(suffix),str(target))).fetchone()
        if row is None:return False
        return not self.db.execute("SELECT 1 FROM sanctions WHERE target=? AND kind='unban' AND status='applied' AND id>? LIMIT 1",(str(target),row['id'])).fetchone()
    def finish(self,cid,confirmed):
        with self.db:
            row=self.get(cid)
            status='applied' if confirmed else 'uncertain'
            cur=self.db.execute("UPDATE sanctions SET status=?,updated=? WHERE id=? AND status='executing'",(status,int(time.time()),cid))
            if cur.rowcount!=1:raise ValueError('Stav případu se mezitím změnil.')
            self.event(cid,row['actor'],row['kind']+('_confirmed' if confirmed else '_uncertain'))
        return self.get(cid)
    def recover(self):
        with self.db:
            rows=self.db.execute("SELECT id,actor FROM sanctions WHERE status='executing'").fetchall()
            self.db.execute("UPDATE sanctions SET status='uncertain',updated=? WHERE status='executing'",(int(time.time()),))
            for r in rows:self.event(r['id'],r['actor'],'restart_uncertain')
        return len(rows)
    def reconcile(self,cid,actor,applied,note):
        note=text(note)
        with self.db:
            if self.get(cid)['target']==str(actor):raise ValueError('Vlastní případ musí ověřit jiný správce.')
            cur=self.db.execute("UPDATE sanctions SET status=?,updated=? WHERE id=? AND status='uncertain'",('applied' if applied else 'not_applied',int(time.time()),cid))
            if cur.rowcount!=1:raise ValueError('Pouze neověřený zásah lze ručně uzavřít.')
            self.event(cid,actor,'manual_verified' if applied else 'manual_not_applied',note)
        return self.get(cid)
    def appeal(self,cid,author,reason):
        reason=text(reason,1000)
        try:
            with self.db:
                row=self.get(cid)
                if row['target']!=str(author) or row['status']!='applied' or row['kind'] in REVERSALS:raise ValueError('Případ není dostupný pro odvolání.')
                self.db.execute("INSERT INTO appeals(case_id,author,reason,status,created) VALUES(?,?,?,'pending',?)",(cid,str(author),reason,int(time.time())))
                self.event(cid,author,'appeal_submitted')
        except sqlite3.IntegrityError:raise ValueError('K tomuto případu již existuje odvolání.') from None
    def get_appeal(self,cid):
        row=self.db.execute('SELECT * FROM appeals WHERE case_id=?',(cid,)).fetchone()
        return dict(row) if row else None
    def decide(self,cid,reviewer,accepted,note):
        note=text(note,1000)
        with self.db:
            row=self.get(cid)
            if str(reviewer) in (row['actor'],row['target']):raise ValueError('Odvolání musí posoudit nezávislý moderátor.')
            cur=self.db.execute("UPDATE appeals SET status=?,reviewer=?,decision=? WHERE case_id=? AND status='pending'",('accepted' if accepted else 'upheld',str(reviewer),note,cid))
            if cur.rowcount!=1:raise ValueError('Odvolání již není ve frontě.')
            self.event(cid,reviewer,'appeal_accepted' if accepted else 'appeal_upheld')
    def ticket_links(self,ticket):
        return [r[0] for r in self.db.execute('SELECT case_id FROM moderation_ticket_links WHERE ticket=? AND active=1 ORDER BY case_id',(str(ticket),))]
    def linked_ticket_count(self,cid):
        return self.db.execute('SELECT COUNT(*) FROM moderation_ticket_links WHERE case_id=? AND active=1',(cid,)).fetchone()[0]
    def ticket_link_check(self,cid,ticket,actor,reporter,unlink=False):
        r=self.get(cid)
        if str(actor) in (str(reporter),r['target']) or r['status']!='applied' or r['kind'] in REVERSALS:
            raise ValueError('Propojení vyžaduje nezávislého moderátora a evidovaný provedený zásah.')
        if type(ticket) is not int or ticket<=0:raise ValueError('Neplatná identita ticketu.')
        active=cid in self.ticket_links(ticket)
        if unlink!=active:raise ValueError('Propojení už existuje nebo není dostupné.')
        if not unlink and (len(self.ticket_links(ticket))>=5 or self.linked_ticket_count(cid)>=20):
            raise ValueError('Limit propojení byl dosažen.')
        return r
    def ticket_link(self,cid,ticket,actor,reporter,unlink=False):
        with self.db:
            self.ticket_link_check(cid,ticket,actor,reporter,unlink)
            now=int(time.time())
            self.db.execute("""INSERT INTO moderation_ticket_links(case_id,ticket,actor,active,created,changed)
                VALUES(?,?,?,?,?,?) ON CONFLICT(case_id,ticket) DO UPDATE SET actor=excluded.actor,active=excluded.active,changed=excluded.changed""",
                (cid,str(ticket),str(actor),int(not unlink),now,now))
            # The normal audit projection must not disclose a reporter's ticket ID.
            self.event(cid,actor,'safety_ticket_unlinked' if unlink else 'safety_ticket_linked')
    def remedy(self,cid):
        row=self.db.execute('SELECT * FROM moderation_remedies WHERE case_id=?',(cid,)).fetchone()
        return dict(row) if row else None
    def remedy_candidate(self,cid,actor):
        r=self.get(cid);a=self.get_appeal(cid)
        if r['status']!='applied' or not a or a['status']!='accepted' or self.remedy(cid):
            raise ValueError('Náprava je dostupná jen pro uznané a dosud nevyřízené odvolání.')
        if r['kind'] not in ('warning','timeout'):
            raise ValueError('Kick a ban vyžadují ruční nápravu vedením; tento nástroj je automaticky nezruší.')
        if str(actor) in (r['actor'],r['target']):
            raise ValueError('Nápravu musí uzavřít nezávislý moderátor.')
        return r
    def complete_remedy(self,cid,actor,outcome,note):
        note=text(note,500)
        with self.db:
            r=self.remedy_candidate(cid,actor)
            expected='warning_invalidated' if r['kind']=='warning' else 'timeout_inactive'
            if outcome!=expected:raise ValueError('Výsledek neodpovídá typu opatření.')
            self.db.execute('INSERT INTO moderation_remedies(case_id,actor,outcome,note,created) VALUES(?,?,?,?,?)',
                (cid,str(actor),outcome,note,int(time.time())))
            self.event(cid,actor,'remedy_'+outcome)
        return self.remedy(cid)
    def listing(self,target=None,queue=None,page=1,viewer=None,before=None,case_id=None):
        if type(page) is not int or not 1<=page<=100:raise ValueError('Neplatná strana.')
        for value in (before,case_id):
            if value is not None and (type(value) is not int or value<=0):raise ValueError('Neplatné číslo případu.')
        sql='SELECT s.* FROM sanctions s';params=[];where=[]
        if target is not None:
            if queue is not None or viewer is not None:raise ValueError('Neplatný přehled.')
            where.extend(('s.target=?',"s.status='applied'"));params.append(str(target))
        elif queue=='appeals':
            sql+=' JOIN appeals a ON s.id=a.case_id';where.append("a.status='pending'")
        elif queue=='uncertain':where.append("s.status IN ('executing','uncertain')")
        elif queue=='remedies':
            sql+=' JOIN appeals a ON s.id=a.case_id LEFT JOIN moderation_remedies r ON s.id=r.case_id'
            where.extend(("s.status='applied'","a.status='accepted'",'r.case_id IS NULL'))
        elif queue!='all':raise ValueError('Neplatný přehled.')
        if viewer is not None:
            where.append('s.target<>?');params.append(str(viewer))
            if queue in ('appeals','remedies'):where.append('s.actor<>?');params.append(str(viewer))
        if before is not None:where.append('s.id<?');params.append(before)
        if case_id is not None:where.append('s.id=?');params.append(case_id)
        if where:sql+=' WHERE '+' AND '.join(where)
        return [dict(r) for r in self.db.execute(sql+' ORDER BY s.id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def member_history(self,target,viewer,page=1,before=None):
        """Moderator lookup of another member's moderation cases; never exposes viewer's own target cases."""
        if type(page) is not int or not 1<=page<=100:raise ValueError('Neplatná strana.')
        if before is not None and (type(before) is not int or before<=0):raise ValueError('Neplatné číslo případu.')
        if str(target)==str(viewer):raise ValueError('Pro vlastní případy použij /moderace moje.')
        clauses=['target=?'];params=[str(target)]
        if before is not None:clauses.append('id<?');params.append(before)
        return [dict(r) for r in self.db.execute('SELECT * FROM sanctions WHERE '+' AND '.join(clauses)+' ORDER BY id DESC LIMIT 10 OFFSET ?',params+[(page-1)*10])]
    def history(self,cid):
        return [dict(r) for r in self.db.execute('SELECT * FROM moderation_events WHERE case_id=? ORDER BY id DESC LIMIT 20',(cid,))]
