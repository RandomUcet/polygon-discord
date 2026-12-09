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

    def test_all_eight_real_databases_roundtrip(self):
        from editorial import Editorial
        from knowledge import Knowledge
        from moderation import Moderation
        from culture import Culture
        from voice import VoiceRooms
        from events import Events
        from challenges import Challenges
        from observatory import Observatory
        from recovery import DATABASES
        stores=[Editorial(self.data/'editorial.sqlite3'),Knowledge(self.data/'knowledge.sqlite3'),
            Moderation(self.data/'moderation.sqlite3'),Culture(self.data/'culture.sqlite3'),
            VoiceRooms(self.data/'voice.sqlite3'),Events(self.data/'events.sqlite3'),
            Challenges(self.data/'challenges.sqlite3')]
        Observatory(stores[0])
        room=stores[4].reserve(G+800)
        for store in stores:store.db.close()
        m=self.backup();self.assertEqual(m['missing_databases'],[])
        restore(self.snap,G,self.out)
        self.assertEqual({p.name for p in (self.out/'runtime').glob('*.sqlite3')},set(DATABASES))
        r=VoiceRooms(self.out/'runtime'/'voice.sqlite3')
        self.assertEqual(r.by_owner(G+800)['key'],room['key']);r.db.close()
        self.assertEqual(verify(self.snap,G),m)
    def test_corrupted_database_with_recomputed_hash(self):
        from recovery import digest
        self.backup()
        p=self.snap/'runtime'/'cases.sqlite3';p.write_bytes(b'Not a database')
        manifest=self.snap/'manifest.json';m=json.loads(manifest.read_text())
        m['files']['runtime/cases.sqlite3']=digest(p);manifest.write_text(json.dumps(m))
        with self.assertRaises((ValueError,sqlite3.DatabaseError)):verify(self.snap,G)
    def test_wal_sidecars_not_copied(self):
        p=self.data/'cases.sqlite3';db=sqlite3.connect(p)
        db.execute('PRAGMA journal_mode=WAL');db.execute("UPDATE cases SET status='waiting'");db.commit()
        try:
            self.backup()
            self.assertFalse(any(x.name.endswith(('-wal','-shm','-journal')) for x in self.snap.rglob('*')))
            self.assertEqual(verify(self.snap,G)['missing_databases'],sorted(['editorial.sqlite3','knowledge.sqlite3','moderation.sqlite3','culture.sqlite3','voice.sqlite3','events.sqlite3','challenges.sqlite3']))
        finally:db.close()

    def test_inventory_legacy_missing_and_no_private_values(self):
        from recovery import inventory,inventory_report
        m=self.backup()
        r=inventory(self.snap,G)
        self.assertFalse(r['deletion_authorized'])
        self.assertTrue(r['read_only'])
        self.assertEqual(r['databases']['cases.sqlite3']['tables']['cases']['rows'],1)
        self.assertEqual(r['databases']['cases.sqlite3']['tables']['desk_cases']['status'],'missing')
        self.assertEqual(r['databases']['moderation.sqlite3']['status'],'missing')
        self.assertNotIn(str(G+500),str(r))
        self.assertNotIn(str(G+600),str(r))
        p=self.root/'inventory.json';self.assertEqual(inventory_report(self.snap,G,p),r)
        self.assertEqual(json.loads(p.read_text()),r)
        self.assertEqual(verify(self.snap,G),m)
        with self.assertRaises(ValueError):inventory_report(self.snap,G,p)
        with self.assertRaises(ValueError):inventory_report(self.snap,G,self.snap/'inventory.json')
    def test_inventory_age_buckets_and_held_records(self):
        import time
        from recovery import inventory
        from moderation import Moderation
        from audit_stream import AuditStream
        d=Desk(self.data/'cases.sqlite3');d.track(G+400,G+700,'support')
        mod=Moderation(self.data/'moderation.sqlite3');a=AuditStream(mod,d);a.start()
        now=int(time.time())
        for days in (1,45,120,400):
            case=mod.create(G+days,1,'warning',0,'SECRET_NOTE')
            with mod.db:mod.db.execute('UPDATE sanctions SET updated=? WHERE id=?',(now-days*86400,case['id']))
        case=mod.create(G+999,1,'warning',0,'SECRET_NOTE')
        with mod.db:mod.db.execute('UPDATE sanctions SET updated=? WHERE id=?',(now+86400,case['id']))
        d.note_hold(G+400,1,True)
        a.record('tickets','closed',object_id=G+400)
        with mod.db:mod.db.execute('UPDATE audit_outbox SET retention_hold=1')
        with mod.db:mod.db.execute('CREATE TABLE private_unknown (secret TEXT)')
        mod.db.close();d.db.close()
        m=self.backup();r=inventory(self.snap,G)
        report=r['databases']['moderation.sqlite3']
        self.assertEqual(report['tables']['sanctions']['age_counts'],{'under_30_days':1,'30_to_89_days':1,'90_to_364_days':1,'365_days_or_more':1,'unknown_or_future':1})
        self.assertEqual(report['protection_counts']['audit_holds'],1)
        self.assertEqual(r['databases']['cases.sqlite3']['protection_counts']['local_note_holds'],1)
        self.assertEqual(report['unclassified_table_count'],1)
        self.assertNotIn('private_unknown',str(r));self.assertNotIn('SECRET_NOTE',str(r))
        self.assertEqual(verify(self.snap,G),m)
    def test_inventory_rejects_wrong_guild_or_corrupted_snapshot(self):
        from recovery import inventory
        self.backup()
        with self.assertRaises(ValueError):inventory(self.snap,G+1)
        (self.snap/'runtime'/'state.json').write_text('{}')
        with self.assertRaises(ValueError):inventory(self.snap,G)
    def test_inventory_matches_all_initialized_stores_with_zero_unclassified(self):
        from recovery import inventory,DATABASES
        from editorial import Editorial
        from observatory import Observatory
        from spark import SparkStore
        from knowledge import Knowledge
        from moderation import Moderation
        from audit_stream import AuditStream
        from audit_retention import Retention
        from guard import Guard
        from guard_containment import Containment
        from verification_service import VerificationStore
        from culture import Culture
        from digests import Digests
        from recognition import Recognition
        from voice import VoiceRooms
        from events import Events
        from event_notifications import Notices
        from opportunities import Opportunities
        from challenges import Challenges
        from learning import Learning
        d=Desk(self.data/'cases.sqlite3')
        ed=Editorial(self.data/'editorial.sqlite3');Observatory(ed);SparkStore(ed)
        kn=Knowledge(self.data/'knowledge.sqlite3')
        mod=Moderation(self.data/'moderation.sqlite3')
        AuditStream(mod,d);Retention(mod);Guard(mod);Containment(mod);VerificationStore(mod)
        cu=Culture(self.data/'culture.sqlite3');Digests(cu);Recognition(cu)
        vo=VoiceRooms(self.data/'voice.sqlite3')
        from identity import IdentityStore
        ev=Events(self.data/'events.sqlite3');Notices(ev);Opportunities(ev);IdentityStore(ev.db,G)
        ch=Challenges(self.data/'challenges.sqlite3');Learning(ch)
        for s in (d,ed,kn,mod,cu,vo,ev,ch):s.db.close()
        self.backup()
        r=inventory(self.snap,G)
        for name in DATABASES:
            with self.subTest(db=name):
                entry=r['databases'][name]
                self.assertEqual(entry['status'],'present')
                self.assertEqual(entry['unclassified_table_count'],0)
                missing=[t for t,info in entry['tables'].items() if info['status']!='present']
                self.assertEqual(missing,[])
