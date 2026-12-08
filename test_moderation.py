import tempfile,unittest
from pathlib import Path
from moderation import Actor,Moderation,validate
class ModerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'m.sqlite3';self.m=Moderation(self.path)
        self.actor=Actor(1,(5,-1),True,False,False,True)
        self.target=Actor(2,(2,-2))
        self.bot=Actor(3,(9,-3),False,False,True,True)
    def tearDown(self):
        self.m.db.close();self.tmp.cleanup()
    def check(self,actor=None,target=None,bot=None,kind='timeout',minutes=10,active=False):
        validate(actor or self.actor,target or self.target,bot or self.bot,99,kind,minutes,active)
    def test_allowed(self):self.check();self.check(kind='warning',minutes=0)
    def test_actor_permission(self):
        for a in [Actor(1,(5,-1)),Actor(1,(5,-1),True),Actor(1,(5,-1),True,False,True,True)]:
            with self.assertRaises(ValueError):self.check(actor=a)
    def test_protected_targets(self):
        for t in [Actor(99,(1,-99)),Actor(1,(1,-1)),Actor(3,(1,-3)),Actor(2,(1,-2),True),Actor(2,(1,-2),False,True),Actor(2,(1,-2),False,False,True)]:
            with self.assertRaises(ValueError):self.check(target=t)
    def test_hierarchy(self):
        with self.assertRaises(ValueError):self.check(target=Actor(2,(6,-2)))
        with self.assertRaises(ValueError):self.check(bot=Actor(3,(1,-3),False,False,True,True))
    def test_timeout_rules(self):
        for mins in [0,1441]:
            with self.assertRaises(ValueError):self.check(minutes=mins)
        with self.assertRaises(ValueError):self.check(active=True)
        with self.assertRaises(ValueError):self.check(bot=Actor(3,(9,-3),bot=True))
    def test_warning(self):
        r=self.m.create(2,1,'warning',0,'Pravidlo 1')
        self.assertEqual(r['status'],'applied')
        self.assertEqual(self.m.listing(target=2)[0]['id'],r['id'])
        self.assertEqual(self.m.listing(target=3),[])
    def test_pending_timeout_recovery(self):
        r=self.m.create(2,1,'timeout',10,'Pravidlo')
        self.assertEqual(self.m.listing(target=2),[])
        self.m.db.close();self.m=Moderation(self.path)
        self.assertEqual(self.m.recover(),1)
        self.assertEqual(self.m.get(r['id'])['status'],'uncertain')
        self.assertEqual(self.m.recover(),0)
    def test_duplicate_blocked(self):
        r=self.m.create(2,1,'timeout',10,'Pravidlo')
        self.m.finish(r['id'],False)
        with self.assertRaises(ValueError):self.m.create(2,4,'timeout',10,'Pravidlo')
        self.m.reconcile(r['id'],99,False,'Audit ověřen')
        self.assertEqual(self.m.create(2,4,'timeout',10,'Pravidlo')['status'],'executing')
    def test_confirmed_timeout(self):
        r=self.m.create(2,1,'timeout',10,'Pravidlo')
        self.assertEqual(self.m.finish(r['id'],True)['status'],'applied')
        with self.assertRaises(ValueError):self.m.finish(r['id'],True)
    def test_appeal_owner_and_review(self):
        r=self.m.create(2,1,'warning',0,'Pravidlo');cid=r['id']
        with self.assertRaises(ValueError):self.m.appeal(cid,3,'Nesouhlas')
        self.m.appeal(cid,2,'Nesouhlas')
        with self.assertRaises(ValueError):self.m.appeal(cid,2,'Znovu')
        for reviewer in [1,2]:
            with self.assertRaises(ValueError):self.m.decide(cid,reviewer,True,'Důvod')
        self.m.decide(cid,4,True,'Oprava')
        self.assertEqual(self.m.get_appeal(cid)['status'],'accepted')
        self.assertEqual(self.m.get(cid)['status'],'applied')
        self.assertEqual(self.m.listing(queue='appeals'),[])
    def test_no_appeal_on_uncertain(self):
        r=self.m.create(2,1,'timeout',1,'Pravidlo');self.m.finish(r['id'],False)
        with self.assertRaises(ValueError):self.m.appeal(r['id'],2,'Nesouhlas')
    def test_reason_required(self):
        with self.assertRaises(ValueError):self.m.create(2,1,'warning',0,'')
    def test_audit_and_reconcile(self):
        r=self.m.create(2,1,'timeout',5,'Pravidlo');cid=r['id'];self.m.finish(cid,False)
        self.m.reconcile(cid,99,True,'Audit zkontrolován')
        self.assertEqual([x['event'] for x in self.m.history(cid)],['manual_verified','timeout_uncertain','timeout_requested'])
        with self.assertRaises(ValueError):self.m.reconcile(cid,99,False,'znovu')

    def accepted(self,kind='warning'):
        r=self.m.create(2,1,kind,0 if kind=='warning' else 5,'Pravidlo')
        if kind=='timeout':self.m.finish(r['id'],True)
        self.m.appeal(r['id'],2,'Nesouhlas');self.m.decide(r['id'],4,True,'Oprava')
        return r['id']
    def test_remedy_queue_and_durable_warning_invalidation(self):
        cid=self.accepted()
        self.assertEqual([r['id'] for r in self.m.listing(queue='remedies')],[cid])
        for actor in (1,2):
            with self.assertRaises(ValueError):self.m.complete_remedy(cid,actor,'warning_invalidated','Náprava')
        self.m.complete_remedy(cid,4,'warning_invalidated','Náprava')
        self.assertEqual(self.m.listing(queue='remedies'),[])
        self.m.db.close();self.m=Moderation(self.path)
        self.assertEqual(self.m.remedy(cid)['outcome'],'warning_invalidated')
        self.assertEqual(self.m.get(cid)['status'],'applied')
        self.assertEqual(self.m.history(cid)[0]['event'],'remedy_warning_invalidated')
        with self.assertRaises(ValueError):self.m.complete_remedy(cid,4,'warning_invalidated','Znovu')
    def test_remedy_requires_accepted_and_matching_kind(self):
        cid=self.m.create(2,1,'warning',0,'Test')['id']
        with self.assertRaises(ValueError):self.m.complete_remedy(cid,4,'warning_invalidated','Oprava')
        self.m.appeal(cid,2,'Nesouhlas');self.m.decide(cid,4,False,'Zamítnuto')
        with self.assertRaises(ValueError):self.m.complete_remedy(cid,4,'warning_invalidated','Oprava')
        cid=self.accepted('timeout')
        with self.assertRaises(ValueError):self.m.complete_remedy(cid,4,'warning_invalidated','Oprava')
        self.m.complete_remedy(cid,4,'timeout_inactive','Ověřeno')
        self.assertEqual(self.m.remedy(cid)['outcome'],'timeout_inactive')

    def test_safety_ticket_link_independent_and_durable(self):
        cid=self.m.create(2,1,'warning',0,'Test')['id']
        for actor in (2,20):
            with self.assertRaises(ValueError):self.m.ticket_link(cid,300,actor,20)
        self.m.ticket_link(cid,300,4,20)
        self.assertEqual(self.m.linked_ticket_count(cid),1)
        self.assertEqual(self.m.ticket_links(300),[cid])
        self.assertIsNone(self.m.history(cid)[0]['note'])
        with self.assertRaises(ValueError):self.m.ticket_link(cid,300,4,20)
        self.m.db.close();self.m=Moderation(self.path)
        self.assertEqual(self.m.ticket_links(300),[cid])
        self.m.ticket_link(cid,300,4,20,True)
        self.assertEqual(self.m.linked_ticket_count(cid),0)
        self.assertEqual(self.m.history(cid)[0]['event'],'safety_ticket_unlinked')
    def test_safety_ticket_link_rejects_pending_and_bounds(self):
        cid=self.m.create(2,1,'timeout',5,'Test')['id']
        with self.assertRaises(ValueError):self.m.ticket_link(cid,300,4,20)
        self.m.finish(cid,True)
        for ticket in range(300,320):self.m.ticket_link(cid,ticket,4,20)
        with self.assertRaises(ValueError):self.m.ticket_link(cid,320,4,20)
    def test_member_history_lookup_excludes_self(self):
        c1=self.m.create(2,1,'warning',0,'První')['id']
        c2=self.m.create(2,4,'timeout',10,'Druhý')['id']
        self.assertEqual([r['id'] for r in self.m.member_history(2,4)],[c2,c1])
        self.assertEqual([r['id'] for r in self.m.member_history(2,4,before=c2)],[c1])
        with self.assertRaises(ValueError):self.m.member_history(2,2)

    def test_scoped_queue_and_cursor_match_workload(self):
        own=self.m.create(4,1,'warning',0,'Test')['id']
        authored=self.m.create(2,4,'warning',0,'Test')['id']
        independent=self.m.create(3,1,'warning',0,'Test')['id']
        for cid,uid in ((own,4),(authored,2),(independent,3)):self.m.appeal(cid,uid,'Test')
        self.assertEqual([r['id'] for r in self.m.listing(queue='appeals',viewer=4)],[independent])
        self.assertEqual(self.m.listing(queue='appeals',viewer=4,case_id=authored),[])
        self.assertEqual([r['id'] for r in self.m.listing(queue='all',viewer=4,before=independent)],[authored])
        self.assertEqual([r['id'] for r in self.m.listing(target=4)],[own])
        self.assertEqual(self.m.listing(queue='all',viewer=4,case_id=own),[])
        self.m.decide(independent,4,True,'Oprava')
        self.assertEqual(self.m.listing(queue='appeals',viewer=4,case_id=independent),[])
        self.assertEqual([r['id'] for r in self.m.listing(queue='remedies',viewer=4)],[independent])
    def test_executing_visible_but_own_uncertain_not_reconciled(self):
        cid=self.m.create(2,1,'timeout',5,'Test')['id']
        self.assertEqual([r['id'] for r in self.m.listing(queue='uncertain',viewer=4)],[cid])
        self.m.finish(cid,False)
        with self.assertRaises(ValueError):self.m.reconcile(cid,2,True,'Vlastní')
        self.assertEqual(self.m.get(cid)['status'],'uncertain')
        for kwargs in ({'before':0},{'case_id':-1},{'page':True}):
            with self.assertRaises(ValueError):self.m.listing(queue='all',**kwargs)
