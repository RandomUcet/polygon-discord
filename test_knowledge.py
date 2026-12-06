import tempfile,unittest
from pathlib import Path
from knowledge import Knowledge,public_link
class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'knowledge.sqlite3';self.k=Knowledge(self.path)
    def tearDown(self):
        self.k.db.close();self.tmp.cleanup()
    def submit(self,**kw):
        args=dict(author=1,title='Síťová příručka',summary='Praktický návod pro začátečníky',url='https://example.org/guide',topic='network',language='cs',kind='own',attribution='Autor',rights='CC BY 4.0',consent=True)
        args.update(kw);return self.k.submit(**args)
    def test_requires_consent(self):
        with self.assertRaises(ValueError):self.submit(consent=False)
        self.assertEqual(self.k.listing(author=1),[])
    def test_pending_private_then_published(self):
        r=self.submit();self.assertEqual(self.k.search(),[])
        self.k.review(r['id'],2,True)
        self.assertEqual(self.k.search('sitova prirucka')[0]['id'],r['id'])
    def test_self_review_denied(self):
        r=self.submit()
        with self.assertRaises(ValueError):self.k.review(r['id'],1,True)
    def test_return_requires_reason(self):
        r=self.submit()
        with self.assertRaises(ValueError):self.k.review(r['id'],2,False)
        self.k.review(r['id'],2,False,'Doplň zdroje')
        self.assertEqual(self.k.search(),[]);self.assertEqual(self.k.get(r['id'])['note'],'Doplň zdroje')
    def test_duplicate_and_resubmit(self):
        r=self.submit()
        with self.assertRaises(ValueError):self.submit(author=3)
        self.k.review(r['id'],2,False,'Uprav popis')
        self.assertNotEqual(self.submit()['id'],r['id'])
    def test_repeat_review_denied(self):
        r=self.submit();self.k.review(r['id'],2,True)
        with self.assertRaises(ValueError):self.k.review(r['id'],3,False,'x')
    def test_delete_ownership(self):
        r=self.submit();self.k.review(r['id'],2,True)
        with self.assertRaises(ValueError):self.k.remove(r['id'],3)
        self.k.remove(r['id'],1);self.assertEqual(self.k.search(),[])
    def test_moderator_delete(self):
        r=self.submit();self.k.remove(r['id'],3,True)
        with self.assertRaises(ValueError):self.k.get(r['id'])
    def test_reopen_database(self):
        r=self.submit();self.k.db.close();self.k=Knowledge(self.path)
        self.assertEqual(self.k.get(r['id'])['rights'],'CC BY 4.0')
    def test_pending_limit(self):
        for i in range(5):self.submit(url=f'https://example.org/{i}')
        with self.assertRaises(ValueError):self.submit()
    def test_links(self):
        for url in ['http://example.org','https://user:pass@example.org','https://localhost/a','https://127.0.0.1/a','https://x.internal/a','https://example.org/?token=x','https://example.org/#secret','https://example.org:8080/a']:
            with self.subTest(url=url),self.assertRaises(ValueError):public_link(url)
        self.assertEqual(public_link('https://EXAMPLE.org'),'https://example.org/')
    def test_filters_and_literal_search(self):
        r=self.submit();self.k.review(r['id'],2,True)
        self.assertEqual(self.k.search(language='sk'),[]);self.assertEqual(self.k.search('%'),[])
        self.assertEqual(self.k.search(topic='network',language='cs')[0]['id'],r['id']);self.assertEqual(self.k.search(page=2),[])
    def test_invalid_taxonomy_and_lengths(self):
        for kw in [dict(topic='unknown'),dict(title='x'*101),dict(rights=''),dict(summary='x\0')]:
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.submit(**kw)
if __name__=='__main__':unittest.main()
