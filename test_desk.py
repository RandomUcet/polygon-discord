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
    def test_intake_reservation_survives_restart_and_blocks_same_lane(self):
        self.d.intake_begin(20,'support')
        self.d.db.close();self.d=Desk(self.path)
        self.assertIsNotNone(self.d.intake_pending(20,'lab'))
        self.assertIsNone(self.d.intake_pending(20,'safety'))
        with self.assertRaises(ValueError):self.d.intake_begin(20,'collab')
        self.d.intake_begin(20,'safety')
        self.d.intake_observe(20,'support',2)
        with self.assertRaises(ValueError):self.d.intake_observe(20,'support',3)
        mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Directorate':116,'Infrastructure':113}
        with self.assertRaises(ValueError):self.d.register_new(3,20,'support',mapped,reserved=True)
        self.d.register_new(2,20,'support',mapped,reserved=True)
        self.assertIsNone(self.d.intake_pending(20,'support'))
        self.assertIsNotNone(self.d.intake_pending(20,'safety'))
    def test_definite_rejection_can_clear_only_unobserved_reservation(self):
        self.d.intake_begin(20,'support')
        self.d.intake_rejected(20,'support')
        self.assertIsNone(self.d.intake_pending(20,'lab'))
        self.d.intake_begin(20,'support');self.d.intake_observe(20,'support',2)
        with self.assertRaises(ValueError):self.d.intake_rejected(20,'support')
        self.assertEqual(self.d.intake_pending(20,'support')['channel_id'],'2')
    def test_intake_reservation_retained_on_registration_rollback(self):
        import sqlite3
        mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Infrastructure':113}
        self.d.intake_begin(20,'lab');self.d.intake_observe(20,'lab',2)
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_consent BEFORE INSERT ON desk_events WHEN NEW.action='specialist_consent' BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.d.register_new(2,20,'lab',mapped,specialist=True,reserved=True)
        self.assertEqual(self.d.intake_pending(20,'lab')['channel_id'],'2')
        self.assertIsNone(self.d.meta(2))
    def test_new_registration_atomic_and_never_adopts_legacy(self):
        import sqlite3
        mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Directorate':116,'Infrastructure':113}
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_consent BEFORE INSERT ON desk_events WHEN NEW.action='specialist_consent' BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.d.register_new(2,20,'lab',mapped,specialist=True)
        self.assertIsNone(self.d.meta(2))
        self.assertFalse(self.d.db.execute('SELECT 1 FROM cases WHERE id=2').fetchone())
        with self.d.db:self.d.db.execute('DROP TRIGGER fail_consent')
        self.d.register_new(2,20,'lab',mapped,specialist=True)
        self.assertEqual(self.d.meta(2)['staff_scope'],2)
        self.assertEqual(self.d.route(2,'lab',mapped),{113})
        self.assertEqual([x['action'] for x in self.d.history(2)],['specialist_consent','registered'])
        with self.assertRaises(ValueError):self.d.register_new(1,20,'support',mapped)
        self.assertEqual(self.d.meta(1)['staff_scope'],1)
        self.d.save(3,'open')
        with self.assertRaises(ValueError):self.d.register_new(3,20,'support',mapped)
        self.assertIsNone(self.d.meta(3))
    def test_scope_preview_is_read_only_and_preserves_consent(self):
        mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Directorate':116,'Infrastructure':113}
        before=self.d.meta(1),self.d.history(1),self.d.db.total_changes
        plan=self.d.scope_preview(1,mapped)
        self.assertEqual(plan['current'],{111,112})
        self.assertEqual(plan['added'],{115,116})
        self.assertFalse(plan['blocked'])
        self.assertEqual((self.d.meta(1),self.d.history(1),self.d.db.total_changes),before)
        self.d.note_hold(1,99,True)
        self.assertTrue(self.d.scope_preview(1,mapped)['blocked'])
        self.d.save(2,'open');self.d.track(2,20,'collab');self.d.record_route(2,20,'collab',mapped)
        plan=self.d.scope_preview(2,mapped)
        self.assertEqual(plan['specialists'],{115})
        self.assertEqual(plan['added'],{116})
        self.assertEqual(plan['consent_conflict'],{115})
        self.assertTrue(plan['blocked'])
        self.assertFalse(plan['protected'])
        self.d.save(4,'open');self.d.track(4,20,'lab');self.d.record_route(4,20,'lab',mapped)
        plan=self.d.scope_preview(4,mapped)
        self.assertEqual(plan['specialists'],{113})
        self.assertEqual(plan['added'],{115})
        self.assertFalse(plan['blocked'])
        self.d.save(3,'open');self.d.track(3,20,'safety')
        self.assertTrue(self.d.scope_preview(3,mapped)['blocked'])
        self.d.begin(3,20,'close','Hotovo')
        with self.assertRaises(ValueError):self.d.scope_preview(3,mapped)
        with self.assertRaises(ValueError):self.d.scope_preview(1,{**mapped,'Unrelated':115})
    def test_pending_filter_covers_archive_and_consent(self):
        self.d.begin(1,20,'close','Hotovo');self.d.finish(1,True)
        self.d.archive_begin(1,10,'archive')
        mapped={'Infrastructure':113}
        self.d.save(2,'open');self.d.track(2,20,'lab');self.d.record_route(2,20,'lab',mapped)
        self.d.revoke_begin(2,20,'lab',mapped)
        rows={r['id']:r for r in self.d.by_owner(20,filter='pending')}
        self.assertEqual(set(rows),{'1','2'})
        self.assertEqual(rows['1']['archive_pending'],'archive')
        self.assertEqual(rows['2']['route_pending'],1)
        self.d.archive_finish(1,'archive');self.d.revoke_finish(2,20)
        self.assertEqual(self.d.by_owner(20,filter='pending'),[])
    def test_case_lane_policy(self):
        from desk import blocks_case_lane
        self.assertFalse(blocks_case_lane('support','safety','open'))
        self.assertFalse(blocks_case_lane('safety','lab','open'))
        self.assertTrue(blocks_case_lane('support','lab','open'))
        self.assertTrue(blocks_case_lane('safety','safety','open'))
        self.assertTrue(blocks_case_lane('safety','support','closing'))
        self.assertFalse(blocks_case_lane('safety','safety','closed'))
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
    def test_lifecycle_and_rating_rollback_with_event_failure(self):
        import sqlite3
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON desk_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.d.begin(1,20,'close','Hotovo')
        self.assertEqual(self.d.phase(1),'open')
        with self.d.db:self.d.db.execute('DROP TRIGGER fail_event')
        self.d.begin(1,20,'close','Hotovo');self.d.finish(1,True)
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON desk_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.d.archive_begin(1,10,'archive')
        with self.assertRaises(sqlite3.IntegrityError):self.d.rate(1,20,5)
        self.assertEqual(self.d.archive_state(1),{'location':'active','pending':None})
        self.assertIsNone(self.d.meta(1)['rating'])
    def test_reconcile_rolls_back_if_verification_event_fails(self):
        import sqlite3
        self.d.begin(1,20,'close','Hotovo')
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_verify BEFORE INSERT ON desk_events WHEN NEW.action='manual_acl_verified' BEGIN SELECT RAISE(ABORT,'fixture'); END")
        before=self.d.history(1)
        for observed in (False,True):
            with self.assertRaises(sqlite3.IntegrityError):self.d.reconcile(1,99,observed)
            self.assertEqual(self.d.phase(1),'closing')
            self.assertEqual(self.d.history(1),before)
        with self.d.db:self.d.db.execute('DROP TRIGGER fail_verify')
        self.d.reconcile(1,99,True)
        self.assertEqual(self.d.phase(1),'closed')
        self.assertEqual([x['action'] for x in self.d.history(1)][:2],['manual_acl_verified','closed'])
        with self.assertRaises(ValueError):self.d.reconcile(1,99,True)
    def test_unverified_observation_never_commits(self):
        self.d.begin(1,20,'close','Hotovo')
        for observed in (None,1,'closed'):
            with self.assertRaises(ValueError):self.d.finish(1,observed)
            with self.assertRaises(ValueError):self.d.reconcile(1,99,observed)
        self.assertEqual(self.d.phase(1),'closing')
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
        self.assertEqual(self.d.route(1,'lab',mapped,allow_pending=True),{101})
        self.d.revoke_finish(1,20)
        self.assertFalse(self.d.route_pending(1))
        self.assertEqual(self.d.route(1,'lab',mapped),set())
        self.assertEqual(self.d.get(1)['status'],'open')
        self.assertIsNone(self.d.get(1)['assignee'])
        self.assertEqual(self.d.history(1)[0]['action'],'specialist_revoked')
    def test_no_unrequested_revocation(self):
        mapped=self.route_fixture()
        with self.assertRaises(ValueError):self.d.revoke_finish(1,20)
        self.assertEqual(self.d.route(1,'lab',mapped),{101})
        self.d.begin(1,20,'close','Hotovo')
        with self.assertRaises(ValueError):self.d.revoke_begin(1,20,'lab',mapped)

    def aged_archived(self):
        from moderation import Moderation
        from audit_stream import AuditStream
        import time
        self.mod=Moderation(Path(self.tmp.name)/'moderation.sqlite3')
        self.addCleanup(self.mod.db.close)
        self.audit=AuditStream(self.mod,self.d)
        self.d.triage(1,10,'high','Důvěrná poznámka')
        self.d.begin(1,20,'close','Důvěrný důvod');self.d.finish(1,True)
        self.d.archive_begin(1,99,'archive');self.d.archive_finish(1,'archive')
        now=int(time.time())
        with self.d.db:self.d.db.execute('UPDATE desk_cases SET created=?,closed=? WHERE id=1',(now-91*86400,now-90*86400))
        return now
    def test_delete_is_confirmed_and_preserves_history(self):
        self.aged_archived()
        before=self.d.get(1)
        self.d.delete_begin(1,99,'Uvolnění kanálu',self.mod)
        self.assertEqual(self.d.meta(1)['delete_actor'],'99')
        with self.assertRaises(ValueError):self.d.delete_begin(1,99,'Opakovat',self.mod)
        self.d.delete_finish(1,99,False)
        self.assertIsNone(self.d.meta(1)['channel_deleted'])
        self.d.delete_begin(1,99,'Uvolnění kanálu',self.mod)
        self.d.delete_finish(1,99,True)
        self.assertEqual(self.d.get(1),before)
        self.assertIsNotNone(self.d.meta(1)['channel_deleted'])
        self.assertEqual(self.d.history(1)[0]['action'],'channel_deleted')
        with self.assertRaises(ValueError):self.d.delete_begin(1,99,'Opakovat',self.mod)
    def test_delete_refuses_protected_or_safety(self):
        self.aged_archived()
        self.d.note_hold(1,99,True)
        with self.assertRaises(ValueError):self.d.delete_begin(1,99,'Uvolnění kanálu',self.mod)
        self.d.note_hold(1,99,False)
        with self.d.db:self.d.db.execute("UPDATE desk_cases SET kind='safety'")
        with self.assertRaises(ValueError):self.d.delete_begin(1,99,'Uvolnění kanálu',self.mod)
        self.assertIsNone(self.d.meta(1)['delete_actor'])
    def test_exact_capacity_all_children(self):
        from types import SimpleNamespace
        from desk import category_usage,CATEGORY_LIMIT
        rows=[SimpleNamespace(category_id=400) for _ in range(CATEGORY_LIMIT)]+[SimpleNamespace(category_id=401),SimpleNamespace()]
        self.assertEqual(category_usage(rows,400),40)
        self.assertEqual(category_usage(rows,401),1)
        self.assertEqual(category_usage(rows,None),0)
    def test_note_minimization_preserves_identity_and_action_history(self):
        now=self.aged_archived()
        with self.assertRaises(ValueError):self.d.note_candidate(1,self.mod,now-1)
        before=self.d.get(1);events=len(self.d.history(1))
        self.assertEqual(self.d.note_candidate(1,self.mod,now),{'notes':2,'resolution':True})
        self.d.minimize_notes(1,99,self.mod,now)
        self.assertEqual(self.d.get(1),before)
        self.assertEqual(self.d.meta(1)['owner'],'20')
        self.assertEqual(self.d.meta(1)['phase'],'closed')
        self.assertIsNone(self.d.meta(1)['resolution'])
        self.assertEqual(len(self.d.history(1)),events+1)
        self.assertTrue(all(r['note'] is None for r in self.d.history(1)))
        self.d.db.close();self.d=Desk(self.path)
        self.assertEqual(self.d.note_state(1)['minimized'],now)
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
    def test_note_hold_and_link_history_protect_records(self):
        now=self.aged_archived()
        self.d.note_hold(1,99,True)
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
        self.d.note_hold(1,99,False)
        cid=self.mod.create(30,10,'warning',0,'Test')['id']
        self.mod.ticket_link(cid,1,10,20)
        self.mod.ticket_link(cid,1,10,20,True)
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
        self.assertEqual(self.d.meta(1)['resolution'],'Důvěrný důvod')
    def test_notes_protect_audit_hold_safety_and_pending(self):
        now=self.aged_archived()
        self.audit.start();self.audit.record('tickets','closed',object_id=1)
        with self.mod.db:self.mod.db.execute("UPDATE audit_outbox SET retention_hold=1")
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
        with self.mod.db:self.mod.db.execute("UPDATE audit_outbox SET retention_hold=0")
        with self.d.db:self.d.db.execute("UPDATE desk_cases SET kind='safety'")
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
        with self.d.db:self.d.db.execute("UPDATE desk_cases SET kind='support'")
        self.d.archive_begin(1,99,'active')
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)
        self.assertIsNotNone(self.d.meta(1)['resolution'])
    def test_note_minimization_requires_available_moderation_and_archive(self):
        now=self.aged_archived()
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,None,now)
        self.d.archive_begin(1,99,'active');self.d.archive_finish(1,'active')
        with self.assertRaises(ValueError):self.d.minimize_notes(1,99,self.mod,now)

    def test_workflow_and_history_atomic_on_failure(self):
        import sqlite3
        before=self.d.get(1);meta=self.d.meta(1)
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON desk_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.d.change(1,'waiting',10)
        self.assertEqual(self.d.get(1),before)
        self.assertEqual(self.d.meta(1),meta)
        self.assertEqual(len(self.d.history(1)),1)
        with self.d.db:self.d.db.execute('DROP TRIGGER fail_event')
        self.d.change(1,'waiting',10)
        self.assertEqual(self.d.get(1)['status'],'waiting')
        self.assertEqual(self.d.history(1)[0]['action'],'workflow:waiting')
    def test_untracked_workflow_and_unclaimed_priority_denied(self):
        self.d.save(2,'open')
        with self.assertRaises(ValueError):self.d.change(2,'claim',10)
        self.d.change(1,'release',10)
        with self.assertRaises(ValueError):self.d.triage(1,99,'urgent','Důvod',True)
        self.assertEqual(self.d.get(2)['status'],'open')
    def test_transfer_and_priority_rollback_on_event_failure(self):
        import sqlite3
        with self.d.db:self.d.db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON desk_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        for op in (lambda:self.d.transfer(1,10,40,'Důvod'),lambda:self.d.triage(1,10,'high','Důvod')):
            with self.assertRaises(sqlite3.IntegrityError):op()
        self.assertEqual(self.d.get(1)['assignee'],'10')
        self.assertEqual(self.d.meta(1)['priority'],'normal')
    def test_by_owner_and_workload_reporting(self):
        self.d.save(2,'open');self.d.track(2,20,'safety')
        mine=self.d.by_owner(20)
        self.assertEqual({r['id'] for r in mine},{'1','2'})
        wl=self.d.workload()
        self.assertEqual(wl['unassigned'],1)
        self.assertEqual(wl['by_staff'],[('10',1)])
        self.d.begin(2,10,'close','Vyřešeno')
        wl2=self.d.workload()
        self.assertEqual(len(wl2['pending_ops']),1)
        self.assertEqual(wl2['pending_ops'][0]['id'],'2')
