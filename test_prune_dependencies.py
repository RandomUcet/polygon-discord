import sqlite3,tempfile,unittest
from pathlib import Path
from scripts.prune_dependencies import scan_db,map_references
class DependencyScanTests(unittest.TestCase):
    def test_exact_ids_in_integer_and_json_no_data_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.sqlite3';rid='1579214596206628894'
            db=sqlite3.connect(p)
            db.execute('CREATE TABLE "odd table" (channel INTEGER, note TEXT)')
            db.executemany('INSERT INTO "odd table" VALUES (?,?)',[(int(rid),'private text <#'+rid+'>'),(0,'1'+rid)])
            db.commit();db.close()
            result=scan_db(p,{rid})
            self.assertTrue(result['complete'])
            self.assertEqual([(x['column'],x['count']) for x in result['references']],[('channel',1),('note',1)])
            self.assertNotIn('private text',str(result))
            self.assertEqual(list(map_references({'channels':{'intro':int(rid)}},{rid}))[0]['path'],'channels.intro')
    def test_opaque_blob_never_claims_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.sqlite3'
            db=sqlite3.connect(p);db.execute('CREATE TABLE t(v BLOB)');db.execute('INSERT INTO t VALUES (?)',(b'opaque',));db.commit();db.close()
            self.assertFalse(scan_db(p,set())['complete'])
