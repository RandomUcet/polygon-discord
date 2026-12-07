import tempfile,unittest
from pathlib import Path
from events import Events
from event_notifications import Notices
NOW=1800000000
A=100000000000000001
B=A+1
C=A+2
D=A+3
class NoticesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'events.db'
        self.e=Events(self.path);self.n=Notices(self.e)
    def tearDown(self):
        self.e.db.close();self.tmp.cleanup()
    def event(self,capacity=1,starts=NOW+1800):
        eid=self.e.create(A,'workshop','Linux','Program','Online',starts,starts+3600,capacity,now=NOW-1)['id']
        self.e.publish(eid,B,now=NOW-1);return eid
    def ready(self):
        eid=self.event();self.n.preference(C,True,NOW);self.e.join(eid,C,NOW);self.n.plan(NOW)
        return eid,self.n.due(NOW)[0]
    def test_default_no_consent(self):
        eid=self.event();self.e.join(eid,C,NOW);self.n.plan(NOW)
        self.assertEqual(self.n.due(NOW),[])
    def test_reminder_once(self):
        eid,r=self.ready();self.n.plan(NOW)
        self.assertEqual(len(self.n.due(NOW)),1)
        self.assertTrue(self.n.claim(r,NOW));self.assertFalse(self.n.claim(r,NOW))
        self.n.finish(r,'sent',NOW,A);self.n.plan(NOW+1)
        self.assertEqual(self.n.due(NOW+1),[])
        self.assertEqual(self.n.counts(),{'sent':1})
    def test_not_before_window(self):
        eid=self.event(starts=NOW+7200);self.n.preference(C,True,NOW);self.e.join(eid,C,NOW);self.n.plan(NOW)
        self.assertEqual(self.n.due(NOW),[])
        self.n.plan(NOW+3600);self.assertEqual(len(self.n.due(NOW+3600)),1)
    def test_promotion_atomically_enqueued(self):
        eid=self.event();self.n.preference(D,True,NOW)
        self.e.join(eid,C,NOW);self.e.join(eid,D,NOW);self.e.leave(eid,C,NOW+1)
        self.assertEqual(self.e.registration(eid,D),'confirmed')
        self.assertEqual(self.n.due(NOW+1)[0]['kind'],'promotion')
    def test_promotion_rollback(self):
        from unittest.mock import patch
        eid=self.event();self.n.preference(D,True,NOW)
        self.e.join(eid,C,NOW);self.e.join(eid,D,NOW)
        with patch('events.enqueue',side_effect=RuntimeError('test')):
            with self.assertRaises(RuntimeError):self.e.leave(eid,C,NOW+1)
        self.assertEqual(self.e.registration(eid,C),'confirmed')
        self.assertEqual(self.e.registration(eid,D),'waiting')
        self.assertEqual(self.n.counts(),{})
    def test_cancel_only_opted_in(self):
        eid=self.event();self.n.preference(D,True,NOW)
        self.e.join(eid,C,NOW);self.e.join(eid,D,NOW)
        self.e.close(eid,A,'cancelled','Důvod',now=NOW+1)
        rows=self.n.due(NOW+1)
        self.assertEqual([(r['member'],r['kind']) for r in rows],[(str(D),'cancelled')])
    def test_cancel_invalidates_reminder(self):
        eid,r=self.ready();self.e.close(eid,A,'cancelled','Důvod',now=NOW+1)
        self.assertFalse(self.n.claim(r,NOW+1))
        self.assertEqual(self.n.due(NOW+1)[0]['kind'],'cancelled')
    def test_revocation_and_reenable(self):
        eid,r=self.ready();self.n.preference(C,False,NOW);self.n.preference(C,True,NOW+1);self.n.plan(NOW+1)
        self.assertFalse(self.n.claim(r,NOW+1));self.assertEqual(self.n.due(NOW+1),[])
    def test_leave_invalidates_old_registration(self):
        eid,r=self.ready();self.e.leave(eid,C,NOW+1);self.e.join(eid,C,NOW+2)
        self.assertFalse(self.n.claim(r,NOW+2));self.n.plan(NOW+2)
        self.assertNotEqual(self.n.due(NOW+2)[0]['registration'],r['registration'])
    def test_expiry(self):
        eid,r=self.ready();self.n.plan(NOW+1800)
        self.assertEqual(self.n.counts(),{'skipped':1})
    def test_restart_no_duplicate(self):
        eid,r=self.ready();self.n.claim(r,NOW);self.e.db.close()
        self.e=Events(self.path);self.n=Notices(self.e)
        self.assertEqual(self.n.recover(NOW+1),1)
        self.assertEqual(self.n.counts(),{'uncertain':1});self.assertEqual(self.n.due(NOW+1),[])
    def test_backoff(self):
        eid,r=self.ready();self.n.defer(r,NOW)
        self.assertEqual(self.n.due(NOW+299),[])
        self.assertEqual(self.n.due(NOW+300)[0]['id'],r['id'])
    def test_rate_limit(self):
        self.n.preference(C,True,NOW)
        for _ in range(6):self.e.join(self.event(),C,NOW)
        self.n.plan(NOW)
        rows=self.n.due(NOW)
        self.assertEqual(sum(self.n.claim(r,NOW) for r in rows),5)
        self.assertEqual(self.n.due(NOW),[])
