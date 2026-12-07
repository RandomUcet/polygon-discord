import tempfile,unittest
from pathlib import Path
from challenges import Challenges
A=100000000000000001
B=100000000000000002
C=100000000000000003
D=100000000000000004
class ChallengeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'challenges.db';self.s=Challenges(self.path)
    def tearDown(self):
        self.s.db.close();self.tmp.cleanup()
    def create(self,level='beginner'):
        return self.s.create(A,'Práce s daty','Vysvětli postup zpracování vlastního vzorku.','Pouze vlastní lokální data.','Ověřitelné vysvětlení výsledku.','data',level)['id']
    def opened(self,level='beginner'):
        cid=self.create(level);self.s.publish(cid,B,True,'Ověřeno');return cid
    def test_draft_private(self):
        cid=self.create()
        self.assertEqual(self.s.listing('public'),[])
        with self.assertRaises(ValueError):self.s.submit(cid,C,'Vlastní vypracované řešení')
    def test_self_review_denied(self):
        with self.assertRaises(ValueError):self.s.publish(self.create(),A,True,'Ověřeno')
    def test_author_and_reviewer_excluded(self):
        cid=self.opened()
        for uid in (A,B):
            with self.assertRaises(ValueError):self.s.submit(cid,uid,'Vlastní vypracované řešení')
    def test_feedback_and_retry(self):
        cid=self.opened();aid=self.s.submit(cid,C,'Vlastní vypracované řešení')
        with self.assertRaises(ValueError):self.s.submit(cid,C,'Další vlastní řešení')
        with self.assertRaises(ValueError):self.s.grade(aid,C,True,'Ověřeno')
        self.s.grade(aid,B,False,'Doplň vysvětlení výsledku')
        self.assertEqual(self.s.attempt(aid)['feedback'],'Doplň vysvětlení výsledku')
        aid2=self.s.submit(cid,C,'Doplněné vlastní řešení')
        self.s.grade(aid2,B,True,'Ověřeno')
        with self.assertRaises(ValueError):self.s.submit(cid,C,'Další vlastní řešení')
        with self.assertRaises(ValueError):self.s.grade(aid2,B,True,'Ověřeno')
    def test_opt_in_and_scoring(self):
        for level in ('beginner','intermediate','advanced'):
            aid=self.s.submit(self.opened(level),C,'Vlastní vypracované řešení');self.s.grade(aid,B,True,'Ověřeno')
        self.assertEqual(self.s.scoreboard(),[])
        self.s.visibility(C,True)
        self.assertEqual(self.s.scoreboard(),[{'member':str(C),'solved':3,'points':600}])
        self.s.visibility(C,False)
        self.assertEqual(self.s.scoreboard(),[])
    def test_daily_limit(self):
        for _ in range(5):
            self.s.submit(self.opened(),C,'Vlastní vypracované řešení',now=100000)
        with self.assertRaises(ValueError):self.s.submit(self.opened(),C,'Vlastní vypracované řešení',now=100000)
    def test_withdraw_owner_only(self):
        aid=self.s.submit(self.opened(),C,'Vlastní vypracované řešení')
        with self.assertRaises(ValueError):self.s.withdraw(aid,D)
        self.s.withdraw(aid,C)
        self.assertEqual(self.s.attempt(aid)['answer'],'')
        with self.assertRaises(ValueError):self.s.grade(aid,B,True,'Ověřeno')
    def test_retire(self):
        cid=self.opened();aid=self.s.submit(cid,C,'Vlastní vypracované řešení')
        with self.assertRaises(ValueError):self.s.retire(cid,D,'Důvod')
        self.s.retire(cid,A,'Ukončeno')
        with self.assertRaises(ValueError):self.s.submit(cid,D,'Vlastní vypracované řešení')
        self.s.grade(aid,B,True,'Ověřeno')
        self.assertEqual(self.s.attempt(aid)['status'],'accepted')
    def test_reopen_database(self):
        cid=self.opened();aid=self.s.submit(cid,C,'Vlastní vypracované řešení')
        self.s.db.close();self.s=Challenges(self.path)
        self.assertEqual(self.s.attempt(aid)['status'],'pending')
    def test_validation(self):
        with self.assertRaises(ValueError):self.s.create(A,'Test','Dlouhé zadání pro studenta.','x','Kritéria hodnocení.','data','beginner')
        with self.assertRaises(ValueError):self.s.submit(self.opened(),C,'x')

    def test_filters_and_private_progress(self):
        cid=self.opened('advanced');self.opened('beginner')
        self.assertEqual([r['id'] for r in self.s.listing('public',topic='data',level='advanced')],[cid])
        self.assertEqual(self.s.listing('public',topic='net'),[])
        aid=self.s.submit(cid,C,'Vlastní vypracované řešení');self.s.grade(aid,B,True,'Ověřeno')
        counts,points,visible=self.s.progress(C)
        self.assertEqual(counts['advanced'],1);self.assertEqual(points,300);self.assertFalse(visible)
