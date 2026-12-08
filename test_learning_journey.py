import tempfile,unittest
from pathlib import Path
from challenges import Challenges
from challenge_catalog import install
from learning_journey import snapshot,set_focus,report
from learning_practice import record as practice,QUESTIONS
from learning_drills import record as drill,exercise,DRILLS
class JourneyTests(unittest.TestCase):
    def test_evidence_and_private_focus(self):
        with tempfile.TemporaryDirectory() as d:
            s=Challenges(Path(d)/'challenges.db')
            try:
                a,b,c=100000000000000001,100000000000000002,100000000000000003
                install(s,a,b)
                self.assertEqual(snapshot(s,c)['milestones'],[])
                set_focus(s,c,'net_ops')
                self.assertEqual(snapshot(s,c)['focus'],'net_ops')
                self.assertIsNone(snapshot(s,b)['focus'])
                for k,qs in QUESTIONS.items():practice(s,c,k,[q[2] for q in qs])
                for k in DRILLS:drill(s,c,k,42,exercise(k,42)[2])
                data=snapshot(s,c)
                self.assertEqual({k for k,_ in data['milestones']},{'all_practice','all_drills'})
                self.assertEqual(data['points'],0)
                for _ in range(3):
                    nxt=s.path_progress(c,'net_ops')[0]['next']
                    aid=s.submit(nxt['id'],c,'Vlastní vypracované řešení');s.grade(aid,b,True,'Ověřeno')
                data=snapshot(s,c)
                self.assertIn('net_ops',{k for k,_ in data['milestones']})
                self.assertEqual(data['accepted'],3)
                self.assertNotIn(str(c),report(data))
                set_focus(s,c,None);self.assertIsNone(snapshot(s,c)['focus'])
            finally:s.db.close()
