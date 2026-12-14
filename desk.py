"""Additive case lifecycle metadata; legacy cases table remains unchanged."""
import time

CATEGORY_LIMIT=40
NOTE_MIN_AGE=90*86400

def category_usage(channels,category_id):
    return sum(getattr(c,'category_id',None)==category_id for c in channels) if category_id is not None else 0
from experience import Cases,SERVICES

SPECIALISTS={'lab':('Infrastructure',),'collab':('Community Manager',)}
def route_ids(kind,mapped,consent):
    if not consent:return set()
    wanted=SPECIALISTS.get(kind,())
    missing=[k for k in wanted if k not in mapped]
    if missing:raise ValueError('Role specialistů nejsou namapovány.')
    return {mapped[k] for k in wanted}

# Scope 1 keeps existing private ticket ACLs. Scope 2 is assigned only at new creation.
DESK_BASE=('Administrator','Moderator')
DESK_SCOPE={
    'support':(*DESK_BASE,'Community Manager','Directorate'),
    'safety':(*DESK_BASE,'Community Manager'),
    'collab':(*DESK_BASE,'Community Manager','Directorate'),
    'lab':(*DESK_BASE,'Community Manager'),
}
DESK_RANKS={'Moderator':10,'Infrastructure':10,'Community Manager':20,'Administrator':30,'Directorate':40}

def desk_base_ids(kind,mapped,scope=1):
    names=DESK_BASE if scope==1 else DESK_SCOPE.get(kind) if scope==2 else None
    if not names or any(k not in mapped for k in names):raise ValueError('Chybí role obsluhy ticketu.')
    ids={mapped[k] for k in names}
    if len(ids)!=len(names):raise ValueError('Nejednoznačné role obsluhy.')
    return ids

def blocks_case_lane(existing_kind,requested_kind,phase):
    """One routine and one safety case per requester; unfinished phase blocks both."""
    if existing_kind not in SERVICES or requested_kind not in SERVICES:raise ValueError('Neplatná služba.')
    if phase=='closed':return False
    return phase!='open' or ((existing_kind=='safety')==(requested_kind=='safety'))

def case_base_ids(store,cid,kind,mapped):
    meta=store.meta(cid)
    return desk_base_ids(kind,mapped,meta.get('staff_scope',1) if meta else 1)

def desk_rank(raw,mapped,allowed):
    return max((rank for key,rank in DESK_RANKS.items() if mapped.get(key) in raw and mapped.get(key) in allowed),default=0)

PRIORITIES={'normal':'Standardní','high':'Zvýšená','urgent':'Naléhavá'}
PHASES={'open':'Otevřený','closing':'Uzavírání — ověřit','closed':'Uzavřený','reopening':'Znovuotevření — ověřit'}
ROUTING={'support':'Komunitní podpora','safety':'Bezpečnost a moderace','collab':'Spolupráce','lab':'Laboratorní podpora'}

def reason(value):
    value=value.strip()
    if not 3<=len(value)<=500 or any(ord(c)<32 and c not in '\n\t' for c in value):
        raise ValueError('Uveď důvod o 3–500 znacích bez citlivých údajů.')
    return value

class Desk(Cases):
    def __init__(self,path):
        super().__init__(path)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS desk_cases(
          id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
          owner TEXT NOT NULL, kind TEXT NOT NULL, phase TEXT NOT NULL DEFAULT 'open',
          priority TEXT NOT NULL DEFAULT 'normal', created INTEGER NOT NULL,
          updated INTEGER NOT NULL, closed INTEGER, resolution TEXT,
          rating INTEGER, pending_actor TEXT, pending_reason TEXT
        );
        CREATE TABLE IF NOT EXISTS desk_events(
          seq INTEGER PRIMARY KEY AUTOINCREMENT,
          id TEXT NOT NULL REFERENCES desk_cases(id) ON DELETE CASCADE,
          actor TEXT NOT NULL, action TEXT NOT NULL, note TEXT, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS desk_routing(
          id TEXT PRIMARY KEY REFERENCES desk_cases(id) ON DELETE CASCADE,
          consent INTEGER NOT NULL CHECK(consent=1), role_ids TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS desk_archive(
          id TEXT PRIMARY KEY REFERENCES desk_cases(id) ON DELETE CASCADE,
          location TEXT NOT NULL CHECK(location IN ('active','archive')),
          pending TEXT CHECK(pending IN ('active','archive')), actor TEXT
        );
        CREATE TABLE IF NOT EXISTS desk_note_retention(
          id TEXT PRIMARY KEY REFERENCES desk_cases(id) ON DELETE CASCADE,
          hold INTEGER NOT NULL DEFAULT 0 CHECK(hold IN (0,1)),
          minimized INTEGER
        );
        CREATE TABLE IF NOT EXISTS desk_intake_pending(
          owner TEXT NOT NULL, lane TEXT NOT NULL CHECK(lane IN ('routine','safety')),
          kind TEXT NOT NULL, created INTEGER NOT NULL, channel_id TEXT,
          PRIMARY KEY(owner,lane)
        );
        CREATE INDEX IF NOT EXISTS desk_event_case ON desk_events(id,seq);
        """)
        if 'revoking' not in {r['name'] for r in self.db.execute('PRAGMA table_info(desk_routing)')}:
            self.db.execute('ALTER TABLE desk_routing ADD COLUMN revoking INTEGER NOT NULL DEFAULT 0')
        if 'staff_scope' not in {r['name'] for r in self.db.execute('PRAGMA table_info(desk_cases)')}:
            self.db.execute('ALTER TABLE desk_cases ADD COLUMN staff_scope INTEGER NOT NULL DEFAULT 1')
        cols={r['name'] for r in self.db.execute('PRAGMA table_info(desk_cases)')}
        if 'delete_actor' not in cols:self.db.execute('ALTER TABLE desk_cases ADD COLUMN delete_actor TEXT')
        if 'channel_deleted' not in cols:self.db.execute('ALTER TABLE desk_cases ADD COLUMN channel_deleted INTEGER')
        self.db.commit()
    def event(self,cid,actor,action,note=None):
        self.db.execute('INSERT INTO desk_events(id,actor,action,note,created) VALUES(?,?,?,?,?)',(str(cid),str(actor),action,note,int(time.time())))
    def meta(self,cid):
        row=self.db.execute('SELECT * FROM desk_cases WHERE id=?',(str(cid),)).fetchone()
        return dict(row) if row else None
    def track(self,cid,owner,kind,*,staff_scope=1):
        if staff_scope not in (1,2):raise ValueError('Neplatná politika ticketu.')
        if kind not in SERVICES:raise ValueError('Neplatná služba.')
        if not self.db.execute('SELECT 1 FROM cases WHERE id=?',(str(cid),)).fetchone():
            raise ValueError('Ticket nemá ověřený původní záznam.')
        now=int(time.time())
        with self.db:
            r=self.meta(cid)
            if r:
                if r['owner']!=str(owner) or r['kind']!=kind:raise ValueError('Identita případu neodpovídá evidenci.')
            else:
                self.db.execute('INSERT INTO desk_cases(id,owner,kind,created,updated,staff_scope) VALUES(?,?,?,?,?,?)',(str(cid),str(owner),kind,now,now,staff_scope))
                self.event(cid,owner,'registered')
        return self.meta(cid)
    def intake_pending(self,owner,kind):
        lane='safety' if kind=='safety' else 'routine'
        row=self.db.execute('SELECT * FROM desk_intake_pending WHERE owner=? AND lane=?',(str(owner),lane)).fetchone()
        return dict(row) if row else None
    def intake_begin(self,owner,kind):
        if kind not in SERVICES:raise ValueError('Neplatná služba.')
        lane='safety' if kind=='safety' else 'routine'
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.intake_pending(owner,kind):raise ValueError('Předchozí vytvoření ticketu čeká na ruční ověření.')
            self.db.execute('INSERT INTO desk_intake_pending(owner,lane,kind,created) VALUES(?,?,?,?)',(str(owner),lane,kind,int(time.time())))
    def intake_rejected(self,owner,kind):
        """Clear only an unobserved reservation after a definite create rejection."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            pending=self.intake_pending(owner,kind)
            if not pending or pending['kind']!=kind or pending['channel_id'] is not None:
                raise ValueError('Vytvoření vyžaduje ruční ověření.')
            self.db.execute('DELETE FROM desk_intake_pending WHERE owner=? AND lane=?',(str(owner),pending['lane']))
    def intake_observe(self,owner,kind,cid):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            pending=self.intake_pending(owner,kind)
            if not pending or pending['kind']!=kind or pending['channel_id'] not in (None,str(cid)):
                raise ValueError('Identita rozpracovaného ticketu nesouhlasí.')
            self.db.execute('UPDATE desk_intake_pending SET channel_id=? WHERE owner=? AND lane=?',(str(cid),str(owner),pending['lane']))
    def register_new(self,cid,owner,kind,mapped,*,specialist=False,reserved=False):
        """Persist a newly verified channel, scope and optional consent atomically.
        Never adopt a pre-existing record or attach intake contents to the DB."""
        import json
        if kind not in SERVICES or type(specialist) is not bool or (specialist and kind!='lab'):
            raise ValueError('Neplatná služba nebo souhlas.')
        desk_base_ids(kind,mapped,2)
        extra=route_ids(kind,mapped,specialist)
        now=int(time.time())
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            pending=self.intake_pending(owner,kind)
            if reserved and (not pending or pending['kind']!=kind or pending['channel_id']!=str(cid)):
                raise ValueError('Vytvoření ticketu není ověřeno.')
            if pending and not reserved:raise ValueError('Vytvoření ticketu čeká na ověření.')
            if self.db.execute('SELECT 1 FROM cases WHERE id=?',(str(cid),)).fetchone():
                raise ValueError('Ticket už má evidenci; vyžaduje ruční kontrolu.')
            self.db.execute("INSERT INTO cases(id,status,assignee,intro) VALUES(?,'open',NULL,NULL)",(str(cid),))
            self.db.execute('INSERT INTO desk_cases(id,owner,kind,created,updated,staff_scope) VALUES(?,?,?,?,?,2)',(str(cid),str(owner),kind,now,now))
            self.event(cid,owner,'registered')
            if extra:
                self.db.execute('INSERT INTO desk_routing(id,consent,role_ids) VALUES(?,1,?)',(str(cid),json.dumps(sorted(extra))))
                self.event(cid,owner,'specialist_consent')
            if reserved:
                self.db.execute('DELETE FROM desk_intake_pending WHERE owner=? AND lane=?',(str(owner),pending['lane']))
        return self.meta(cid)
    def scope_preview(self,cid,mapped):
        """Read-only role delta for a registered, stable scope-1 case."""
        m=self.meta(cid)
        if not m or m['staff_scope']!=1:raise ValueError('Náhled je pouze pro evidovaný ticket s původním rozsahem.')
        if m['phase'] not in ('open','closed') or m['delete_actor'] or m['channel_deleted'] or self.archive_state(cid)['pending'] or self.route_pending(cid):
            raise ValueError('Případ není ve stabilním stavu.')
        specialists=self.route(cid,m['kind'],mapped)
        current_base=desk_base_ids(m['kind'],mapped,1)
        target_base=desk_base_ids(m['kind'],mapped,2)
        current=current_base|specialists
        target=target_base|specialists
        if any(type(rid) is not int or rid<=0 or list(mapped.values()).count(rid)!=1 for rid in current|target):
            raise ValueError('Nejednoznačná mapa rolí.')
        # Moving a consent-only role into base scope would defeat withdrawal:
        # identical effective access today is not identical future authority.
        consent_conflict=specialists & (target_base-current_base)
        protected=m['kind']=='safety' or bool(self.note_state(cid)['hold'])
        return {'current':current,'target':target,'added':target-current,
                'blocked':protected or bool(consent_conflict),'protected':protected,
                'consent_conflict':consent_conflict,'specialists':specialists}
    def record_route(self,cid,owner,kind,mapped):
        import json
        r=self.require(cid)
        if r['owner']!=str(owner) or r['kind']!=kind:raise ValueError('Identita žádosti nesouhlasí.')
        ids=route_ids(kind,mapped,True)
        if not ids:raise ValueError('Služba nemá specializovanou trasu.')
        if self.get(cid)['intro'] is not None:raise ValueError('Existující případ nelze rozšířit.')
        with self.db:
            self.db.execute('INSERT INTO desk_routing(id,consent,role_ids) VALUES(?,1,?)',(str(cid),json.dumps(sorted(ids))))
            self.event(cid,owner,'specialist_consent')
    def route_pending(self,cid):
        r=self.db.execute('SELECT revoking FROM desk_routing WHERE id=?',(str(cid),)).fetchone()
        return bool(r and r[0])
    def route(self,cid,kind,mapped,allow_pending=False):
        import json
        r=self.db.execute('SELECT role_ids,revoking FROM desk_routing WHERE id=?',(str(cid),)).fetchone()
        if not r:return set()
        if r['revoking'] and not allow_pending:raise ValueError('Odvolání souhlasu čeká na ověření.')
        ids=set(json.loads(r['role_ids']))
        if not ids or ids!=route_ids(kind,mapped,True):raise ValueError('Směrování případu neodpovídá původním rolím.')
        return ids
    def revoke_begin(self,cid,actor,kind,mapped):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            m=self.meta(cid)
            if not m or m['delete_actor'] or m['channel_deleted'] or m['kind']!=kind or m['phase'] not in ('open','closed') or self.archive_state(cid)['pending'] or not self.route(cid,kind,mapped):
                raise ValueError('Souhlas nelze v tomto stavu odvolat.')
            if self.db.execute('UPDATE desk_routing SET revoking=1 WHERE id=? AND revoking=0',(str(cid),)).rowcount!=1:
                raise ValueError('Souhlas se mezitím změnil.')
            self.event(cid,actor,'specialist_revoke_requested')
    def revoke_finish(self,cid,actor):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            m=self.meta(cid)
            if not m or m['delete_actor'] or m['channel_deleted'] or m['phase'] not in ('open','closed') or self.archive_state(cid)['pending']:
                raise ValueError('Případ není ve stabilním stavu.')
            if self.db.execute('DELETE FROM desk_routing WHERE id=? AND revoking=1',(str(cid),)).rowcount!=1:
                raise ValueError('Odvolání nečeká na ověření.')
            # Return to the base moderation queue; never retain an assignment
            # that may belong to a specialist who just lost access.
            self.db.execute("UPDATE cases SET status='open',assignee=NULL WHERE id=?",(str(cid),))
            self.db.execute('UPDATE desk_cases SET updated=? WHERE id=?',(int(time.time()),str(cid)))
            self.event(cid,actor,'specialist_revoked')
    def phase(self,cid):
        r=self.meta(cid)
        return r['phase'] if r else 'open'
    def require(self,cid,phase='open'):
        r=self.meta(cid)
        if not r or r['phase']!=phase or r['delete_actor'] or r['channel_deleted'] or self.route_pending(cid):raise ValueError('Případ není v požadovaném stavu.')
        return r
    def change(self,cid,action,actor,override=False):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid)
            placement=self.archive_state(cid)
            if placement['pending'] or placement['location']!='active':
                raise ValueError('Umístění případu není ověřeno.')
            new,who=self.transition(cid,action,actor,override)
            if self.db.execute('UPDATE cases SET status=?,assignee=? WHERE id=?',(new,who,str(cid))).rowcount!=1:
                raise ValueError('Případ není dostupný.')
            self.db.execute('UPDATE desk_cases SET updated=? WHERE id=?',(int(time.time()),str(cid)))
            self.event(cid,actor,'workflow:'+action)
        return self.get(cid)
    def triage(self,cid,actor,priority,note,override=False):
        note=reason(note)
        if priority not in PRIORITIES:raise ValueError('Neplatná priorita.')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid)
            if self.archive_state(cid)!= {'location':'active','pending':None}:raise ValueError('Umístění případu není ověřeno.')
            cur=self.get(cid)
            if not cur['assignee'] or (cur['assignee']!=str(actor) and not override):raise ValueError('Prioritu mění řešitel nebo správce již převzatého případu.')
            self.db.execute('UPDATE desk_cases SET priority=?,updated=? WHERE id=?',(priority,int(time.time()),str(cid)))
            self.event(cid,actor,'priority:'+priority,note)
    def transfer(self,cid,actor,target,note,override=False):
        note=reason(note)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid);cur=self.get(cid)
            if self.archive_state(cid)!= {'location':'active','pending':None}:raise ValueError('Umístění případu není ověřeno.')
            if cur['assignee']!=str(actor) and not override:raise ValueError('Předání provádí řešitel nebo správce.')
            if cur['assignee']==str(target) or (not cur['assignee'] and not override):raise ValueError('Vyber jiného oprávněného řešitele.')
            self.db.execute("UPDATE cases SET status='active',assignee=? WHERE id=?",(str(target),str(cid)))
            self.db.execute('UPDATE desk_cases SET updated=? WHERE id=?',(int(time.time()),str(cid)))
            self.event(cid,actor,'transfer:'+str(target),note)
    def begin(self,cid,actor,action,note):
        note=reason(note)
        before,pending={'close':('open','closing'),'reopen':('closed','reopening')}[action]
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid,before)
            placement=self.archive_state(cid)
            if placement['pending'] or placement['location']!='active':raise ValueError('Nejprve ověř nebo vrať archivovaný případ.')
            cur=self.db.execute('UPDATE desk_cases SET phase=?,pending_actor=?,pending_reason=?,updated=? WHERE id=? AND phase=?',(pending,str(actor),note,int(time.time()),str(cid),before))
            if cur.rowcount!=1:raise ValueError('Stav případu se mezitím změnil.')
            self.event(cid,actor,action+'_requested')
        return self.meta(cid)
    def _finish_locked(self,cid,r,observed_closed):
        if not r or r['phase'] not in ('closing','reopening'):raise ValueError('Případ nečeká na ověření.')
        closing=r['phase']=='closing'
        if type(observed_closed) is not bool or observed_closed!=closing:
            raise ValueError('Discord ACL nepotvrdilo očekávaný stav. Nutná kontrola správce.')
        now=int(time.time())
        if closing:
            self.db.execute("UPDATE desk_cases SET phase='closed',closed=?,resolution=pending_reason,rating=NULL,pending_actor=NULL,pending_reason=NULL,updated=? WHERE id=?",(now,now,str(cid)))
        else:
            self.db.execute("UPDATE desk_cases SET phase='open',closed=NULL,resolution=NULL,rating=NULL,pending_actor=NULL,pending_reason=NULL,updated=? WHERE id=?",(now,str(cid)))
            self.db.execute("UPDATE cases SET status='open',assignee=NULL WHERE id=?",(str(cid),))
        self.event(cid,r['pending_actor'],'closed' if closing else 'reopened',r['pending_reason'])
    def finish(self,cid,observed_closed):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self._finish_locked(cid,self.meta(cid),observed_closed)
        return self.meta(cid)
    def reconcile(self,cid,actor,observed_closed):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.meta(cid)
            if not r or r['phase'] not in ('closing','reopening') or type(observed_closed) is not bool:
                raise ValueError('Případ nečeká na ruční ověření nebo chybí ověřený stav.')
            if observed_closed==(r['phase']=='closing'):
                self._finish_locked(cid,r,observed_closed)
            else:
                self.db.execute('UPDATE desk_cases SET phase=?,pending_actor=NULL,pending_reason=NULL,updated=? WHERE id=?',('closed' if observed_closed else 'open',int(time.time()),str(cid)))
                self.event(cid,actor,'operation_not_applied')
            self.event(cid,actor,'manual_acl_verified')
        return self.meta(cid)
    def archive_state(self,cid):
        r=self.db.execute('SELECT location,pending FROM desk_archive WHERE id=?',(str(cid),)).fetchone()
        return dict(r) if r else {'location':'active','pending':None}
    def archive_begin(self,cid,actor,destination):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid,'closed')
            r=self.archive_state(cid)
            if destination not in ('active','archive') or r['pending'] or r['location']==destination:
                raise ValueError('Přesun není dostupný.')
            self.db.execute('INSERT INTO desk_archive(id,location,pending,actor) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET pending=excluded.pending,actor=excluded.actor',
                (str(cid),r['location'],destination,str(actor)))
            self.event(cid,actor,'archive_move_requested')
    def archive_finish(self,cid,observed,reviewer=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.require(cid,'closed')
            r=self.db.execute('SELECT * FROM desk_archive WHERE id=?',(str(cid),)).fetchone()
            if not r or not r['pending'] or observed not in ('active','archive'):
                raise ValueError('Přesun nečeká na ověření.')
            if observed!=r['pending'] and (reviewer is None or observed!=r['location']):
                raise ValueError('Přesun nebyl potvrzen.')
            self.db.execute('UPDATE desk_archive SET location=?,pending=NULL,actor=NULL WHERE id=?',(observed,str(cid)))
            self.event(cid,reviewer or r['actor'],'archived' if observed=='archive' and observed==r['pending'] else 'archive_returned' if observed==r['pending'] else 'archive_move_not_applied')
    def rate(self,cid,actor,rating):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            r=self.require(cid,'closed')
            if r['owner']!=str(actor) or type(rating) is not int or not 1<=rating<=5:raise ValueError('Hodnocení je dostupné žadateli uzavřeného ticketu (1–5).')
            if r['rating'] is not None:raise ValueError('Tento případ už byl ohodnocen.')
            self.db.execute('UPDATE desk_cases SET rating=?,updated=? WHERE id=?',(rating,int(time.time()),str(cid)))
            self.event(cid,actor,'rated')
    def note_state(self,cid):
        row=self.db.execute('SELECT hold,minimized FROM desk_note_retention WHERE id=?',(str(cid),)).fetchone()
        return dict(row) if row else {'hold':0,'minimized':None}
    def note_hold(self,cid,actor,enabled):
        if not self.meta(cid) or type(enabled) is not bool:raise ValueError('Případ není dostupný.')
        with self.db:
            if bool(self.note_state(cid)['hold'])==enabled:return
            self.db.execute('INSERT INTO desk_note_retention(id,hold) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET hold=excluded.hold',(str(cid),int(enabled)))
            self.event(cid,actor,'notes_hold' if enabled else 'notes_hold_removed')
    def delete_candidate(self,cid,moderation):
        m=self.require(cid,'closed');placement=self.archive_state(cid)
        if m['kind'] not in ('support','lab','collab') or placement['pending'] or m['pending_actor'] or m['pending_reason']:
            raise ValueError('Mazat lze pouze stabilní běžný uzavřený ticket.')
        if self.note_state(cid)['hold']:raise ValueError('Případ má ochranu záznamů.')
        if moderation is None:raise ValueError('Moderátorskou a auditní evidenci nelze ověřit.')
        tables={r[0] for r in moderation.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'moderation_ticket_links','audit_outbox'}<=tables:raise ValueError('Moderátorskou a auditní evidenci nelze ověřit.')
        if moderation.db.execute('SELECT 1 FROM moderation_ticket_links WHERE ticket=? LIMIT 1',(str(cid),)).fetchone():
            raise ValueError('Případ má historii vazeb na moderaci.')
        if moderation.db.execute("SELECT 1 FROM audit_outbox WHERE stream='tickets' AND object_id=? AND retention_hold=1 LIMIT 1",(str(cid),)).fetchone():
            raise ValueError('Případ má chráněný auditní záznam.')
        return m
    def delete_begin(self,cid,actor,note,moderation):
        note=reason(note)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.delete_candidate(cid,moderation)
            self.db.execute('UPDATE desk_cases SET delete_actor=?,updated=? WHERE id=?',(str(actor),int(time.time()),str(cid)))
            self.event(cid,actor,'channel_delete_requested',note)
    def delete_finish(self,cid,actor,absent):
        if type(absent) is not bool:raise ValueError('Výsledek odstranění kanálu není ověřen.')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            m=self.meta(cid)
            if not m or not m['delete_actor'] or m['channel_deleted'] or m['phase']!='closed':
                raise ValueError('Mazání nečeká na ověření.')
            now=int(time.time())
            self.db.execute('UPDATE desk_cases SET delete_actor=NULL,channel_deleted=?,updated=? WHERE id=?',(now if absent else None,now,str(cid)))
            self.event(cid,actor,'channel_deleted' if absent else 'channel_delete_not_applied')
    def note_candidate(self,cid,moderation,now=None):
        now=int(time.time()) if now is None else now
        m=self.meta(cid);placement=self.archive_state(cid)
        if not m or m['kind'] not in ('support','lab','collab') or m['phase']!='closed' or not m['closed'] or m['closed']>now-NOTE_MIN_AGE or m['closed']<m['created']:
            raise ValueError('Pouze běžný případ uzavřený nejméně 90 dní.')
        if placement['location']!='archive' or placement['pending'] or self.route_pending(cid) or m['pending_actor'] or m['pending_reason'] or m['delete_actor']:
            raise ValueError('Případ musí být stabilní a archivovaný.')
        if self.note_state(cid)['hold']:raise ValueError('Případ má ochranu záznamů.')
        if moderation is None:raise ValueError('Moderátorskou a auditní evidenci nelze ověřit.')
        tables={r[0] for r in moderation.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'moderation_ticket_links','audit_outbox'}<=tables:raise ValueError('Moderátorskou a auditní evidenci nelze ověřit.')
        if moderation.db.execute('SELECT 1 FROM moderation_ticket_links WHERE ticket=? LIMIT 1',(str(cid),)).fetchone():
            raise ValueError('Případ má historii vazeb na moderaci.')
        if moderation.db.execute("SELECT 1 FROM audit_outbox WHERE stream='tickets' AND object_id=? AND retention_hold=1 LIMIT 1",(str(cid),)).fetchone():
            raise ValueError('Případ má chráněný auditní záznam.')
        count=self.db.execute('SELECT COUNT(*) FROM desk_events WHERE id=? AND note IS NOT NULL',(str(cid),)).fetchone()[0]
        if not count and m['resolution'] is None:raise ValueError('Nejsou žádné místní poznámky k minimalizaci.')
        return {'notes':count,'resolution':m['resolution'] is not None}
    def minimize_notes(self,cid,actor,moderation,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            result=self.note_candidate(cid,moderation,now)
            self.db.execute('UPDATE desk_cases SET resolution=NULL WHERE id=?',(str(cid),))
            self.db.execute('UPDATE desk_events SET note=NULL WHERE id=?',(str(cid),))
            self.db.execute('INSERT INTO desk_note_retention(id,minimized) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET minimized=excluded.minimized',(str(cid),now))
            self.event(cid,actor,'notes_minimized')
        return result
    def history(self,cid):
        return [dict(r) for r in self.db.execute('SELECT * FROM desk_events WHERE id=? ORDER BY seq DESC LIMIT 15',(str(cid),))]
    def by_owner(self,uid,limit=20,*,offset=0,filter='all'):
        """Bounded private case discovery with deterministic ordering."""
        if type(limit) is not int or not 1<=limit<=100 or type(offset) is not int or not 0<=offset<=10000:
            raise ValueError('Neplatný rozsah případů.')
        clause={'all':'','open':" AND d.phase='open'",'closed':" AND d.phase='closed'",
                'pending':" AND (d.phase NOT IN ('open','closed') OR d.delete_actor IS NOT NULL OR a.pending IS NOT NULL OR COALESCE(r.revoking,0)=1)"}.get(filter)
        if clause is None:raise ValueError('Neplatný filtr.')
        rows=self.db.execute("""
            SELECT d.id,d.kind,d.phase,d.priority,d.created,d.updated,d.closed,d.channel_deleted,d.delete_actor,
                   c.status,c.assignee,COALESCE(a.location,'active') AS location,
                   a.pending AS archive_pending,COALESCE(r.revoking,0) AS route_pending
            FROM desk_cases d
            JOIN cases c ON c.id=d.id
            LEFT JOIN desk_archive a ON a.id=d.id
            LEFT JOIN desk_routing r ON r.id=d.id
            WHERE d.owner=?"""+clause+"""
            ORDER BY CASE d.phase WHEN 'open' THEN 0 ELSE 1 END, d.updated DESC,d.id DESC
            LIMIT ? OFFSET ?""",(str(uid),limit,offset)).fetchall()
        return [dict(r) for r in rows]
    def workload(self):
        """Open-case assignment breakdown and actionable pending operations."""
        unassigned=self.db.execute("SELECT COUNT(*) FROM desk_cases d JOIN cases c ON c.id=d.id WHERE d.phase='open' AND (c.assignee IS NULL OR c.assignee='')").fetchone()[0]
        by_staff=[(r['assignee'],r['n']) for r in self.db.execute("SELECT c.assignee,COUNT(*) n FROM desk_cases d JOIN cases c ON c.id=d.id WHERE d.phase='open' AND c.assignee IS NOT NULL AND c.assignee<>'' GROUP BY c.assignee ORDER BY n DESC, c.assignee ASC LIMIT 10")]
        pending=[]
        for r in self.db.execute("SELECT id,phase FROM desk_cases WHERE phase NOT IN ('open','closed') ORDER BY id LIMIT 10"):
            pending.append({'id':r['id'],'reason':PHASES.get(r['phase'],r['phase'])})
        for r in self.db.execute("SELECT id,pending FROM desk_archive WHERE pending IS NOT NULL ORDER BY id LIMIT 10"):
            pending.append({'id':r['id'],'reason':'Přesun do archivu' if r['pending']=='archive' else 'Návrat z archivu'})
        for r in self.db.execute("SELECT id FROM desk_routing WHERE revoking=1 ORDER BY id LIMIT 10"):
            pending.append({'id':r['id'],'reason':'Odvolání souhlasu týmu'})
        for r in self.db.execute('SELECT id FROM desk_cases WHERE delete_actor IS NOT NULL ORDER BY id LIMIT 10'):
            pending.append({'id':r['id'],'reason':'Mazání kanálu'})
        return {'unassigned':unassigned,'by_staff':by_staff,'pending_ops':pending}
    def metrics(self):
        rows=self.db.execute('SELECT phase,COUNT(*) n FROM desk_cases GROUP BY phase').fetchall()
        ratings=self.db.execute("SELECT COUNT(*) n,AVG(rating) avg FROM desk_cases WHERE phase='closed' AND rating IS NOT NULL").fetchone()
        return {r['phase']:r['n'] for r in rows},ratings['n'],ratings['avg']
