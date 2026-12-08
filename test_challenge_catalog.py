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
