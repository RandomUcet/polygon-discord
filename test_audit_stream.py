import tempfile,unittest,time
from pathlib import Path
from desk import Desk
from moderation import Moderation
from audit_stream import AuditStream,FloodGuard,STREAMS
A=100000000000000001
B=A+1
C=A+2
class AuditStreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db');self.now=int(time.time())
        self.s=AuditStream(self.m,self.d,lambda:self.now)
    def tearDown(self):
        self.m.db.close();self.d.db.close();self.tmp.cleanup()
    def test_inactive_no_capture(self):
        self.assertFalse(self.s.record('reports','flood_signal',A,B))
        self.assertEqual(self.s.due(),[])
    def test_projection_new_only_and_idempotent(self):
        self.m.create(A,B,'warning',0,'OLD SECRET')
        self.s.start()
        self.m.create(A,B,'warning',0,'NEW SECRET')
        self.s.project();self.s.project()
        rows=self.s.due()
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['stream'],'warnings')
        self.assertNotIn('SECRET',str(rows));self.assertEqual(rows[0]['actor'],str(B))
    def test_desk_projection_without_reason(self):
        self.s.start();self.d.save(A,'open',None,None);self.d.track(A,B,'support')
        self.s.project()
        rows=self.s.due()
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['stream'],'tickets')
        self.assertEqual(rows[0]['event'],'registered')
    def test_restart_uncertain(self):
        self.s.start();self.s.record('reports','flood_signal',A,B)
        r=self.s.due()[0];self.assertTrue(self.s.claim(r));self.assertFalse(self.s.claim(r))
        self.s.recover();self.assertEqual(self.s.due(),[]);self.assertEqual(self.s.counts()['uncertain'],1)
    def test_pause_resume_skips_paused_period(self):
        self.s.start();self.s.record('reports','flood_signal',A,B);self.s.pause()
        self.assertFalse(self.s.ready());self.assertFalse(self.s.record('reports','flood_signal',A,B))
        self.m.create(A,B,'warning',0,'Paused')
        self.s.start();self.s.project();self.assertEqual(self.s.due(),[])
        self.m.create(A,B,'warning',0,'New');self.s.project()
        self.assertEqual(len(self.s.due()),1)
    def test_expiry(self):
        self.s.start();self.s.record('reports','flood_signal',A,B);self.now+=86401
        self.assertEqual(self.s.due(),[]);self.assertEqual(self.s.counts()['expired'],1)
    def test_fair_stream_selection(self):
        self.s.start()
        for _ in range(50):self.s.record('messages','message_delete',A,B)
        self.s.record('warnings','warning_recorded',A,B)
        self.assertEqual({r['stream'] for r in self.s.due(2)},{'messages','warnings'})
    def test_bounded_queue(self):
        from unittest.mock import patch
        self.s.start()
        with patch('audit_stream.MAX_PENDING',2):
            for _ in range(3):self.s.record('messages','message_delete',A,B)
        self.assertEqual(self.s.counts()['pending'],2);self.assertEqual(self.s.counts()['dropped'],1)
    def test_guard_threshold_and_cooldown(self):
        clock=[0];g=FloodGuard(lambda:clock[0])
        self.assertEqual([g.observe(A) for _ in range(8)],[False]*7+[True])
        self.assertFalse(g.observe(A));self.assertFalse(g.observe(B))
        clock[0]=61
        self.assertEqual([g.observe(A) for _ in range(8)],[False]*7+[True])
    def test_guard_bounded(self):
        g=FloodGuard(capacity=2)
        for i in range(10):g.observe(i)
        self.assertEqual(len(g.members),2)
    def test_uncertain_audit_rows_and_reconcile(self):
        self.s.start()
        self.s.record('messages','message_delete',A,B)
        r=self.s.due(1)[0];self.s.claim(r);self.s.finish(r,'uncertain')
        self.assertEqual([x['id'] for x in self.s.uncertain_rows()],[r['id']])
        with self.assertRaises(ValueError):self.s.resolve_uncertain(r['id'],A,'pending')
        self.assertEqual(self.s.resolve_uncertain(r['id'],A,'sent'),'sent')
        self.assertEqual(self.s.uncertain_rows(),[])
        with self.assertRaises(ValueError):self.s.resolve_uncertain(r['id'],A,'expired')
