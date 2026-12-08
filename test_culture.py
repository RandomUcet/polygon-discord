import tempfile,unittest
from pathlib import Path
from culture import Culture
class CultureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'culture.sqlite3';self.c=Culture(self.path)
    def tearDown(self):
        self.c.db.close();self.tmp.cleanup()
    def add(self,author=1,consent=True):
        return self.c.submit(author,'lab','Nový workshop','Praktické ukázky virtualizace pro členy.',False,consent)
    def opened(self):
        r=self.add();self.c.review(r['id'],2,True,'Vhodné k hlasování');return r['id']
    def test_consent(self):
        with self.assertRaises(ValueError):self.add(consent=False)
        self.assertEqual(self.c.listing('mine',author=1),[])
    def test_pending_private(self):
        r=self.add();self.assertEqual(self.c.listing('public'),[])
        self.assertEqual(self.c.listing('pending')[0]['id'],r['id'])
    def test_no_self_approval(self):
        r=self.add()
        with self.assertRaises(ValueError):self.c.review(r['id'],1,True,'Důvod')
    def test_return(self):
        r=self.add();self.c.review(r['id'],2,False,'Doplň přínos')
        self.assertEqual(self.c.listing('public'),[])
        self.assertEqual(self.c.get(r['id'])['status'],'returned')
    def test_vote_change_and_remove(self):
        p=self.opened();self.c.vote(p,3,'yes');self.c.vote(p,3,'no')
        self.assertEqual(self.c.counts(p),{'yes':0,'no':1,'abstain':0})
        self.c.vote(p,4,'abstain');self.c.vote(p,3,'remove')
        self.assertEqual(self.c.counts(p),{'yes':0,'no':0,'abstain':1})
    def test_pending_votes_denied(self):
        r=self.add()
        with self.assertRaises(ValueError):self.c.vote(r['id'],3,'yes')
    def test_decision_lifecycle(self):
        p=self.opened()
        with self.assertRaises(ValueError):self.c.decide(p,2,'implemented','Hotovo')
        with self.assertRaises(ValueError):self.c.decide(p,1,'review','Důvod')
        self.c.decide(p,2,'review','Posouzení')
        with self.assertRaises(ValueError):self.c.vote(p,3,'yes')
        self.c.decide(p,2,'accepted','Přínos');self.c.decide(p,2,'implemented','Hotovo')
        self.assertEqual(self.c.get(p)['status'],'implemented')
    def test_withdraw_removes_text_and_votes(self):
        p=self.opened();self.c.vote(p,3,'yes')
        with self.assertRaises(ValueError):self.c.withdraw(p,3)
        self.c.withdraw(p,1)
        self.assertEqual(self.c.get(p)['body'],'')
        self.assertEqual(sum(self.c.counts(p).values()),0)
        self.assertEqual(self.c.listing('public'),[])
    def test_pending_limit(self):
        for _ in range(3):self.add()
        with self.assertRaises(ValueError):self.add()
    def test_daily_limit(self):
        for _ in range(5):
            r=self.add();self.c.withdraw(r['id'],1)
        with self.assertRaises(ValueError):self.add()
    def test_persistence(self):
        p=self.opened();self.c.vote(p,3,'yes');self.c.db.close();self.c=Culture(self.path)
        self.assertEqual(self.c.counts(p)['yes'],1)
        self.assertEqual(self.c.get(p)['status'],'open')
    def test_invalid_vote(self):
        p=self.opened()
        with self.assertRaises(ValueError):self.c.vote(p,3,'other')

    def test_staff_hide_stops_votes_and_public_discovery(self):
        p=self.opened();self.c.vote(p,3,'yes')
        with self.assertRaises(ValueError):self.c.hide(p,1,'Důvod')
        self.c.hide(p,2,'Porušení pravidel')
        self.assertEqual(self.c.listing('public'),[])
        self.assertEqual(self.c.get(p)['status'],'hidden')
        with self.assertRaises(ValueError):self.c.vote(p,3,'no')
        self.assertEqual(self.c.counts(p)['yes'],1)
    def test_revise_returned_proposal_under_same_id(self):
        p=self.c.submit(1,'education','Nový workshop','Detailní popis komunitního workshopu pro začátečníky.',True,True)['id']
        self.c.review(p,2,False,'Upřesni délku a cílovou skupinu.')
        self.assertEqual(self.c.get(p)['status'],'returned')
        with self.assertRaises(ValueError):self.c.revise(p,2,'Cizí','Pokus cizího uživatele o úpravu.',True,True)
        rev=self.c.revise(p,1,'Nový workshop (90 min)','Upřesněný popis komunitního workshopu pro začátečníky.',False,True)
        self.assertEqual((rev['id'],rev['status'],rev['credit']),(p,'pending',0))
