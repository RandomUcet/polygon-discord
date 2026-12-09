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
    def test_lab_pause_persists_and_preserves_existing_requests(self):
        from challenges import LAB_ENVS
        env=next(iter(LAB_ENVS))
        self.assertTrue(self.s.lab_enabled())
        request=self.s.create_lab_request(C,env,'Vlastní izolovaný vzdělávací experiment',24)
        self.s.set_lab_enabled(False,A)
        with self.assertRaises(ValueError):self.s.create_lab_request(D,env,'Vlastní izolovaný vzdělávací experiment',24)
        with self.assertRaises(ValueError):self.s.review_lab_request(request['id'],B,True,'Ověřeno')
        self.assertEqual(self.s.lab_request(request['id'])['status'],'pending')
        self.s.db.close();self.s=Challenges(self.path)
        self.assertFalse(self.s.lab_enabled())
        self.s.set_lab_enabled(True,A)
        self.assertEqual(self.s.review_lab_request(request['id'],B,True,'Ověřeno')['status'],'approved')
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
    def test_prerequisites_learning_paths_and_revise(self):
        from challenges import CylabCtfBoundary
        c1=self.s.create(A,'Základ sítí','Analyzuj lokální síťové rozhraní a trasy.','Pouze vlastní VM.','Ověřitelný výstup ip route.','net','beginner',path='net_ops')['id']
        self.s.publish(c1,B,False,'Doplň detaily')
        rev=self.s.revise(c1,A,'Základ sítí v2','Analyzuj lokální síťové rozhraní, DNS a trasy.','Pouze vlastní VM.','Ověřitelný výstup ip route.')
        self.assertEqual((rev['status'],rev['revision']),('draft',2))
        self.s.publish(c1,B,True,'Schváleno')
        c2=self.s.create(A,'Pokročilé směrování','Nastav izolované směrování ve dvou síťových jmenných prostorech.','Pouze lokální netns.','Funkční ping mezi netns.','net','intermediate',prerequisite=c1,path='net_ops',external_platform='cylab_ctf',external_ref='cylab:net-02')['id']
        self.s.publish(c2,B,True,'Schváleno')
        # Prerequisite blocks c2 until c1 is solved.
        with self.assertRaises(ValueError):self.s.submit(c2,C,'Pokus bez prerekvizity.')
        p0=self.s.path_progress(C,'net_ops')[0]
        self.assertEqual((p0['solved'],p0['total'],p0['next']['id']),(0,2,c1))
        a1=self.s.submit(c1,C,'Kompletní řešení první výzvy.');self.s.grade(a1,B,True,'Skvělé')
        p1=self.s.path_progress(C,'net_ops')[0]
        self.assertEqual((p1['solved'],p1['next']['id']),(1,c2))
        a2=self.s.submit(c2,C,'Kompletní řešení druhé výzvy.');self.assertGreater(a2,0)
        b=CylabCtfBoundary.status()
        self.assertFalse(b['enabled']);self.assertEqual(b['state'],'disabled_missing_contract')
    def test_open_lab_resource_requests(self):
        cid=self.opened()
        r1=self.s.create_lab_request(C,'sandbox','Potřebuji čistý Linux sandbox pro procvičení síťových úloh.',24,cid)
        r2=self.s.create_lab_request(C,'network','Testování směrování mezi třemi kontejnery v izolaci.',12)
        with self.assertRaises(ValueError):
            self.s.create_lab_request(C,'ad_lab','Třetí souběžná žádost by měla být odmítnuta.',12)
        with self.assertRaises(ValueError):self.s.review_lab_request(r1['id'],C,True,'Sám sobě')
        approved=self.s.review_lab_request(r1['id'],B,True,'Připraveno k předání operátorovi CYLAB.')
        self.assertEqual(approved['status'],'approved')
        withdrawn=self.s.withdraw_lab_request(r2['id'],C)
        self.assertEqual(withdrawn['status'],'withdrawn')

    def test_published_path_remains_solvable_and_approval_is_revision_bound(self):
        base=self.create()
        next_id=self.s.create(A,'Navazující úloha','Vysvětli postup zpracování vlastního vzorku.','Pouze vlastní lokální data.','Ověřitelné vysvětlení výsledku.','data','advanced',prerequisite=base)['id']
        with self.assertRaises(ValueError):self.s.publish(next_id,B,True,'Ověřeno')
        self.s.publish(base,B,True,'Ověřeno')
        self.s.publish(next_id,B,False,'Doplň')
        self.s.revise(next_id,A,'Upravená úloha','Vysvětli postup zpracování vlastního vzorku.','Pouze vlastní lokální data.','Ověřitelné vysvětlení výsledku.')
        with self.assertRaises(ValueError):self.s.publish(next_id,B,True,'Ověřeno',expected=1)
        self.s.publish(next_id,B,True,'Ověřeno',expected=2)
        with self.assertRaises(ValueError):self.s.retire(base,A,'Uzavřeno')
