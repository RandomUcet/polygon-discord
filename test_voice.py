import tempfile,unittest
from pathlib import Path
from voice import VoiceRooms,room_name,CAPACITY
class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'voice.sqlite3';self.v=VoiceRooms(self.path)
    def tearDown(self):
        self.v.db.close();self.tmp.cleanup()
    def room(self,uid=1,cid=100):
        r=self.v.reserve(uid);return self.v.attach(r['key'],cid)
    def test_reserve_before_attach(self):
        r=self.v.reserve(1);self.assertIsNone(r['channel'])
        with self.assertRaises(ValueError):self.v.reserve(1)
        self.assertEqual(self.v.attach(r['key'],100)['channel'],'100')
    def test_capacity_includes_pending(self):
        for i in range(CAPACITY):self.v.reserve(i)
        with self.assertRaises(ValueError):self.v.reserve(999)
    def test_restart_pending(self):
        r=self.v.reserve(1);self.v.db.close();self.v=VoiceRooms(self.path)
        self.assertEqual(self.v.by_owner(1)['key'],r['key'])
        with self.assertRaises(ValueError):self.v.reserve(1)
    def test_empty_grace(self):
        r=self.room();key=r['key']
        self.assertFalse(self.v.observe(key,False,100))
        self.assertFalse(self.v.observe(key,False,219))
        self.assertTrue(self.v.observe(key,False,220))
    def test_occupied_resets_grace(self):
        key=self.room()['key'];self.v.observe(key,False,100)
        self.assertFalse(self.v.observe(key,True,300))
        self.assertFalse(self.v.observe(key,False,301))
    def test_restart_resets_grace(self):
        key=self.room()['key'];self.v.observe(key,False,100);self.v.reset_observations()
        self.assertFalse(self.v.observe(key,False,400))
    def test_pending_never_eligible_for_cleanup(self):
        key=self.v.reserve(1)['key']
        self.assertFalse(self.v.observe(key,False,100))
        self.assertFalse(self.v.observe(key,False,500))
    def test_transfer(self):
        key=self.room()['key']
        with self.assertRaises(ValueError):self.v.transfer(key,2,3)
        self.v.transfer(key,1,3)
        self.assertIsNone(self.v.by_owner(1));self.assertEqual(self.v.by_owner(3)['key'],key)
    def test_transfer_to_existing_owner_denied(self):
        key=self.room()['key'];self.v.reserve(2)
        with self.assertRaises(ValueError):self.v.transfer(key,1,2)
    def test_name(self):
        self.assertEqual(room_name('Linux lab'),'「🎙」 Linux lab')
        for s in ['ab','a'*66,'test @everyone','test\0']:
            with self.assertRaises(ValueError):room_name(s)
    def test_forget_releases_capacity(self):
        key=self.room()['key'];self.v.forget(key)
        self.assertIsNone(self.v.by_channel(100));self.v.reserve(1)
