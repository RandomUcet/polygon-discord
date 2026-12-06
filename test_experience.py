import tempfile,unittest,ast
from pathlib import Path
from experience import *
from core import TICKET_TYPES,PUBLISH

class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'cases.sqlite3';self.cases=Cases(self.path)
    def tearDown(self):self.cases.db.close();self.tmp.cleanup()
    def test_service_catalog(self):
        self.assertEqual(set(SERVICES),set(TICKET_TYPES));self.assertEqual(set(EDITORIAL),set(PUBLISH))
        for k,v in SERVICES.items():
            self.assertEqual(v.title,TICKET_TYPES[k]);self.assertLessEqual(len(v.title),45)
            self.assertTrue(all([v.summary,v.examples,v.prompt,v.next_step]))
    def test_claim(self):
        self.assertEqual(self.cases.get(1)['status'],'open');self.assertEqual(self.cases.change(1,'claim',10)['assignee'],'10')
        with self.assertRaises(ValueError):self.cases.change(1,'claim',20)
    def test_owner_override(self):
        self.cases.change(1,'claim',10)
        with self.assertRaises(ValueError):self.cases.change(1,'waiting',20)
        self.assertEqual(self.cases.change(1,'waiting',20,True)['status'],'waiting')
    def test_workflow(self):
        with self.assertRaises(ValueError):self.cases.change(1,'waiting',10)
        self.cases.change(1,'claim',10)
        for action in ('review','waiting','active'):
            self.assertEqual(self.cases.change(1,action,10)['status'],action)
        self.assertEqual(self.cases.change(1,'release',10)['status'],'open')
        self.assertIsNone(self.cases.get(1)['assignee'])
    def test_persistence(self):
        self.cases.save(1,'open',intro=42);self.cases.change(1,'claim',10)
        other=Cases(self.path)
        try:self.assertEqual(other.get(1),{'status':'active','assignee':'10','intro':'42'})
        finally:other.db.close()
    def test_close_removes_metadata(self):
        self.cases.change(1,'claim',10);self.cases.remove(1);self.assertEqual(self.cases.get(1)['status'],'open')
        self.assertEqual(self.cases.db.execute('SELECT COUNT(*) FROM cases').fetchone()[0],0)
    def test_only_metadata(self):
        columns=[r[1] for r in self.cases.db.execute('PRAGMA table_info(cases)')]
        self.assertEqual(columns,['id','status','assignee','intro'])
    def test_source(self):
        self.assertEqual(valid_source(' https://example.org/article '),'https://example.org/article');self.assertEqual(valid_source(' '),'')
        for v in ['http://example.org','https://','javascript:alert(1)','https://user:pass@example.org','https://example.org\nfoo','https://example.org/<x>','https://example.org/\\x']:
            with self.subTest(v=v),self.assertRaises(ValueError):valid_source(v)
    def test_state_integrity(self):
        with self.assertRaises(ValueError):self.cases.save(1,'active')
        with self.assertRaises(ValueError):self.cases.save(1,'open',10)
    def test_single_app(self):
        t=Path(__file__).with_name('start.py').read_text();self.assertNotIn('grant(a.guild',t)
        self.assertIn('experience.py',Path(__file__).with_name('Dockerfile').read_text())
    def test_syntax(self):
        for p in Path(__file__).parent.glob('*.py'):ast.parse(p.read_text())
if __name__=='__main__':unittest.main()
