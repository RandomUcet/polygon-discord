"""Local configurable moderation signals and durable human-reviewed incidents."""
import time
from collections import OrderedDict,deque
from core import snowflake
from guard_links import domain,matches,MAX_DOMAINS

RULES={
 'flood':('Zahlcení zprávami',8,8,3,30,2,60),
 'mentions':('Hromadné zmínky',6,1,3,50,1,1),
 'raid':('Nárazový příchod členů',8,60,3,50,10,300),
 'links':('Rizikové domény',1,1,1,1,1,1),
}
OPEN_LIMIT=2000
INCIDENT_STATES={'open':'Čeká na posouzení','dismissed':'Nepotvrzeno','confirmed':'Potvrzeno bez sankce','linked':'Propojený případ'}
PAGE_SIZE=10
MINIMIZE_AGE=90*86400
class Guard:
    def __init__(self,audit,clock=time.time,monotonic=time.monotonic):
        self.audit=audit;self.db=audit.db;self.clock=clock;self.monotonic=monotonic
        self.windows=OrderedDict();self.joins=deque(maxlen=50);self.raid_last=None
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS guard_rules(
          rule TEXT PRIMARY KEY, enabled INTEGER NOT NULL, threshold INTEGER NOT NULL,
          window INTEGER NOT NULL, changed_by TEXT, changed INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS guard_domains(domain TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS guard_exemptions(
          kind TEXT NOT NULL, target TEXT NOT NULL, PRIMARY KEY(kind,target)
        );
        CREATE TABLE IF NOT EXISTS guard_incidents(
          id INTEGER PRIMARY KEY AUTOINCREMENT, rule TEXT NOT NULL,
          subject TEXT, channel TEXT, message TEXT, observed INTEGER NOT NULL,
          threshold INTEGER NOT NULL, window INTEGER NOT NULL, created INTEGER NOT NULL,
          state TEXT NOT NULL DEFAULT 'open', reviewer TEXT, case_id INTEGER REFERENCES sanctions(id),
          resolved INTEGER
        );
        CREATE INDEX IF NOT EXISTS guard_open ON guard_incidents(state,id);
        CREATE INDEX IF NOT EXISTS guard_history_lookup ON guard_incidents(state,rule,id);
        CREATE INDEX IF NOT EXISTS guard_message_lookup ON guard_incidents(rule,channel,message);
        """)
        if 'reaction' not in {r['name'] for r in self.db.execute('PRAGMA table_info(guard_rules)')}:
            self.db.execute("ALTER TABLE guard_rules ADD COLUMN reaction TEXT NOT NULL DEFAULT 'signal'")
        if 'revision' not in {r['name'] for r in self.db.execute('PRAGMA table_info(guard_rules)')}:
            self.db.execute('ALTER TABLE guard_rules ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
        if 'rule_revision' not in {r['name'] for r in self.db.execute('PRAGMA table_info(guard_incidents)')}:
            self.db.execute('ALTER TABLE guard_incidents ADD COLUMN rule_revision INTEGER NOT NULL DEFAULT -1')
        if 'minimized' not in {r['name'] for r in self.db.execute('PRAGMA table_info(guard_incidents)')}:
            self.db.execute('ALTER TABLE guard_incidents ADD COLUMN minimized INTEGER')
        with self.db:
            for k,(_,n,w,*_) in RULES.items():
                self.db.execute('INSERT OR IGNORE INTO guard_rules(rule,enabled,threshold,window,changed_by,changed) VALUES(?,?,?, ?,NULL,?)',(k,0,n,w,int(self.clock())))
    def rules(self):
        return {r['rule']:dict(r) for r in self.db.execute('SELECT * FROM guard_rules')}
    def reset(self):
        self.windows.clear();self.joins.clear();self.raid_last=None
    def configure(self,key,enabled,n,w,actor):
        if key not in RULES:raise ValueError('Neznámé pravidlo.')
        _,_,_,lo,hi,wlo,whi=RULES[key]
        if not lo<=n<=hi or not wlo<=w<=whi:raise ValueError(f'Povolený limit {lo}–{hi}; okno {wlo}–{whi} s.')
        with self.db:
            self.db.execute('UPDATE guard_rules SET enabled=?,threshold=?,window=?,changed_by=?,changed=?,revision=revision+1 WHERE rule=?',
                (int(enabled),n,w,str(snowflake(actor)),int(self.clock()),key))
            if self.audit.ready():self.audit._record('updates','guard_rule_changed',object_id=key,actor=actor)
        self.reset()
    def domains(self):
        return [r[0] for r in self.db.execute('SELECT domain FROM guard_domains ORDER BY domain')]
    def domain_change(self,value,enabled,actor):
        host=domain(value)
        with self.db:
            if enabled:
                if host not in self.domains() and len(self.domains())>=MAX_DOMAINS:raise ValueError('Limit je 500 domén.')
                self.db.execute('INSERT OR IGNORE INTO guard_domains VALUES(?)',(host,))
            else:self.db.execute('DELETE FROM guard_domains WHERE domain=?',(host,))
            self.db.execute("UPDATE guard_rules SET revision=revision+1 WHERE rule='links'")
            if self.audit.ready():self.audit._record('updates','guard_domain_changed',object_id='links',actor=actor)
        self.reset()
        return host
    def link_message(self,uid,channel,message,roles,content):
        if not self.audit.ready() or self.excluded(roles,channel):return None
        rule=self.rules()['links']
        if not rule['enabled']:return None
        count=len(matches(content,self.domains()))
        if not count:return None
        # A message already represented by a link incident is not a new report,
        # even after a gateway reconnect or a later edit.
        if self.db.execute("SELECT 1 FROM guard_incidents WHERE rule='links' AND channel=? AND message=? LIMIT 1",(str(channel),str(message))).fetchone():return None
        now=self.monotonic();key=(uid,'links')
        q,last=self.windows.pop(key,(deque(maxlen=1),None))
        hit=last is None or now-last>=60
        self.windows[key]=(q,now if hit else last)
        if len(self.windows)>5000:self.windows.popitem(last=False)
        return self.signal('links',uid,channel,message,count,rule) if hit else None
    def reaction(self,key,mode,actor):
        if key not in ('flood','mentions') or mode not in ('signal','warning'):raise ValueError('Automatické varování je dostupné pouze pro zprávy.')
        with self.db:
            self.db.execute('UPDATE guard_rules SET reaction=?,changed_by=?,changed=?,revision=revision+1 WHERE rule=?',(mode,str(snowflake(actor)),int(self.clock()),key))
            if self.audit.ready():self.audit._record('updates','guard_reaction_changed',object_id=key,actor=actor)
    def automatic_warning(self,cid,bot_id,roles,channel):
        """One atomic local warning + incident link. Caller verifies fresh Discord access."""
        from moderation import text
        now=int(self.clock())
        with self.db:
            r=self.get(cid)
            if not self.audit.ready() or r['state']!='open' or r['rule'] not in ('flood','mentions') or r['subject'] in (None,str(bot_id)) or r['channel']!=str(channel):
                return None
            rule=self.rules()[r['rule']]
            if not rule['enabled'] or rule['reaction']!='warning' or r['rule_revision']!=rule['revision'] or r['threshold']!=rule['threshold'] or r['window']!=rule['window'] or self.excluded(roles,channel) or not 0<=now-r['created']<=30:
                return None
            # One automatic warning per person per 24 hours, across both rules.
            if self.db.execute("SELECT 1 FROM sanctions WHERE target=? AND actor=? AND kind='warning' AND created>? LIMIT 1",(r['subject'],str(bot_id),now-86400)).fetchone():return None
            if self.db.execute("SELECT 1 FROM sanctions WHERE target=? AND status IN ('executing','uncertain')",(r['subject'],)).fetchone():return None
            # Do not create a sanction if its audit receipt cannot be queued.
            # The entire transaction includes the warning, case link and audit.
            if not self.audit._record('incidents','guard_auto_warning',r['subject'],cid,bot_id,now):return None
            reason=text(f"Automatické varování Polygon Guard: {RULES[r['rule']][0]}, zjištěno {r['observed']} při limitu {r['threshold']}. Incident #{cid}. Pokud byl kontext vyhodnocen nesprávně, můžeš podat odvolání.")
            case=self.db.execute("INSERT INTO sanctions(target,actor,kind,minutes,reason,status,created,updated) VALUES(?,?,'warning',0,?,'applied',?,?)",(r['subject'],str(bot_id),reason,now,now)).lastrowid
            self.db.execute("INSERT INTO moderation_events(case_id,actor,event,created) VALUES(?,?,'warning_recorded',?)",(case,str(bot_id),now))
            self.db.execute("UPDATE guard_incidents SET state='linked',reviewer=?,case_id=?,resolved=? WHERE id=? AND state='open'",(str(bot_id),case,now,cid))
            return case
    def exemptions(self):
        return {(r['kind'],r['target']) for r in self.db.execute('SELECT * FROM guard_exemptions')}
    def exempt(self,kind,target,enabled,actor):
        if kind not in ('role','channel'):raise ValueError('Neplatná výjimka.')
        target=str(snowflake(target))
        with self.db:
            if enabled:
                if len(self.exemptions())>=100 and (kind,target) not in self.exemptions():raise ValueError('Limit výjimek je 100.')
                self.db.execute('INSERT OR IGNORE INTO guard_exemptions VALUES(?,?)',(kind,target))
            else:self.db.execute('DELETE FROM guard_exemptions WHERE kind=? AND target=?',(kind,target))
            self.db.execute('UPDATE guard_rules SET revision=revision+1')
            if self.audit.ready():self.audit._record('updates','guard_exemption_changed',target,kind,actor)
        self.reset()
    def excluded(self,roles,channel=None):
        ex=self.exemptions()
        return any(('role',str(r)) in ex for r in roles) or (channel is not None and ('channel',str(channel)) in ex)
    def signal(self,key,subject,channel,message,count,rule):
        if not self.audit.ready():return None
        now=int(self.clock())
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM guard_incidents WHERE state='open'").fetchone()[0]>=OPEN_LIMIT:
                self.db.execute("INSERT INTO audit_metrics VALUES('guard_dropped',1) ON CONFLICT(key) DO UPDATE SET value=value+1")
                return None
            cid=self.db.execute('INSERT INTO guard_incidents(rule,subject,channel,message,observed,threshold,window,created,rule_revision) VALUES(?,?,?,?,?,?,?,?,?)',
                (key,str(subject) if subject is not None else None,str(channel) if channel is not None else None,str(message) if message is not None else None,count,rule['threshold'],rule['window'],now,rule['revision'])).lastrowid
            self.audit._record('reports','guard_'+key,subject,cid,created=now)
            return cid
    def message(self,uid,channel,message,roles,mentions):
        if not self.audit.ready() or self.excluded(roles,channel):return []
        now=self.monotonic();result=[]
        rules=self.rules()
        for key in ('flood','mentions'):
            r=rules[key]
            if not r['enabled']:continue
            k=(uid,key)
            q,last=self.windows.pop(k,(deque(maxlen=50),None))
            while q and now-q[0]>r['window']:q.popleft()
            if key=='flood':q.append(now);count=len(q)
            else:count=mentions
            hit=count>=r['threshold'] and (last is None or now-last>=60)
            self.windows[k]=(q,now if hit else last)
            if len(self.windows)>5000:self.windows.popitem(last=False)
            if hit:
                cid=self.signal(key,uid,channel,message,count,r)
                if cid is not None:result.append(cid)
        return result
    def join(self,uid,roles):
        if not self.audit.ready() or self.excluded(roles):return None
        r=self.rules()['raid']
        if not r['enabled']:return None
        now=self.monotonic()
        while self.joins and now-self.joins[0][0]>r['window']:self.joins.popleft()
        if any(x[1]==uid for x in self.joins):return None
        self.joins.append((now,uid))
        if len(self.joins)>=r['threshold'] and (self.raid_last is None or now-self.raid_last>=max(60,r['window'])):
            self.raid_last=now
            return self.signal('raid',None,None,None,len(self.joins),r)
    def get(self,cid):
        r=self.db.execute('SELECT * FROM guard_incidents WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('Incident není dostupný.')
        return dict(r)
    def summary(self):
        counts={key:0 for key in INCIDENT_STATES}
        for row in self.db.execute('SELECT state,COUNT(*) n FROM guard_incidents GROUP BY state'):
            if row['state'] in counts:counts[row['state']]=row['n']
        dropped=self.db.execute("SELECT value FROM audit_metrics WHERE key='guard_dropped'").fetchone()
        return {'counts':counts,'open_limit':OPEN_LIMIT,'dropped':dropped[0] if dropped else 0}
    def list(self,page=1,state='open',rule=None,before=None,viewer=None,incident_id=None):
        # Page range covers the complete bounded open queue. Older history can
        # be reached via the exact ID cursor, without an unbounded page offset.
        if type(page) is not int or not 1<=page<=200 or state not in (*INCIDENT_STATES,'all') or (rule is not None and rule not in RULES):
            raise ValueError('Neplatný filtr nebo strana.')
        if before is not None and (type(before) is not int or before<=0):
            raise ValueError('Neplatné číslo předchozího incidentu.')
        if incident_id is not None and (type(incident_id) is not int or incident_id<=0):raise ValueError('Neplatné číslo incidentu.')
        clauses=[];params=[]
        if viewer is not None:clauses.append('(subject IS NULL OR subject<>?)');params.append(str(snowflake(viewer)))
        if incident_id is not None:clauses.append('id=?');params.append(incident_id)
        if state!='all':clauses.append('state=?');params.append(state)
        if rule is not None:clauses.append('rule=?');params.append(rule)
        if before is not None:clauses.append('id<?');params.append(before)
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        return [dict(r) for r in self.db.execute('SELECT * FROM guard_incidents'+where+' ORDER BY id DESC LIMIT ? OFFSET ?',params+[PAGE_SIZE,(page-1)*PAGE_SIZE])]
    def _minimization_where(self):
        # Containment is initialized separately. Refuse rather than assume that
        # its absence means no measures exist.
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='guard_containment'").fetchone():
            raise ValueError('Evidence opatření není dostupná.')
        return """id=? AND state='dismissed' AND case_id IS NULL
          AND minimized IS NULL AND resolved IS NOT NULL AND resolved>=created AND resolved<=?
          AND NOT EXISTS (SELECT 1 FROM guard_containment c WHERE c.incident=guard_incidents.id)
          AND NOT EXISTS (SELECT 1 FROM audit_outbox a WHERE a.object_id=CAST(guard_incidents.id AS TEXT)
            AND ((a.stream='reports' AND a.event IN ('guard_flood','guard_mentions','guard_raid','guard_links'))
              OR (a.stream='incidents' AND a.event='guard_dismissed')) AND a.retention_hold=1)"""
    def can_minimize(self,cid):
        return bool(self.db.execute('SELECT 1 FROM guard_incidents WHERE '+self._minimization_where(),
            (cid,int(self.clock())-MINIMIZE_AGE)).fetchone())
    def minimize(self,cid,actor):
        """Explicit local identifier minimization, not erasure of Discord copies."""
        actor=snowflake(actor)
        if not self.audit.ready():raise ValueError('Audit musí být aktivní.')
        now=int(self.clock())
        with self.db:
            changed=self.db.execute('UPDATE guard_incidents SET subject=NULL,channel=NULL,message=NULL,reviewer=NULL,minimized=? WHERE '+self._minimization_where(),
                (now,cid,now-MINIMIZE_AGE)).rowcount
            if changed!=1:raise ValueError('Incident nesplňuje podmínky minimalizace.')
            if not self.audit._record('incidents','guard_minimized',object_id=cid,actor=actor,created=now):
                raise ValueError('Auditní fronta je plná. Změna nebyla provedena.')
    def resolve(self,cid,reviewer,decision,case_id=None):
        if decision not in ('dismissed','confirmed','linked'):raise ValueError('Neplatné rozhodnutí.')
        with self.db:
            r=self.get(cid)
            if r['state']!='open' or r['subject']==str(reviewer):raise ValueError('Incident není dostupný k nezávislému posouzení.')
            if decision=='linked':
                c=self.db.execute('SELECT * FROM sanctions WHERE id=?',(case_id,)).fetchone()
                if not c or r['subject'] is None or c['target']!=r['subject'] or c['status']!='applied':raise ValueError('Případ musí být provedený zásah vůči stejnému členovi.')
                if self.db.execute("SELECT 1 FROM appeals WHERE case_id=? AND status='accepted'",(case_id,)).fetchone():raise ValueError('Nelze nově připojit zásah s uznaným odvoláním.')
            elif case_id is not None:raise ValueError('Číslo případu použij pouze při propojení.')
            self.db.execute('UPDATE guard_incidents SET state=?,reviewer=?,case_id=?,resolved=? WHERE id=?',(decision,str(reviewer),case_id,int(self.clock()),cid))
            if self.audit.ready():self.audit._record('incidents','guard_'+decision,r['subject'],cid,reviewer)
