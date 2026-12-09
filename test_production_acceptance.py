import unittest
from production import blocking_findings

class ProductionAcceptanceTests(unittest.TestCase):
    def test_projection_only_allowed_while_admin(self):
        findings=[{'area':'kanály','object':'brief','issues':['send_messages','embed_links']}]
        self.assertEqual(blocking_findings({'administrator':True,'findings':findings}),[])
        self.assertEqual(blocking_findings({'administrator':False,'findings':findings}),findings)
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
