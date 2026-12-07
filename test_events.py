import tempfile,unittest
from pathlib import Path
from events import Events,parse_time
class EventsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'events.sqlite3';self.e=Events(self.path)
    def tearDown(self):
        self.e.db.close();self.tmp.cleanup()
    def create(self,cap=2):
        return self.e.create(1,'workshop','Linux','Program','Online',2000,3000,cap,now=1000)['id']
    def opened(self,cap=2):
        eid=self.create(cap);self.e.publish(eid,2,now=1000);return eid
    def test_timezone(self):
        self.assertEqual(parse_time('2027-01-15T17:00+01:00'),parse_time('2027-01-15T16:00+00:00'))
        with self.assertRaises(ValueError):parse_time('2027-01-15T17:00')
    def test_draft_private(self):
        eid=self.create()
        self.assertEqual(self.e.listing('public',3,now=1000),[])
        with self.assertRaises(ValueError):self.e.join(eid,3,now=1000)
    def test_self_approval(self):
        with self.assertRaises(ValueError):self.e.publish(self.create(),1,now=1000)
    def test_past_approval(self):
        with self.assertRaises(ValueError):self.e.publish(self.create(),2,now=2000)
    def test_capacity_fifo(self):
        eid=self.opened()
        for uid,status in [(3,'confirmed'),(4,'confirmed'),(5,'waiting'),(6,'waiting')]:
            self.assertEqual(self.e.join(eid,uid,now=1000),status)
        self.e.leave(eid,3,now=1000)
        self.assertEqual(self.e.registration(eid,5),'confirmed')
        self.assertEqual(self.e.registration(eid,6),'waiting')
        self.assertEqual(self.e.counts(eid),{'confirmed':2,'waiting':1})
    def test_idempotent_join_leave(self):
        eid=self.opened(1)
        self.e.join(eid,3,now=1000);self.e.join(eid,3,now=1000)
        self.assertEqual(self.e.counts(eid)['confirmed'],1)
        self.assertTrue(self.e.leave(eid,3,now=1000))
        self.assertFalse(self.e.leave(eid,3,now=1000))
    def test_waiter_leave_does_not_promote(self):
        eid=self.opened(1)
        for uid in (3,4,5):self.e.join(eid,uid,now=1000)
        self.e.leave(eid,4,now=1000)
        self.assertEqual(self.e.registration(eid,5),'waiting')
    def test_registration_closed_at_start(self):
        eid=self.opened();self.e.join(eid,3,now=1000)
        for action in (self.e.join,self.e.leave):
            with self.assertRaises(ValueError):action(eid,3,now=2000)
    def test_cancel_and_finish(self):
        eid=self.opened()
        with self.assertRaises(ValueError):self.e.close(eid,3,'cancelled','Důvod',now=1000)
        with self.assertRaises(ValueError):self.e.close(eid,1,'finished','Důvod',now=2000)
        self.e.close(eid,1,'finished','Hotovo',now=3000)
        self.assertEqual(self.e.get(eid)['status'],'finished')
    def test_cancel_blocks_registration(self):
        eid=self.opened();self.e.join(eid,3,now=1000)
        self.e.close(eid,99,'cancelled','Zrušeno',True,now=1000)
        with self.assertRaises(ValueError):self.e.join(eid,4,now=1000)
        self.assertEqual(self.e.listing('mine',3)[0]['status'],'cancelled')
    def test_persistence(self):
        eid=self.opened();self.e.join(eid,3,now=1000);self.e.db.close();self.e=Events(self.path)
        self.assertEqual(self.e.registration(eid,3),'confirmed')
    def test_validation(self):
        for cap in (0,251):
            with self.assertRaises(ValueError):self.create(cap)
