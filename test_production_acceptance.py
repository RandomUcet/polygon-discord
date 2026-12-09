import unittest
from production import blocking_findings

class ProductionAcceptanceTests(unittest.TestCase):
    def test_projection_only_allowed_while_admin(self):
        findings=[{'area':'kanály','object':'brief','issues':['send_messages','embed_links']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),[])
        self.assertEqual(blocking_findings({'administrator':False,'findings':findings}),findings)
    def test_active_gate_publish_projection_does_not_prevent_admin_restart(self):
        keys=('brief','security','events','news','journal')
        findings=[{'area':'kanály','object':key,'issues':['view_channel','send_messages','read_message_history','embed_links','attach_files']} for key in keys]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),[])
        self.assertEqual(blocking_findings({'administrator':False,'findings':findings}),findings)
        wrong=[{'area':'kanály','object':'news','issues':['chybí nebo nesprávný typ']},{'area':'kanály','object':'audit_news','issues':['view_channel']},{'area':'soukromí','object':'cases','issues':['view_channel']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':wrong}),wrong)
    def test_unknown_acl_and_missing_maps_block(self):
        findings=[{'area':'soukromí','object':'cases','issues':['chybí zákaz veřejného zobrazení']},
                  {'area':'instalační mapa / role','object':'Moderator','issues':['ID již neexistuje']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),findings)

    def test_rehearsal_bound_to_candidate_source(self):
        from prepare_upgrade import candidate_fingerprint,verify_candidate
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'bot.py').write_text('original')
            (root/'requirements.txt').write_text('discord.py==2.7.1')
            report={'candidate_fingerprint':candidate_fingerprint(root)}
            verify_candidate(report,root)
            (root/'test_example.py').write_text('irrelevant')
            (root/'state.json').write_text('irrelevant')
            verify_candidate(report,root)
            with self.assertRaises(ValueError):verify_candidate({},root)
            (root/'bot.py').write_text('changed')
            with self.assertRaises(ValueError):verify_candidate(report,root)
    def test_revision_requires_full_commit(self):
        from production import verify_revision
        for invalid in (None,'abc','g'*40):
            with self.assertRaises(ValueError):verify_revision(invalid)

    def test_revision_checks_checkout_and_tracked_changes(self):
        from production import verify_revision
        from unittest.mock import patch
        from types import SimpleNamespace
        sha='a'*40
        with patch('production.subprocess.run',side_effect=[SimpleNamespace(stdout=sha+'\n'),SimpleNamespace(stdout='')]):
            verify_revision(sha)
        with patch('production.subprocess.run',side_effect=[SimpleNamespace(stdout=sha+'\n'),SimpleNamespace(stdout=' M bot.py\n')]):
            with self.assertRaises(ValueError):verify_revision(sha)


class PausedLabPreflightTests(unittest.TestCase):
    def test_only_explicit_pause_exempts_lab_delivery_permissions(self):
        from production import blocking_findings
        finding={'area':'kanály','object':'labaccess','issues':['view_channel','send_messages','read_message_history','embed_links','attach_files']}
        self.assertEqual(blocking_findings({'findings':[finding],'lab_paused':True}),[])
        self.assertEqual(blocking_findings({'findings':[finding],'lab_paused':False}),[finding])
        wrong={**finding,'object':'security'}
        missing={**finding,'issues':['chybí nebo nesprávný typ']}
        self.assertEqual(blocking_findings({'findings':[wrong,missing],'lab_paused':True}),[wrong,missing])
    def test_policy_is_read_from_database(self):
        import tempfile
        from pathlib import Path
        from challenges import Challenges
        from preflight import lab_is_paused
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertFalse(lab_is_paused(root))
            store=Challenges(root/'challenges.sqlite3')
            try:
                self.assertFalse(lab_is_paused(root))
                store.set_lab_enabled(False,494422309503893514)
                self.assertTrue(lab_is_paused(root))
                store.set_lab_enabled(True,494422309503893514)
                self.assertFalse(lab_is_paused(root))
            finally:store.db.close()

class AutomaticUpgradeTests(unittest.TestCase):
    def test_one_backup_and_disposable_rehearsal(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from production import prepare_once,GUILD
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();data=root/'runtime';inst=root/'installer';work=root/'work'
            with patch('production.validate_installer'),patch('production.validate_state'),patch('recovery.backup') as b,patch('prepare_upgrade.prepare') as p:
                snapshot,rehearsal=prepare_once(inst,data,GUILD,work)
                self.assertEqual(snapshot.parent,root/'backups')
                self.assertEqual(rehearsal,work/'rehearsal')
                b.assert_called_once_with(data,inst,GUILD,snapshot)
                p.assert_called_once_with(snapshot,rehearsal,GUILD)
