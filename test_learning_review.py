import tempfile,time,unittest
from pathlib import Path
from challenges import Challenges
from learning_review import claim,release,queue,active

A=100000000000000001
B=100000000000000002
C=100000000000000003
D=100000000000000004
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Challenges(Path(self.tmp.name)/'challenges.db')
        cid=self.s.create(A,'Praktická úloha','Ověř funkčnost vlastního návrhu.','Vlastní izolované prostředí.','Popis výsledku a jeho ověření.','dev','beginner')['id']
        self.s.publish(cid,B,True,'Ověřeno')
        self.aid=self.s.submit(cid,C,'Vlastní vypracované řešení')
    def tearDown(self):
        self.s.db.close();self.tmp.cleanup()
    def test_claim_exclusive_and_grade_cleans(self):
        self.assertEqual(queue(self.s,B)[1],1)
        claim(self.s,self.aid,B)
        self.assertEqual(queue(self.s,D)[1],0)
        self.assertEqual(queue(self.s,B,'mine')[1],1)
        with self.assertRaises(ValueError):claim(self.s,self.aid,D)
        with self.assertRaises(ValueError):self.s.grade(self.aid,D,True,'Ověřeno')
        self.s.grade(self.aid,B,True,'Ověřeno')
        self.assertIsNone(active(self.s.db,self.aid))
        self.assertEqual(self.s.attempt(self.aid)['status'],'accepted')
    def test_expiry_and_withdraw(self):
        now=int(time.time())
        claim(self.s,self.aid,B,now=now-1801)
        self.assertEqual(queue(self.s,D)[1],1)
        claim(self.s,self.aid,D,now=now)
        self.assertFalse(release(self.s,self.aid,B))
        self.s.withdraw(self.aid,C)
        self.assertIsNone(active(self.s.db,self.aid))
        self.assertEqual(queue(self.s,D,'mine')[1],0)
