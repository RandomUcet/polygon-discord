import tempfile,unittest
from pathlib import Path
from challenges import Challenges
from learning_drills import DRILLS,exercise,record,progress
class DrillTests(unittest.TestCase):
    def test_all_variants(self):
        for kind in DRILLS:
            for n in range(192):
                task,labels,expected,explanation=exercise(kind,n)
                self.assertEqual(len(labels),len(expected))
                self.assertTrue(task and explanation and all(expected))
    def test_results_persist_without_awarding_points(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'challenges.sqlite3';s=Challenges(p);uid=100000000000000001
            expected=exercise('subnet',42)[2]
            rows,_=record(s,uid,'subnet',42,expected)
            self.assertTrue(all(r[1] for r in rows))
            record(s,uid,'subnet',42,['wrong']*3)
            s.db.close();s=Challenges(p)
            self.assertEqual(progress(s,uid)['subnet']['completed'],1)
            self.assertEqual(progress(s,uid)['subnet']['attempts'],2)
            self.assertEqual(s.progress(uid)[1],0)
            s.db.close()
