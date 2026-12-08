"""Local configurable moderation signals and durable human-reviewed incidents."""
import hashlib,json,time
from collections import OrderedDict,deque
from core import snowflake
from guard_links import domain,matches,classify_links,MAX_DOMAINS

RULES={
 'flood':('Zahlcení zprávami',8,8,3,30,2,60),
 'spam':('Opakované zprávy',3,30,2,20,5,120),
 'mentions':('Hromadné zmínky',6,1,3,50,1,1),
 'raid':('Nárazový příchod členů',8,60,3,50,10,300),
 'links':('Rizikové domény',1,1,1,1,1,1),
 'invites':('Discord pozvánky',1,1,1,1,1,1),
}
OPEN_LIMIT=2000
INCIDENT_STATES={'open':'Čeká na posouzení','dismissed':'Nepotvrzeno','confirmed':'Potvrzeno bez sankce','linked':'Propojený případ','false_positive':'Falešně pozitivní'}
REACTION_LABELS={'signal':'Pouze signál','warning':'Evidované varování'}
PAGE_SIZE=10
MINIMIZE_AGE=90*86400

class InviteTracker:
    """Bounded in-memory guild invite delta tracker. Never stores invite URLs or guesses attribution."""
    def __init__(self,capacity=500):
        self.capacity=capacity
        self.invites={}
        self.ready=False
    def seed(self,items):
        self.invites={}
        for inv in list(items)[:self.capacity]:
            code=getattr(inv,'code',None)
            uses=getattr(inv,'uses',None)
            if not isinstance(code,str) or type(uses) is not int or uses<0:continue
            inviter=getattr(getattr(inv,'inviter',None),'id',None)
            channel=getattr(getattr(inv,'channel',None),'id',None)
            self.invites[code]=(uses,inviter,channel)
        self.ready=True
    def created(self,inv):
        code=getattr(inv,'code',None);uses=getattr(inv,'uses',0)
        if not isinstance(code,str) or len(self.invites)>=self.capacity:return
        inviter=getattr(getattr(inv,'inviter',None),'id',None)
        channel=getattr(getattr(inv,'channel',None),'id',None)
        self.invites[code]=(uses if type(uses) is int and uses>=0 else 0,inviter,channel)
    def deleted(self,inv):
        code=getattr(inv,'code',None)
        if isinstance(code,str):self.invites.pop(code,None)
    def reset(self):
        self.invites.clear();self.ready=False
    def attribute(self,current_items):
        """Compare fresh guild invites against cached uses; attribute ONLY on exact single +1 delta."""
        if not self.ready:
            self.seed(current_items)
            return {'status':'unavailable'}
        fresh={};deltas=[]
        for inv in list(current_items)[:self.capacity]:
            code=getattr(inv,'code',None);uses=getattr(inv,'uses',None)
            if not isinstance(code,str) or type(uses) is not int or uses<0:continue
            inviter=getattr(getattr(inv,'inviter',None),'id',None)
            channel=getattr(getattr(inv,'channel',None),'id',None)
            fresh[code]=(uses,inviter,channel)
            prev=self.invites.get(code)
            if prev is not None and uses>prev[0]:
                deltas.append((uses-prev[0],inviter,channel))
        self.invites=fresh
        if len(deltas)==1 and deltas[0][0]==1:
            return {'status':'attributed','inviter':deltas[0][1],'channel':deltas[0][2]}
        if deltas:
            return {'status':'ambiguous'}
        return {'status':'unknown'}

class Guard:
    def __init__(self,audit,clock=time.time,monotonic=time.monotonic):
        self.audit=audit;self.db=audit.db;self.clock=clock;self.monotonic=monotonic
        self.windows=OrderedDict();self.joins=deque(maxlen=50);self.raid_last=None
        self.spam_windows=OrderedDict()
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
        rule_cols={r['name'] for r in self.db.execute('PRAGMA table_info(guard_rules)')}
        if 'reaction' not in rule_cols:
            self.db.execute("ALTER TABLE guard_rules ADD COLUMN reaction TEXT NOT NULL DEFAULT 'signal'")
        if 'revision' not in rule_cols:
            self.db.execute('ALTER TABLE guard_rules ADD COLUMN revision INTEGER NOT NULL DEFAULT 0')
        inc_cols={r['name'] for r in self.db.execute('PRAGMA table_info(guard_incidents)')}
        if 'rule_revision' not in inc_cols:
            self.db.execute('ALTER TABLE guard_incidents ADD COLUMN rule_revision INTEGER NOT NULL DEFAULT -1')
        if 'minimized' not in inc_cols:
            self.db.execute('ALTER TABLE guard_incidents ADD COLUMN minimized INTEGER')
        if 'meta' not in inc_cols:
            self.db.execute('ALTER TABLE guard_incidents ADD COLUMN meta TEXT')
        with self.db:
            for k,(_,n,w,*_) in RULES.items():
                self.db.execute('INSERT OR IGNORE INTO guard_rules(rule,enabled,threshold,window,changed_by,changed) VALUES(?,?,?, ?,NULL,?)',(k,0,n,w,int(self.clock())))
    def rules(self):
        return {r['rule']:dict(r) for r in self.db.execute('SELECT * FROM guard_rules')}
    def reset(self):
        self.windows.clear();self.spam_windows.clear();self.joins.clear();self.raid_last=None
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
        info=classify_links(content,self.domains(),include_bare_blocked=False,check_suspicious=True)
        count=len(info['blocked'])
        if not count:return None
        # A message already represented by a link incident is not a new report,
        # even after a gateway reconnect or a later edit.
        if self.db.execute("SELECT 1 FROM guard_incidents WHERE rule='links' AND channel=? AND message=? LIMIT 1",(str(channel),str(message))).fetchone():return None
        now=self.monotonic();key=(uid,'links')
        q,last=self.windows.pop(key,(deque(maxlen=1),None))
        hit=last is None or now-last>=60
        self.windows[key]=(q,now if hit else last)
        if len(self.windows)>5000:self.windows.popitem(last=False)
        meta={'flags':sorted(info['suspicious'])} if info['suspicious'] else None
        return self.signal('links',uid,channel,message,count,rule,meta=meta) if hit else None
    def invite_message(self,uid,channel,message,roles,content):
        """Signal on external/unauthorized Discord invite links when explicitly enabled."""
        if not self.audit.ready() or self.excluded(roles,channel):return None
        rule=self.rules()['invites']
        if not rule['enabled']:return None
        info=classify_links(content,(),check_invites=True)
        count=info['invites']
        if not count:return None
        if self.db.execute("SELECT 1 FROM guard_incidents WHERE rule='invites' AND channel=? AND message=? LIMIT 1",(str(channel),str(message))).fetchone():return None
        now=self.monotonic();key=(uid,'invites')
        q,last=self.windows.pop(key,(deque(maxlen=1),None))
        hit=last is None or now-last>=60
        self.windows[key]=(q,now if hit else last)
        if len(self.windows)>5000:self.windows.popitem(last=False)
        return self.signal('invites',uid,channel,message,count,rule) if hit else None
    def spam_message(self,uid,channel,message,roles,content):
        """Duplicate-message spam detection using in-memory SHA-256 hash only; never persists text."""
        if not self.audit.ready() or self.excluded(roles,channel):return None
        rule=self.rules()['spam']
        if not rule['enabled'] or not isinstance(content,str):return None
        normalized=' '.join(content.lower().split())
        if len(normalized)<6:return None
        digest=hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:16]
        now=self.monotonic();key=(uid,digest)
        q,last=self.spam_windows.pop(key,(deque(maxlen=25),None))
        while q and now-q[0]>rule['window']:q.popleft()
        q.append(now)
        hit=len(q)>=rule['threshold'] and (last is None or now-last>=60)
        self.spam_windows[key]=(q,now if hit else last)
        if len(self.spam_windows)>5000:self.spam_windows.popitem(last=False)
        return self.signal('spam',uid,channel,message,len(q),rule) if hit else None
    def reaction(self,key,mode,actor):
        if key not in ('flood','mentions','spam') or mode not in ('signal','warning'):raise ValueError('Automatické varování je dostupné pouze pro zprávy.')
        with self.db:
            self.db.execute('UPDATE guard_rules SET reaction=?,changed_by=?,changed=?,revision=revision+1 WHERE rule=?',(mode,str(snowflake(actor)),int(self.clock()),key))
            if self.audit.ready():self.audit._record('updates','guard_reaction_changed',object_id=key,actor=actor)
    def automatic_warning(self,cid,bot_id,roles,channel):
        """One atomic local warning + incident link. Caller verifies fresh Discord access."""
        from moderation import text
        now=int(self.clock())
        with self.db:
            r=self.get(cid)
            if not self.audit.ready() or r['state']!='open' or r['rule'] not in ('flood','mentions','spam') or r['subject'] in (None,str(bot_id)) or r['channel']!=str(channel):
                return None
            rule=self.rules()[r['rule']]
            if not rule['enabled'] or rule['reaction']!='warning' or r['rule_revision']!=rule['revision'] or r['threshold']!=rule['threshold'] or r['window']!=rule['window'] or self.excluded(roles,channel) or not 0<=now-r['created']<=30:
                return None
            # One automatic warning per person per 24 hours, across all message rules.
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
    def retract_false_positive(self,cid,reviewer,note):
        """Independent moderator marks incident as false positive and invalidates any linked warning."""
        from moderation import text
        note=text(note,500);reviewer_s=str(snowflake(reviewer));now=int(self.clock())
        with self.db:
            r=self.get(cid)
            if r['state'] not in ('open','linked') or r['subject']==reviewer_s:
                raise ValueError('Falešně pozitivní označení vyžaduje otevřený nebo propojený incident jiného člena.')
            invalidated_case=None
            if r['case_id'] is not None:
                c=self.db.execute('SELECT * FROM sanctions WHERE id=?',(r['case_id'],)).fetchone()
                if not c or c['kind']!='warning' or c['status']!='applied':
                    raise ValueError('Přímo lze zrušit pouze propojené evidované varování. U timeoutu použij odvolání a nápravu.')
                if c['actor']==reviewer_s:
                    raise ValueError('Vlastní zásah musí jako falešně pozitivní zneplatnit jiný moderátor.')
                if self.db.execute('SELECT 1 FROM moderation_remedies WHERE case_id=?',(c['id'],)).fetchone():
                    raise ValueError('Propojený případ už má dokončenou nápravu.')
                self.db.execute("INSERT INTO moderation_remedies(case_id,actor,outcome,note,created) VALUES(?,?,'warning_invalidated',?,?)",
                    (c['id'],reviewer_s,f'Falešně pozitivní incident #{cid}: {note}'[:500],now))
                self.db.execute("INSERT INTO moderation_events(case_id,actor,event,note,created) VALUES(?,?,'false_positive_retracted',?,?)",
                    (c['id'],reviewer_s,note,now))
                invalidated_case=c['id']
            self.db.execute("UPDATE guard_incidents SET state='false_positive',reviewer=?,resolved=? WHERE id=?",(reviewer_s,now,cid))
            if self.audit.ready():self.audit._record('incidents','guard_false_positive',r['subject'],cid,reviewer,now)
        return invalidated_case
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
    def signal(self,key,subject,channel,message,count,rule,meta=None):
        if not self.audit.ready():return None
        now=int(self.clock())
        meta_json=json.dumps(meta,ensure_ascii=False,separators=(',',':'))[:500] if meta else None
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM guard_incidents WHERE state='open'").fetchone()[0]>=OPEN_LIMIT:
                self.db.execute("INSERT INTO audit_metrics VALUES('guard_dropped',1) ON CONFLICT(key) DO UPDATE SET value=value+1")
                return None
            cid=self.db.execute('INSERT INTO guard_incidents(rule,subject,channel,message,observed,threshold,window,created,rule_revision,meta) VALUES(?,?,?,?,?,?,?,?,?,?)',
                (key,str(subject) if subject is not None else None,str(channel) if channel is not None else None,str(message) if message is not None else None,count,rule['threshold'],rule['window'],now,rule['revision'],meta_json)).lastrowid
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
    def join(self,uid,roles,*,account_age_days=None,invite_attr=None):
        if not self.audit.ready() or self.excluded(roles):return None
        r=self.rules()['raid']
        if not r['enabled']:return None
        now=self.monotonic()
        while self.joins and now-self.joins[0][0]>r['window']:self.joins.popleft()
        if any(x[1]==uid for x in self.joins):return None
        is_new=account_age_days is not None and account_age_days<7
        self.joins.append((now,uid,is_new,invite_attr))
        if len(self.joins)>=r['threshold'] and (self.raid_last is None or now-self.raid_last>=max(60,r['window'])):
            self.raid_last=now
            new_accounts=sum(1 for x in self.joins if x[2])
            inviters={x[3]['inviter'] for x in self.joins if isinstance(x[3],dict) and x[3].get('status')=='attributed' and x[3].get('inviter')}
            meta={}
            if new_accounts:meta['new_accounts']=new_accounts
            if len(inviters)==1:meta['attributed_inviter']=str(next(iter(inviters)))
            elif len(inviters)>1:meta['attributed_inviter']='multiple'
            return self.signal('raid',None,None,None,len(self.joins),r,meta=meta or None)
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
        return """id=? AND state IN ('dismissed','false_positive') AND case_id IS NULL
          AND minimized IS NULL AND resolved IS NOT NULL AND resolved>=created AND resolved<=?
          AND NOT EXISTS (SELECT 1 FROM guard_containment c WHERE c.incident=guard_incidents.id)
          AND NOT EXISTS (SELECT 1 FROM audit_outbox a WHERE a.object_id=CAST(guard_incidents.id AS TEXT)
            AND ((a.stream='reports' AND a.event IN ('guard_flood','guard_spam','guard_mentions','guard_raid','guard_links','guard_invites'))
              OR (a.stream='incidents' AND a.event IN ('guard_dismissed','guard_false_positive'))) AND a.retention_hold=1)"""
    def can_minimize(self,cid):
        return bool(self.db.execute('SELECT 1 FROM guard_incidents WHERE '+self._minimization_where(),
            (cid,int(self.clock())-MINIMIZE_AGE)).fetchone())
    def minimize(self,cid,actor):
        """Explicit local identifier minimization, not erasure of Discord copies."""
        actor=snowflake(actor)
        if not self.audit.ready():raise ValueError('Audit musí být aktivní.')
        now=int(self.clock())
        with self.db:
            changed=self.db.execute('UPDATE guard_incidents SET subject=NULL,channel=NULL,message=NULL,reviewer=NULL,meta=NULL,minimized=? WHERE '+self._minimization_where(),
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
