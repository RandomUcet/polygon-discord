import json,sqlite3,tempfile,unittest
from pathlib import Path
from core import ROLE_KEYS,CHANNEL_KEYS
from recovery import backup,verify,restore
from runtime_lock import exclusive_runtime
from experience import Cases
from desk import Desk
G=100000000000000000
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.data=self.root/'data';self.data.mkdir()
        self.inst=self.root/'installer';(self.inst/'state').mkdir(parents=True)
        self.roles={k:str(G+i+1) for i,k in enumerate(sorted(ROLE_KEYS))}
        self.channels={k:str(G+100+i) for i,k in enumerate(sorted(CHANNEL_KEYS))}
        (self.inst/'state'/f'{G}.json').write_text(json.dumps(self.roles))
        (self.inst/'state'/f'{G}-server.json').write_text(json.dumps({'channels':self.channels,'messages':{'welcome':str(G+300)}}))
        (self.data/'state.json').write_text(json.dumps({'guild':G,'objects':{'panel_message':G+300}}))
        c=Cases(self.data/'cases.sqlite3');c.save(G+400,'active',G+500,G+600);c.db.close()
        self.snap=self.root/'snapshot';self.out=self.root/'restored'
    def tearDown(self):self.tmp.cleanup()
    def backup(self):return backup(self.data,self.inst,G,self.snap)
    def test_roundtrip_legacy_migration(self):
        m=self.backup();self.assertEqual(len(m['missing_databases']),7)
        self.assertEqual(verify(self.snap,G),m)
        restore(self.snap,G,self.out)
        d=Desk(self.out/'runtime'/'cases.sqlite3')
        self.assertEqual(d.get(G+400)['intro'],str(G+600))
        self.assertEqual(d.get(G+400)['assignee'],str(G+500))
        d.track(G+400,G+700,'support');d.db.close()
        self.assertEqual(verify(self.snap,G),m)
        self.assertEqual(json.loads((self.out/'installer'/'state'/f'{G}.json').read_text()),self.roles)
    def test_running_bot_rejected(self):
        with exclusive_runtime(self.data):
            with self.assertRaises(RuntimeError):self.backup()
        self.assertFalse(self.snap.exists())
    def test_no_overwrite(self):
        self.backup()
        with self.assertRaises(ValueError):self.backup()
        self.out.mkdir()
        with self.assertRaises(ValueError):restore(self.snap,G,self.out)
    def test_corruption(self):
        self.backup()
        (self.snap/'runtime'/'state.json').write_text('{}')
        with self.assertRaises(ValueError):restore(self.snap,G,self.out)
        self.assertFalse(self.out.exists())
    def test_wrong_guild(self):
        self.backup()
        with self.assertRaises(ValueError):verify(self.snap,G+1)
    def test_no_unrecognized_database(self):
        (self.data/'future.sqlite3').touch()
        with self.assertRaises(ValueError):self.backup()
        self.assertFalse(self.snap.exists())
    def test_no_secrets(self):
        (self.data/'.env').write_text('DISCORD_TOKEN=not-a-real-token')
        self.backup()
        self.assertFalse(any(p.name=='.env' for p in self.snap.rglob('*')))
    def test_unexpected_installer_fields(self):
        p=self.inst/'state'/f'{G}-server.json'
        m=json.loads(p.read_text());m['token']='not-a-real-token';p.write_text(json.dumps(m))
        with self.assertRaises(ValueError):self.backup()
    def test_no_symlink(self):
        self.backup()
        try:(self.snap/'extra').symlink_to(self.data/'state.json')
        except OSError:self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):verify(self.snap,G)
    def test_traversal_manifest(self):
        self.backup();p=self.snap/'manifest.json';m=json.loads(p.read_text())
        m['files']['../secret']={'sha256':'x','size':1};p.write_text(json.dumps(m))
        with self.assertRaises(ValueError):verify(self.snap,G)
    def test_wal_consistent(self):
        p=self.data/'cases.sqlite3';db=sqlite3.connect(p)
        db.execute('PRAGMA journal_mode=WAL')
        db.execute("UPDATE cases SET status='waiting'");db.commit()
        try:self.backup()
        finally:db.close()
        c=Cases(self.snap/'runtime'/'cases.sqlite3')
        self.assertEqual(c.get(G+400)['status'],'waiting');c.db.close()
    def test_wrong_schema_rejected(self):
        p=self.data/'events.sqlite3';db=sqlite3.connect(p);db.execute('CREATE TABLE unrelated(id)');db.close()
        with self.assertRaises(ValueError):self.backup()
        self.assertFalse(self.snap.exists())
