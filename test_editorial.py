import tempfile, unittest
from pathlib import Path
from editorial import Editorial

AUTHOR=100000000000000001
REVIEWER=100000000000000002
CHANNEL=100000000000000003
MESSAGE=100000000000000004
class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'editorial.sqlite3';self.store=Editorial(self.path)
    def tearDown(self):
        self.store.db.close();self.tmp.cleanup()
    def article(self):return self.store.submit('brief',AUTHOR,'Nadpis','Text','https://example.org/article',now=100)['id']
    def test_source_required(self):
        for service in ('brief','security'):
            with self.assertRaises(ValueError):self.store.submit(service,AUTHOR,'Nadpis','Text')
    def test_self_review_rejected(self):
        aid=self.article()
        for approve in (True,False):
            with self.assertRaises(ValueError):self.store.review(aid,AUTHOR,approve,'Důvod',now=100)
        self.assertEqual(self.store.get(aid)['status'],'pending')
    def test_schedule_and_duplicate_claim(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,publish_at=150,now=100)
        self.assertFalse(self.store.claim(aid,149));self.assertEqual(self.store.due(149),[])
        self.assertEqual(self.store.due(150)[0]['id'],aid);self.assertTrue(self.store.claim(aid,150));self.assertFalse(self.store.claim(aid,150))
        self.store.finish(aid,CHANNEL,MESSAGE);self.assertEqual(self.store.get(aid)['message_id'],str(MESSAGE));self.assertEqual(self.store.due(150),[])
    def test_rejection_reason(self):
        aid=self.article()
        with self.assertRaises(ValueError):self.store.review(aid,REVIEWER,False,now=100)
        self.store.review(aid,REVIEWER,False,'Chybí kontext',now=100)
        self.assertFalse(self.store.claim(aid,100));self.assertEqual(self.store.get(aid)['status'],'rejected')
    def test_review_only_once(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100)
        with self.assertRaises(ValueError):self.store.review(aid,REVIEWER,False,'Změna',now=100)
    def test_restart_recovery(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100)
        other=Editorial(self.path)
        try:
            other.recover();self.assertEqual(other.get(aid)['status'],'blocked');self.assertEqual(other.due(200),[])
        finally:other.db.close()
    def test_scope_and_owner(self):
        aid=self.article();self.assertEqual(self.store.list(['news']),[]);self.assertEqual(self.store.list(['brief'],author=REVIEWER),[])
        self.assertEqual(self.store.list(['brief'],author=AUTHOR)[0]['id'],aid)
    def test_persistence(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,publish_at=150,now=100)
        other=Editorial(self.path)
        try:self.assertEqual(other.due(150)[0]['reviewer'],str(REVIEWER))
        finally:other.db.close()
    def test_failed_send_not_repeated(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100);self.store.fail(aid,'Neověřeno')
        self.assertEqual(self.store.get(aid)['status'],'blocked');self.assertFalse(self.store.claim(aid,200))
    def test_invalid_schedule(self):
        aid=self.article()
        for due in (99,100+31*86400):
            with self.assertRaises(ValueError):self.store.review(aid,REVIEWER,True,publish_at=due,now=100)
    def test_withdraw_approved(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100)
        with self.assertRaises(ValueError):self.store.withdraw(aid,REVIEWER,'Změna')
        self.store.withdraw(aid,AUTHOR,'Aktualizace faktů');self.assertFalse(self.store.claim(aid,100))
    def test_withdraw_sending_denied(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100)
        with self.assertRaises(ValueError):self.store.withdraw(aid,AUTHOR,'Změna')

    def test_revision_requires_new_approval_and_preserves_history(self):
        aid=self.article();self.store.review(aid,REVIEWER,False,'Chybí kontext',now=100)
        r=self.store.revise(aid,AUTHOR,'Nový kontext',expected_revision=1,now=110)
        self.assertEqual((r['revision'],r['status'],r['reviewer']),(2,'pending',None))
        self.assertEqual(self.store.due(120),[])
        with self.assertRaises(ValueError):self.store.review(aid,REVIEWER,True,now=120,expected_revision=1)
        self.store.review(aid,REVIEWER,True,now=120,expected_revision=2)
        import json
        old=json.loads(self.store.db.execute('SELECT snapshot FROM article_revisions').fetchone()[0])
        self.assertEqual((old['body'],old['reason']),('Text','Chybí kontext'))
    def test_revision_owner_state_and_version(self):
        aid=self.article()
        with self.assertRaises(ValueError):self.store.revise(aid,AUTHOR,'New',expected_revision=1)
        self.store.withdraw(aid,AUTHOR,'Změna')
        for actor,version in [(REVIEWER,1),(AUTHOR,2)]:
            with self.assertRaises(ValueError):self.store.revise(aid,actor,'New',expected_revision=version)
        self.assertEqual(self.store.get(aid)['status'],'withdrawn')
    def test_revision_cannot_reopen_uncertain_send(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100);self.store.fail(aid,'Unknown')
        with self.assertRaises(ValueError):self.store.revise(aid,AUTHOR,'New',expected_revision=1)
    def test_revision_requires_source(self):
        aid=self.article();self.store.withdraw(aid,AUTHOR,'Změna')
        with self.assertRaises(ValueError):self.store.revise(aid,AUTHOR,'New',source='',expected_revision=1)

    def test_positive_delivery_reconciliation(self):
        aid=self.article();self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100);self.store.fail(aid,'Neověřeno')
        r=self.store.reconcile_delivered(aid,1,REVIEWER,CHANNEL,MESSAGE,now=200)
        self.assertEqual((r['status'],r['message_id']),('published',str(MESSAGE)))
        self.assertEqual(self.store.due(200),[])
        with self.assertRaises(ValueError):self.store.reconcile_delivered(aid,1,REVIEWER,CHANNEL,MESSAGE)
    def test_reconcile_requires_blocked_exact_revision(self):
        aid=self.article()
        with self.assertRaises(ValueError):self.store.reconcile_delivered(aid,1,REVIEWER,CHANNEL,MESSAGE)
        self.store.review(aid,REVIEWER,True,now=100);self.store.claim(aid,100);self.store.fail(aid,'Neověřeno')
        with self.assertRaises(ValueError):self.store.reconcile_delivered(aid,2,REVIEWER,CHANNEL,MESSAGE)
        self.assertEqual(self.store.get(aid)['status'],'blocked')
    def test_discard_blocked_allows_author_revision(self):
        aid=self.store.submit('news',AUTHOR,'Zpráva','Krátký text bez zdroje.','',now=100)['id']
        self.store.review(aid,REVIEWER,True,'OK',100,now=100)
        self.assertTrue(self.store.claim(aid,100))
        self.store.fail(aid,'Timeout před odesláním')
        self.assertEqual(self.store.get(aid)['status'],'blocked')
        res=self.store.discard_blocked(aid,REVIEWER,'Zpráva v kanálu neexistuje')
        self.assertEqual(res['status'],'withdrawn')
        rev=self.store.revise(aid,AUTHOR,'Upravený text článku.',expected_revision=1,now=200)
        self.assertEqual((rev['status'],rev['revision']),('pending',2))
