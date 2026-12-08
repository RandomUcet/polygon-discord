"""Read-only derived metrics; no extra tracking or storage."""
from datetime import datetime,timezone
from core import snowflake

def period(year,month=0,now=None):
    now=now or datetime.now(timezone.utc)
    if not 2000<=year<=now.year or not 0<=month<=12:raise ValueError('Neplatné období.')
    start=datetime(year,month or 1,1,tzinfo=timezone.utc)
    if start>now:raise ValueError('Období ještě nezačalo.')
    end=datetime(year+1,1,1,tzinfo=timezone.utc) if month in (0,12) else datetime(year,month+1,1,tzinfo=timezone.utc)
    return int(start.timestamp()),min(int(end.timestamp()),int(now.timestamp())+1)

class Intelligence:
    def __init__(self,desk,articles,knowledge,culture,events,challenges,voice,moderation=None):
        self.moderation=moderation
        self.desk,self.articles,self.knowledge,self.culture,self.events,self.challenges,self.voice=desk,articles,knowledge,culture,events,challenges,voice
    @staticmethod
    def scalar(store,sql,args=()):
        return store.db.execute(sql,args).fetchone()[0]
    def personal(self,member,start,end):
        uid=str(snowflake(member));args=(uid,start,end)
        q=self.scalar
        return {
            'solutions':q(self.challenges,"SELECT COUNT(*) FROM attempts WHERE member=? AND status='accepted' AND reviewed>=? AND reviewed<?",args),
            'resources':q(self.knowledge,"SELECT COUNT(*) FROM knowledge WHERE author=? AND status='published' AND updated>=? AND updated<?",args),
            'articles':q(self.articles,"SELECT COUNT(*) FROM articles WHERE author=? AND status='published' AND created>=? AND created<?",args),
            'ideas':q(self.culture,"SELECT COUNT(*) FROM proposals WHERE author=? AND status='implemented' AND updated>=? AND updated<?",args),
            'registrations':q(self.events,"SELECT COUNT(*) FROM event_regs r JOIN events e ON e.id=r.event WHERE r.member=? AND r.status='confirmed' AND e.status='finished' AND e.starts>=? AND e.starts<?",args),
        }
    def achievements(self,member):
        counts=self.personal(member,0,2**62)
        # Derived, private, reversible recognition. Never grants roles or access.
        rules=(('first','První výzva','solutions',1),('practice','Praktik','solutions',5),('expertise','Vytrvalost','solutions',15),
               ('knowledge','Sdílím znalosti','resources',1),('library','Tvůrce znalostí','resources',5),
               ('editor','Redakční přínos','articles',1),('builder','Nápad v praxi','ideas',1))
        return [{'key':key,'label':label,'value':counts[metric],'target':target,'earned':counts[metric]>=target} for key,label,metric,target in rules]
    def aggregate(self,start,end):
        q=self.scalar;args=(start,end)
        # Each metric uses a named timestamp and current persisted state, not an immutable historical snapshot.
        return {
            'registered_cases':q(self.desk,'SELECT COUNT(*) FROM desk_cases WHERE created>=? AND created<?',args),
            'closed_actions':q(self.desk,"SELECT COUNT(*) FROM desk_events WHERE action='closed' AND created>=? AND created<?",args),
            'articles_created_published':q(self.articles,"SELECT COUNT(*) FROM articles WHERE status='published' AND created>=? AND created<?",args),
            'resources_approved_retained':q(self.knowledge,"SELECT COUNT(*) FROM knowledge WHERE status='published' AND updated>=? AND updated<?",args),
            'implemented_ideas_retained':q(self.culture,"SELECT COUNT(*) FROM proposals WHERE status='implemented' AND updated>=? AND updated<?",args),
            'accepted_solutions':q(self.challenges,"SELECT COUNT(*) FROM attempts WHERE status='accepted' AND reviewed>=? AND reviewed<?",args),
            'finished_events_started':q(self.events,"SELECT COUNT(*) FROM events WHERE status='finished' AND starts>=? AND starts<?",args),
            'confirmed_registrations_finished':q(self.events,"SELECT COUNT(*) FROM event_regs r JOIN events e ON e.id=r.event WHERE r.status='confirmed' AND e.status='finished' AND e.starts>=? AND e.starts<?",args),
        }
    def operations(self):
        q=self.scalar
        return {
            'desk_open':q(self.desk,"SELECT COUNT(*) FROM desk_cases WHERE phase='open'"),
            'desk_uncertain':q(self.desk,"SELECT COUNT(*) FROM desk_cases WHERE phase IN ('closing','reopening')"),
            'editorial_pending':q(self.articles,"SELECT COUNT(*) FROM articles WHERE status='pending'"),
            'editorial_blocked':q(self.articles,"SELECT COUNT(*) FROM articles WHERE status='blocked'"),
            'knowledge_pending':q(self.knowledge,"SELECT COUNT(*) FROM knowledge WHERE status='pending'"),
            'ideas_pending':q(self.culture,"SELECT COUNT(*) FROM proposals WHERE status='pending'"),
            'event_drafts':q(self.events,"SELECT COUNT(*) FROM events WHERE status='draft'"),
            'solutions_pending':q(self.challenges,"SELECT COUNT(*) FROM attempts WHERE status='pending'"),
            'voice_reservations':q(self.voice,"SELECT COUNT(*) FROM voice_rooms WHERE channel IS NULL"),
        }

    def moderation_backlog(self,viewer=None):
        """Counts only; no case links, reporter identifiers or message content."""
        if self.moderation is None:raise ValueError('Moderátorská evidence není dostupná.')
        q=self.scalar;m=self.moderation
        # A moderator does not count their own cases or appeals they cannot
        # independently adjudicate. The owner overview is global.
        subject='' if viewer is None else ' AND s.target<>?'
        independent='' if viewer is None else ' AND s.target<>? AND s.actor<>?'
        args=() if viewer is None else (str(snowflake(viewer)),)
        own_guard='' if viewer is None else ' AND (subject IS NULL OR subject<>?)'
        return {
            'incidents':q(m,"SELECT COUNT(*) FROM guard_incidents WHERE state='open'"+own_guard,args),
            'uncertain':q(m,"SELECT COUNT(*) FROM sanctions s WHERE s.status IN ('executing','uncertain')"+subject,args),
            'appeals':q(m,"SELECT COUNT(*) FROM appeals a JOIN sanctions s ON s.id=a.case_id WHERE a.status='pending'"+independent,args*2),
            'remedies':q(m,"SELECT COUNT(*) FROM appeals a JOIN sanctions s ON s.id=a.case_id LEFT JOIN moderation_remedies r ON r.case_id=s.id WHERE a.status='accepted' AND s.status='applied' AND r.case_id IS NULL"+independent,args*2),
        }
    def operations_detail(self):
        """Owner-only caller. Existing digest contract stays unchanged."""
        base=self.operations();q=self.scalar;m=self.moderation
        moderation=self.moderation_backlog()
        return {
            'desk':{'open':base['desk_open'],'acl':base['desk_uncertain'],
                'moves':q(self.desk,'SELECT COUNT(*) FROM desk_archive WHERE pending IS NOT NULL'),
                'consent':q(self.desk,'SELECT COUNT(*) FROM desk_routing WHERE revoking=1')},
            'moderation':moderation,
            'content':{'editorial':base['editorial_pending'],'blocked':base['editorial_blocked'],
                'knowledge':base['knowledge_pending'],'ideas':base['ideas_pending']},
            'learning':{'events':base['event_drafts'],'solutions':base['solutions_pending'],
                'opportunities':q(self.events,"SELECT COUNT(*) FROM opportunities WHERE status='pending' AND deadline>?",(int(datetime.now(timezone.utc).timestamp()),)),
                'lab_requests':q(self.challenges,"SELECT COUNT(*) FROM lab_requests WHERE status='pending'")},
            'operations':{'voice':base['voice_reservations'],
                'voice_pending':q(self.voice,'SELECT COUNT(*) FROM voice_pending'),
                'containment':q(m,"SELECT COUNT(*) FROM guard_containment WHERE state IN ('applying','active','restoring','uncertain_apply','uncertain_restore')"),
                'audit_pending':q(m,"SELECT COUNT(*) FROM audit_outbox WHERE state IN ('pending','sending')"),
                'audit_uncertain':q(m,"SELECT COUNT(*) FROM audit_outbox WHERE state='uncertain'")},
        }
