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
        self.k.review(r['id'],2,True,rights_checked=True)
        self.assertEqual(self.k.search('sitova prirucka')[0]['id'],r['id'])
    def test_self_review_denied(self):
        r=self.submit()
        with self.assertRaises(ValueError):self.k.review(r['id'],1,True,rights_checked=True)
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
        r=self.submit();self.k.review(r['id'],2,True,rights_checked=True)
        with self.assertRaises(ValueError):self.k.review(r['id'],3,False,'x')
    def test_delete_ownership(self):
        r=self.submit();self.k.review(r['id'],2,True,rights_checked=True)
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
        r=self.submit();self.k.review(r['id'],2,True,rights_checked=True)
        self.assertEqual(self.k.search(language='sk'),[]);self.assertEqual(self.k.search('%'),[])
        self.assertEqual(self.k.search(topic='network',language='cs')[0]['id'],r['id']);self.assertEqual(self.k.search(page=2),[])
    def test_invalid_taxonomy_and_lengths(self):
        for kw in [dict(topic='unknown'),dict(title='x'*101),dict(rights=''),dict(summary='x\0')]:
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.submit(**kw)
    def test_revision_requires_return_and_consent_and_same_author(self):
        r=self.submit();cid=r['id']
        args=(cid,1,1,'Opravený návod','Nový popis','https://example.org/new','Autor','CC BY 4.0')
        with self.assertRaises(ValueError):self.k.revise(*args,True)
        self.k.review(cid,2,False,'Oprav')
        with self.assertRaises(ValueError):self.k.revise(*args,False)
        with self.assertRaises(ValueError):self.k.revise(cid,2,*args[2:],True)
        revised=self.k.revise(*args,True)
        self.assertEqual((revised['id'],revised['revision'],revised['status']),(cid,2,'pending'))
        self.assertIsNone(revised['reviewer']);self.assertIsNone(revised['rights_reviewed'])
        with self.assertRaises(ValueError):self.k.review(cid,2,True,expected_revision=1,rights_checked=True)
        with self.assertRaises(ValueError):self.k.remove(cid,1,expected_revision=1)
        self.k.review(cid,3,True,expected_revision=2,rights_checked=True)
        self.assertEqual(self.k.search()[0]['title'],'Opravený návod')
        self.assertIsNotNone(self.k.get(cid)['rights_reviewed'])
    def test_approval_requires_explicit_rights_check(self):
        r=self.submit()
        with self.assertRaises(ValueError):self.k.review(r['id'],2,True)
        self.assertEqual(self.k.get(r['id'])['status'],'pending')
    def test_duplicate_revision_rolls_back(self):
        r=self.submit();cid=r['id']
        self.k.review(cid,2,False,'Oprav')
        self.submit(author=3,url='https://example.org/new')
        with self.assertRaises(ValueError):self.k.revise(cid,1,1,'Nový','Popis','https://example.org/new','','Vlastní',True)
        self.assertEqual(self.k.get(cid)['status'],'returned')
        self.assertEqual(self.k.get(cid)['revision'],1)

if __name__=='__main__':unittest.main()
