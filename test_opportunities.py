import tempfile,unittest
from pathlib import Path
from events import Events
from opportunities import Opportunities,public_link
NOW=1800000000
A=100000000000000001
B=100000000000000002
C=100000000000000003
class OpportunityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.events=Events(Path(self.tmp.name)/'events.db');self.store=Opportunities(self.events)
    def tearDown(self):
        self.events.db.close();self.tmp.cleanup()
    def create(self,**kwargs):
        data=dict(author=A,kind='ctf',title='Soutěž',body='Veřejná soutěž pro studenty.',organizer='Pořadatel',url='https://example.org/ctf',starts=NOW+200,deadline=NOW+100,free=True,now=NOW)
        data.update(kwargs);return self.store.create(**data)
    def test_only_reviewed_visible(self):
        r=self.create();self.assertEqual(self.store.list('public',B,now=NOW),[])
        with self.assertRaises(ValueError):self.store.review(r['id'],A,True,now=NOW)
        self.store.review(r['id'],B,True,now=NOW)
        self.assertEqual(self.store.list('public',C,now=NOW)[0]['id'],r['id'])
        self.assertEqual(self.store.list('public',C,now=NOW+100),[])
    def test_no_registration_side_effect(self):
        r=self.create();self.store.review(r['id'],B,True,now=NOW)
        self.assertEqual(self.events.db.execute('SELECT COUNT(*) FROM event_regs').fetchone()[0],0)
    def test_duplicate_normalized_link(self):
        self.create()
        with self.assertRaises(ValueError):self.create(url='https://EXAMPLE.ORG:443/ctf')
    def test_invalid_urls(self):
        for url in ('http://example.org/','https://127.0.0.1/','https://lab.internal/','https://a@b.org/','https://example.org/?token=foo','https://example.org/#private','https://example.org:8443/','https://localhost/','https://example.org/ a'):
            with self.subTest(url=url),self.assertRaises(ValueError):public_link(url)
    def test_free_and_date_gate(self):
        for changes in ({'free':False},{'deadline':NOW},{'deadline':NOW+300},{'starts':NOW+367*86400}):
            with self.assertRaises(ValueError):self.create(**changes)
    def test_expired_review_and_rejection(self):
        r=self.create()
        with self.assertRaises(ValueError):self.store.review(r['id'],B,True,now=NOW+100)
        with self.assertRaises(ValueError):self.store.review(r['id'],B,False,now=NOW)
        self.store.review(r['id'],B,False,'Podmínky nesouhlasí',now=NOW)
        self.assertEqual(self.store.list('public',C,now=NOW),[])
    def test_author_or_admin_withdrawal(self):
        r=self.create();self.store.review(r['id'],B,True,now=NOW)
        with self.assertRaises(ValueError):self.store.withdraw(r['id'],C,'Cizí návrh')
        self.store.withdraw(r['id'],A,'Zrušeno pořadatelem')
        self.assertEqual(self.store.list('public',C,now=NOW),[])
    def test_pending_limit_and_persistence(self):
        for n in range(5):self.create(url=f'https://example.org/event/{n}')
        with self.assertRaises(ValueError):self.create()
        self.assertEqual(len(Opportunities(self.events).list('pending',B,now=NOW)),5)
        self.assertEqual(Opportunities(self.events).list('mine',B,now=NOW),[])
