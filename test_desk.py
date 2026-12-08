import tempfile,unittest
from pathlib import Path
from desk import Desk
from experience import Cases
class DeskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'cases.sqlite3'
        old=Cases(self.path);old.save(1,'active',10,42);old.db.close()
        self.d=Desk(self.path);self.d.track(1,20,'support')
    def tearDown(self):
        self.d.db.close();self.tmp.cleanup()
    def test_legacy_migration(self):
        self.assertEqual(self.d.get(1),{'status':'active','assignee':'10','intro':'42'})
        self.assertEqual(self.d.meta(1)['owner'],'20')
        self.d.track(1,20,'support');self.assertEqual(len(self.d.history(1)),1)
    def test_reject_untracked_and_identity_drift(self):
        with self.assertRaises(ValueError):self.d.track(2,20,'support')
        with self.assertRaises(ValueError):self.d.track(1,21,'support')
        with self.assertRaises(ValueError):self.d.track(1,20,'safety')
    def test_triage_authorization(self):
        with self.assertRaises(ValueError):self.d.triage(1,30,'high','Důvod')
        self.d.triage(1,10,'high','Důvod')
        self.assertEqual(self.d.meta(1)['priority'],'high')
    def test_transfer(self):
        with self.assertRaises(ValueError):self.d.transfer(1,30,40,'Důvod')
        self.d.transfer(1,10,40,'Důvod')
        self.assertEqual(self.d.get(1)['assignee'],'40')
    def test_close_reopen_retains_context(self):
        self.d.begin(1,20,'close','Vyřešeno');self.d.finish(1,True)
        self.assertEqual(self.d.get(1)['intro'],'42')
        self.assertEqual(self.d.meta(1)['resolution'],'Vyřešeno')
        self.d.begin(1,20,'reopen','Nové informace');self.d.finish(1,False)
        self.assertEqual(self.d.get(1)['status'],'open')
        self.assertEqual(self.d.get(1)['intro'],'42')
        self.assertIsNone(self.d.meta(1)['resolution'])
    def test_ambiguous_acl_blocks_workflow(self):
        self.d.begin(1,20,'close','Hotovo')
        with self.assertRaises(ValueError):self.d.finish(1,False)
        with self.assertRaises(ValueError):self.d.change(1,'release',10)
        self.assertEqual(self.d.phase(1),'closing')
    def test_restart_reconcile(self):
        self.d.begin(1,20,'close','Hotovo');self.d.db.close();self.d=Desk(self.path)
        self.assertEqual(self.d.phase(1),'closing')
        self.d.reconcile(1,99,False)
        self.assertEqual(self.d.phase(1),'open')
        self.d.begin(1,20,'close','Hotovo');self.d.reconcile(1,99,True)
        self.assertEqual(self.d.phase(1),'closed')
    def test_rating(self):
        self.d.begin(1,20,'close','Hotovo');self.d.finish(1,True)
        with self.assertRaises(ValueError):self.d.rate(1,21,5)
        with self.assertRaises(ValueError):self.d.rate(1,20,6)
        self.d.rate(1,20,4)
        with self.assertRaises(ValueError):self.d.rate(1,20,5)
        self.assertEqual(self.d.metrics(),({'closed':1},1,4.0))
    def test_resolution_and_events_no_transcript(self):
        self.d.begin(1,20,'close','Hotovo');self.d.finish(1,True)
        self.assertEqual([x['action'] for x in self.d.history(1)],['closed','close_requested','registered'])
        self.assertNotIn('subject',self.d.meta(1))
    def test_state_transition_rejected(self):
        with self.assertRaises(ValueError):self.d.begin(1,20,'reopen','Důvod')
        self.d.begin(1,20,'close','Hotovo')
        with self.assertRaises(ValueError):self.d.begin(1,20,'close','Hotovo')

    def route_fixture(self):
        self.d.db.execute("UPDATE desk_cases SET kind='lab'")
        self.d.db.execute("UPDATE cases SET intro=NULL")
        self.d.db.commit()
        mapped={'Infrastructure':101,'Engineering':102}
        self.d.record_route(1,20,'lab',mapped)
        return mapped
    def test_revocation_persists_and_fails_closed(self):
        mapped=self.route_fixture()
        self.d.revoke_begin(1,20,'lab',mapped)
        self.d.db.close();self.d=Desk(self.path)
        self.assertTrue(self.d.route_pending(1))
        with self.assertRaises(ValueError):self.d.route(1,'lab',mapped)
        with self.assertRaises(ValueError):self.d.begin(1,20,'close','Hotovo')
        self.assertEqual(self.d.route(1,'lab',mapped,allow_pending=True),{101,102})
        self.d.revoke_finish(1,20)
        self.assertFalse(self.d.route_pending(1))
        self.assertEqual(self.d.route(1,'lab',mapped),set())
        self.assertEqual(self.d.get(1)['status'],'open')
        self.assertIsNone(self.d.get(1)['assignee'])
        self.assertEqual(self.d.history(1)[0]['action'],'specialist_revoked')
    def test_no_unrequested_revocation(self):
        mapped=self.route_fixture()
        with self.assertRaises(ValueError):self.d.revoke_finish(1,20)
        self.assertEqual(self.d.route(1,'lab',mapped),{101,102})
        self.d.begin(1,20,'close','Hotovo')
        with self.assertRaises(ValueError):self.d.revoke_begin(1,20,'lab',mapped)
