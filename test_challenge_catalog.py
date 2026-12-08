import tempfile,unittest
from pathlib import Path
from challenges import Challenges
from challenge_catalog import install,ITEMS
class CatalogTests(unittest.TestCase):
    def test_import_idempotent_and_solvable(self):
        with tempfile.TemporaryDirectory() as d:
            s=Challenges(Path(d)/'challenges.sqlite3')
            try:
                a,b,c=100000000000000001,100000000000000002,100000000000000003
                self.assertEqual(install(s,a,b),12)
                self.assertEqual(install(s,a,b),0)
                paths=s.path_progress(c)
                self.assertEqual([x['total'] for x in paths],[3,3,3,3])
                first=paths[0]['next']['id']
                self.assertGreater(s.submit(first,c,'Vlastní vypracované řešení'),0)
                self.assertEqual(s.db.execute('PRAGMA foreign_key_check').fetchall(),[])
            finally:s.db.close()

    def test_case_pack_keeps_foundation_and_links(self):
        from challenge_catalog import CASE_PACK,CASE_ITEMS
        from challenge_forum import ChallengeForum
        with tempfile.TemporaryDirectory() as d:
            s=Challenges(Path(d)/'challenges.sqlite3')
            try:
                a,b,c=100000000000000001,100000000000000002,100000000000000003
                with self.assertRaises(ValueError):install(s,a,b,CASE_PACK)
                self.assertEqual(install(s,a,b),12)
                original=s.path_progress(c)
                self.assertEqual(install(s,a,b,CASE_PACK),8)
                self.assertEqual(install(s,a,b,CASE_PACK),0)
                self.assertEqual(install(s,a,b),0)
                self.assertEqual([x['total'] for x in s.path_progress(c)],[5,5,5,5])
                self.assertEqual([x['next']['id'] for x in original],[x['next']['id'] for x in s.path_progress(c)])
                svc=ChallengeForum(None,s,None,None,None)
                self.assertEqual(len(svc.ids()),12)
                self.assertEqual(len(svc.ids(pack=CASE_PACK)),8)
                with self.assertRaises(ValueError):s.submit(svc.ids(pack=CASE_PACK)[0],c,'Vlastní vypracované řešení')
                self.assertEqual(s.db.execute('PRAGMA foreign_key_check').fetchall(),[])
            finally:s.db.close()
