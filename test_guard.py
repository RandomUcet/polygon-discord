import tempfile,unittest,time
from pathlib import Path
from desk import Desk
from moderation import Moderation
from audit_stream import AuditStream
from guard import Guard
A=100000000000000001
B=A+1
C=A+2
CH=A+3
M=A+4
class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db')
        self.now=int(time.time());self.mono=0
        self.a=AuditStream(self.m,self.d,lambda:self.now);self.a.start()
        self.g=Guard(self.a,lambda:self.now,lambda:self.mono)
    def tearDown(self):
        self.m.db.close();self.d.db.close();self.tmp.cleanup()
    def configure(self,key,n=3,w=8):
        self.g.configure(key,True,n,w,B)
    def hit(self):
        self.configure('mentions',3,1)
        return self.g.message(A,CH,M,[],3)[0]
    def test_default_off(self):
        self.assertFalse(any(x['enabled'] for x in self.g.rules().values()))
        self.assertEqual(self.g.message(A,CH,M,[],100),[])
    def test_flood_and_cooldown(self):
        self.configure('flood')
        self.assertEqual(self.g.message(A,CH,M,[],0),[])
        self.assertEqual(self.g.message(A,CH,M+1,[],0),[])
        ids=self.g.message(A,CH,M+2,[],0);self.assertEqual(len(ids),1)
        self.assertEqual(self.g.get(ids[0])['observed'],3)
        self.assertEqual(self.g.message(A,CH,M+3,[],0),[])
        self.mono=61
        for _ in range(2):self.assertEqual(self.g.message(A,CH,M,[],0),[])
        self.assertEqual(len(self.g.message(A,CH,M,[],0)),1)
    def test_window_expires(self):
        self.configure('flood')
        self.g.message(A,CH,M,[],0);self.g.message(A,CH,M+1,[],0)
        self.mono=9;self.assertEqual(self.g.message(A,CH,M+2,[],0),[])
    def test_role_and_channel_exemptions(self):
        self.configure('mentions',3,1)
        self.g.exempt('role',C,True,B)
        self.assertEqual(self.g.message(A,CH,M,[C],20),[])
        self.g.exempt('channel',CH,True,B)
        self.assertEqual(self.g.message(A,CH,M,[],20),[])
        self.g.exempt('channel',CH,False,B)
        self.assertEqual(len(self.g.message(A,CH,M,[],20)),1)
    def test_raid_distinct_and_aggregate(self):
        self.configure('raid',3,60)
        self.assertIsNone(self.g.join(A,[]));self.assertIsNone(self.g.join(A,[]))
        self.assertIsNone(self.g.join(B,[]));cid=self.g.join(C,[])
        row=self.g.get(cid);self.assertEqual(row['observed'],3)
        self.assertIsNone(row['subject']);self.assertIsNone(row['message'])
    def test_inactive_no_signal(self):
        self.configure('mentions',3,1);self.a.pause()
        self.assertEqual(self.g.message(A,CH,M,[],20),[])
    def test_invalid_limits(self):
        for k,n,w in [('flood',2,8),('mentions',3,2),('raid',3,2)]:
            with self.assertRaises(ValueError):self.configure(k,n,w)
    def test_independent_review(self):
        cid=self.hit()
        with self.assertRaises(ValueError):self.g.resolve(cid,A,'confirmed')
        self.g.resolve(cid,B,'dismissed')
        self.assertEqual(self.g.get(cid)['state'],'dismissed')
        with self.assertRaises(ValueError):self.g.resolve(cid,C,'confirmed')
    def test_link_same_member_applied_only(self):
        cid=self.hit()
        other=self.m.create(C,B,'warning',0,'Other')
        pending=self.m.create(A,B,'timeout',5,'Pending')
        for case in (other,pending):
            with self.assertRaises(ValueError):self.g.resolve(cid,B,'linked',case['id'])
        self.m.finish(pending['id'],True)
        self.g.resolve(cid,B,'linked',pending['id'])
        self.assertEqual(self.g.get(cid)['case_id'],pending['id'])
    def test_config_persistent(self):
        self.configure('mentions',3,1);self.g.exempt('role',C,True,B)
        other=Guard(self.a)
        self.assertTrue(other.rules()['mentions']['enabled'])
        self.assertIn(('role',str(C)),other.exemptions())
    def test_bounded_incident_queue(self):
        from unittest.mock import patch
        self.configure('mentions',3,1)
        with patch('guard.OPEN_LIMIT',1):
            self.g.message(A,CH,M,[],3);self.g.message(C,CH,M,[],3)
        self.assertEqual(len(self.g.list()),1)
    def test_audit_streams(self):
        cid=self.hit();self.g.resolve(cid,B,'confirmed')
        rows=self.a.due()
        self.assertEqual({r['stream'] for r in rows},{'updates','reports','incidents'})
        self.assertTrue(any(r['object_id']==str(cid) and r['stream']=='incidents' for r in rows))

    def test_auto_warning_default_off_then_opt_in(self):
        cid=self.hit()
        self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
        self.g.reaction('mentions','warning',B)
        self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
        self.mono=61;cid=self.g.message(A,CH,M+1,[],3)[0]
        case=self.g.automatic_warning(cid,C,[],CH)
        self.assertEqual(self.m.get(case)['kind'],'warning')
        self.assertEqual(self.g.get(cid)['case_id'],case)
        self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
        self.m.appeal(case,A,'Nesouhlasím')
        self.m.decide(case,B,True,'Kontext ověřen')
        self.assertEqual(self.m.get_appeal(case)['status'],'accepted')
    def test_auto_warning_rate_limit(self):
        self.g.reaction('mentions','warning',B);cid=self.hit()
        self.assertIsNotNone(self.g.automatic_warning(cid,C,[],CH))
        self.mono=61;self.now+=61
        cid2=self.g.message(A,CH,M+1,[],3)[0]
        self.assertIsNone(self.g.automatic_warning(cid2,C,[],CH))
        self.assertEqual(self.g.get(cid2)['state'],'open')
    def test_auto_warning_stale_or_exempt(self):
        self.g.reaction('mentions','warning',B);cid=self.hit()
        self.g.exempt('role',B,True,C)
        self.assertIsNone(self.g.automatic_warning(cid,C,[B],CH))
        self.now+=31
        self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
    def test_auto_warning_pending_case(self):
        self.g.reaction('mentions','warning',B);cid=self.hit()
        self.m.create(A,B,'timeout',5,'Pending')
        self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
    def test_raid_reaction_rejected(self):
        with self.assertRaises(ValueError):self.g.reaction('raid','warning',B)

    def aged_dismissed(self):
        from guard_containment import Containment
        Containment(self.g)
        cid=self.hit();self.g.resolve(cid,B,'dismissed')
        self.now+=90*86400
        return cid
    def test_minimize_exact_boundary_and_preserve_outcome(self):
        cid=self.aged_dismissed()
        self.now-=1;self.assertFalse(self.g.can_minimize(cid))
        self.now+=1;self.assertTrue(self.g.can_minimize(cid))
        self.g.minimize(cid,C)
        r=self.g.get(cid)
        self.assertEqual((r['subject'],r['channel'],r['message'],r['reviewer']),(None,None,None,None))
        self.assertEqual((r['state'],r['observed'],r['minimized']),('dismissed',3,self.now))
        self.assertFalse(self.g.can_minimize(cid))
        self.assertEqual(self.g.db.execute("SELECT COUNT(*) FROM audit_outbox WHERE event='guard_minimized' AND subject IS NULL").fetchone()[0],1)
        self.assertEqual(self.g.db.execute("SELECT COUNT(*) FROM audit_outbox WHERE event='guard_dismissed'").fetchone()[0],1)
    def test_minimize_protects_audit_hold_and_containment(self):
        cid=self.aged_dismissed()
        with self.g.db:self.g.db.execute("UPDATE audit_outbox SET retention_hold=1 WHERE event='guard_dismissed'")
        self.assertFalse(self.g.can_minimize(cid))
        with self.assertRaises(ValueError):self.g.minimize(cid,C)
        with self.g.db:
            self.g.db.execute("UPDATE audit_outbox SET retention_hold=0")
            self.g.db.execute("INSERT INTO guard_containment(incident,channel,owner,before_delay,after_delay,state,created,changed) VALUES(?,?,?,0,10,'restored',?,?)",(cid,str(CH),str(B),self.now,self.now))
        self.assertFalse(self.g.can_minimize(cid))
        self.assertEqual(self.g.get(cid)['subject'],str(A))
    def test_minimize_never_touches_confirmed_linked_or_open(self):
        from guard_containment import Containment
        Containment(self.g)
        a=self.hit();self.g.resolve(a,B,'confirmed')
        self.mono=61;b=self.g.message(A,CH,M,[],3)[0]
        case=self.m.create(A,B,'warning',0,'Keep')
        self.g.resolve(b,B,'linked',case['id'])
        self.mono=122;c=self.g.message(A,CH,M,[],3)[0]
        self.now+=100*86400
        for cid in (a,b,c):
            self.assertFalse(self.g.can_minimize(cid))
            with self.assertRaises(ValueError):self.g.minimize(cid,C)
        self.assertEqual(self.m.get(case['id'])['target'],str(A))
    def test_minimize_audit_failure_rolls_back(self):
        from unittest.mock import patch
        cid=self.aged_dismissed()
        with patch('audit_stream.MAX_PENDING',0):
            with self.assertRaises(ValueError):self.g.minimize(cid,C)
        self.assertEqual(self.g.get(cid)['subject'],str(A))
        self.assertIsNone(self.g.get(cid)['minimized'])
        self.a.pause()
        with self.assertRaises(ValueError):self.g.minimize(cid,C)
    def test_minimize_requires_containment_schema(self):
        cid=self.hit();self.g.resolve(cid,B,'dismissed');self.now+=100*86400
        with self.assertRaises(ValueError):self.g.can_minimize(cid)

    def test_full_audit_queue_never_creates_warning(self):
        from unittest.mock import patch
        self.g.reaction('mentions','warning',B);cid=self.hit()
        with patch('audit_stream.MAX_PENDING',0):
            self.assertIsNone(self.g.automatic_warning(cid,C,[],CH))
        self.assertEqual(self.g.get(cid)['state'],'open')
        self.assertEqual(self.m.listing(queue='all'),[])
    def test_warning_audit_rolled_back_if_case_insert_fails(self):
        import sqlite3
        self.g.reaction('mentions','warning',B);cid=self.hit()
        with self.g.db:self.g.db.execute("CREATE TRIGGER fail_warning BEFORE INSERT ON sanctions BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.g.automatic_warning(cid,C,[],CH)
        self.assertEqual(self.g.get(cid)['state'],'open')
        self.assertFalse(any(r['event']=='guard_auto_warning' for r in self.a.due()))

    def test_incident_history_filters_and_cursor(self):
        first=self.hit();self.g.resolve(first,B,'dismissed')
        self.mono=61;second=self.g.message(A,CH,M+1,[],3)[0]
        self.g.resolve(second,B,'confirmed')
        self.mono=122;third=self.g.message(A,CH,M+2,[],3)[0]
        self.assertEqual([r['id'] for r in self.g.list()],[third])
        self.assertEqual([r['id'] for r in self.g.list(state='all',rule='mentions')],[third,second,first])
        self.assertEqual([r['id'] for r in self.g.list(state='all',before=third)],[second,first])
        self.assertEqual([r['id'] for r in self.g.list(state='dismissed')],[first])
        self.assertEqual(self.g.list(state='all',rule='flood'),[])
        self.assertEqual(self.g.summary()['counts'],{'open':1,'dismissed':1,'confirmed':1,'linked':0,'false_positive':0})
    def test_open_queue_full_page_range_and_invalid_filters(self):
        r=self.g.rules()['mentions']
        with self.g.db:
            self.g.db.executemany("INSERT INTO guard_incidents(rule,observed,threshold,window,created,rule_revision) VALUES('mentions',3,3,1,?,?)",[(self.now,r['revision'])]*2000)
        self.assertEqual(len(self.g.list(200)),10)
        self.assertEqual(self.g.summary()['counts']['open'],2000)
        self.assertIsNone(self.g.signal('mentions',A,CH,M,3,r))
        self.assertEqual(self.g.summary()['dropped'],1)
        for kwargs in ({'page':201},{'state':'unknown'},{'rule':'unknown'},{'before':0}):
            with self.assertRaises(ValueError):self.g.list(**kwargs)

    def test_scoped_list_excludes_own_and_keeps_aggregate_raid(self):
        cid=self.hit()
        self.configure('raid',3,60)
        self.g.join(A,[]);self.g.join(B,[]);raid=self.g.join(C,[])
        self.assertEqual([r['id'] for r in self.g.list(viewer=A)],[raid])
        self.assertEqual(self.g.list(viewer=A,incident_id=cid),[])
        self.assertEqual([r['id'] for r in self.g.list(viewer=B,incident_id=cid)],[cid])
    def test_new_link_denied_after_accepted_appeal(self):
        cid=self.hit();case=self.m.create(A,B,'warning',0,'Test')['id']
        self.m.appeal(case,A,'Nesouhlas');self.m.decide(case,C,True,'Oprava')
        with self.assertRaises(ValueError):self.g.resolve(cid,B,'linked',case)
        self.assertEqual(self.g.get(cid)['state'],'open')
    def test_duplicate_spam_hashes_without_persisting_content(self):
        self.g.configure('spam',True,3,30,B)
        self.assertIsNone(self.g.spam_message(A,CH,M,[],'SECRET duplicate payload'))
        self.assertIsNone(self.g.spam_message(A,CH,M+1,[],'secret   DUPLICATE payload'))
        cid=self.g.spam_message(A,CH,M+2,[],'secret duplicate payload')
        self.assertIsNotNone(cid)
        row=self.g.get(cid)
        self.assertEqual((row['rule'],row['observed']),('spam',3))
        self.assertNotIn('SECRET',str(row))
    def test_false_positive_retracts_auto_warning_atomically(self):
        self.g.reaction('mentions','warning',B);cid=self.hit()
        case=self.g.automatic_warning(cid,C,[],CH)
        self.assertIsNotNone(case)
        with self.assertRaises(ValueError):self.g.retract_false_positive(cid,A,'Sám sobě')
        inv=self.g.retract_false_positive(cid,B,'Běžná diskuse v kontextu')
        self.assertEqual(inv,case)
        self.assertEqual(self.g.get(cid)['state'],'false_positive')
        self.assertEqual(self.m.remedy(case)['outcome'],'warning_invalidated')
        self.assertEqual(self.m.history(case)[0]['event'],'false_positive_retracted')
    def test_invite_tracker_exact_attribution_and_ambiguity(self):
        from types import SimpleNamespace
        from guard import InviteTracker
        tr=InviteTracker()
        inv1=SimpleNamespace(code='abc',uses=2,inviter=SimpleNamespace(id=B),channel=SimpleNamespace(id=CH))
        inv2=SimpleNamespace(code='def',uses=5,inviter=SimpleNamespace(id=C),channel=SimpleNamespace(id=CH))
        tr.seed([inv1,inv2])
        inv1_after=SimpleNamespace(code='abc',uses=3,inviter=SimpleNamespace(id=B),channel=SimpleNamespace(id=CH))
        self.assertEqual(tr.attribute([inv1_after,inv2]),{'status':'attributed','inviter':B,'channel':CH})
        both1=SimpleNamespace(code='abc',uses=4,inviter=SimpleNamespace(id=B),channel=SimpleNamespace(id=CH))
        both2=SimpleNamespace(code='def',uses=6,inviter=SimpleNamespace(id=C),channel=SimpleNamespace(id=CH))
        self.assertEqual(tr.attribute([both1,both2]),{'status':'ambiguous'})
    def test_raid_metadata_records_new_accounts_and_inviter(self):
        import json
        self.configure('raid',3,60)
        attr={'status':'attributed','inviter':B,'channel':CH}
        self.g.join(A,[],account_age_days=2,invite_attr=attr)
        self.g.join(B,[],account_age_days=1,invite_attr=attr)
        cid=self.g.join(C,[],account_age_days=30,invite_attr=attr)
        meta=json.loads(self.g.get(cid)['meta'])
        self.assertEqual(meta,{'new_accounts':2,'attributed_inviter':str(B)})
