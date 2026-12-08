import tempfile,unittest
from pathlib import Path
from culture import Culture
from recognition import Recognition,parse_link
G=100000000000000000
CH=G+1
M=G+2
A=G+3
B=G+4
C=G+5
D=G+6
R=G+7
class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.c=Culture(Path(self.tmp.name)/'culture.sqlite3');self.s=Recognition(self.c)
    def tearDown(self):
        self.c.db.close();self.tmp.cleanup()
    def nominate(self,voter=B,mid=M):
        return self.s.nominate(CH,mid,A,voter,now=100000)
    def ready(self):
        cid=self.nominate()
        self.nominate(C);self.nominate(D);self.s.consent(cid,A,True)
        return cid
    def test_exact_link(self):
        self.assertEqual(parse_link(f'https://discord.com/channels/{G}/{CH}/{M}',G),(CH,M))
        for url in (f'https://discord.com/channels/{G+1}/{CH}/{M}',f'https://discord.com.evil.example/channels/{G}/{CH}/{M}',f'https://discord.com/channels/{G}/{CH}/{M}?x=1'):
            with self.assertRaises(ValueError):parse_link(url,G)
    def test_duplicate_and_self_vote(self):
        cid=self.nominate();self.assertEqual(self.nominate(),cid);self.assertEqual(self.s.count(cid),1)
        with self.assertRaises(ValueError):self.nominate(A)
    def test_consent_required(self):
        cid=self.nominate();self.nominate(C);self.nominate(D)
        with self.assertRaises(ValueError):self.s.approve(cid,R)
        with self.assertRaises(ValueError):self.s.consent(cid,B,True)
    def test_threshold_required(self):
        cid=self.nominate();self.s.consent(cid,A,True)
        with self.assertRaises(ValueError):self.s.approve(cid,R)
    def test_independent_reviewer(self):
        cid=self.ready()
        for uid in (A,B,C,D):
            with self.assertRaises(ValueError):self.s.approve(cid,uid)
        self.s.approve(cid,R);self.assertEqual(len(self.s.listing('public')),1)
    def test_repeated_consent_does_not_unpublish(self):
        cid=self.ready();self.s.approve(cid,R);self.s.consent(cid,A,True)
        self.assertEqual(self.s.get(cid)['status'],'published')
    def test_revoke_consent(self):
        cid=self.ready();self.s.approve(cid,R);self.s.consent(cid,A,False)
        self.assertEqual(self.s.listing('public'),[])
        with self.assertRaises(ValueError):self.nominate(R)
    def test_vote_removal_unpublishes(self):
        cid=self.ready();self.s.approve(cid,R);self.s.unvote(cid,B)
        self.assertEqual(self.s.count(cid),2);self.assertEqual(self.s.listing('public'),[])
        self.nominate();self.assertEqual(self.s.listing('public'),[])
        self.s.approve(cid,R);self.assertEqual(len(self.s.listing('public')),1)
    def test_hide(self):
        cid=self.ready();self.s.approve(cid,R);self.s.hide(cid)
        self.assertEqual(self.s.listing('public'),[])
        with self.assertRaises(ValueError):self.s.consent(cid,A,True)
    def test_rate_limit(self):
        for mid in range(M,M+5):self.nominate(mid=mid)
        with self.assertRaises(ValueError):self.nominate(mid=M+5)
        self.assertEqual(len(self.s.listing('votes',B)),5)
    def test_source_identity_mismatch(self):
        self.nominate()
        with self.assertRaises(ValueError):self.s.nominate(CH+1,M,A,C)
    def test_private_lists(self):
        cid=self.nominate()
        self.assertEqual(self.s.listing('public'),[]);self.assertEqual(self.s.listing('queue'),[])
        self.assertEqual(self.s.listing('mine',A)[0]['id'],cid)
        self.assertEqual(self.s.listing('mine',B),[])
    def test_persistence_shared_database(self):
        cid=self.ready();self.s.approve(cid,R);self.c.db.close()
        self.c=Culture(Path(self.tmp.name)/'culture.sqlite3');self.s=Recognition(self.c)
        self.assertEqual(self.s.listing('public')[0]['id'],cid)
