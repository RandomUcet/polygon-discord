import tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from desk import Desk
from editorial import Editorial
from knowledge import Knowledge
from culture import Culture
from events import Events
from challenges import Challenges
from voice import VoiceRooms
from intelligence import Intelligence,period
G=100000000000000000
A=G+1
B=G+2
C=G+3
class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.stores=[Desk(p/'desk.db'),Editorial(p/'editorial.db'),Knowledge(p/'knowledge.db'),Culture(p/'culture.db'),Events(p/'events.db'),Challenges(p/'challenges.db'),VoiceRooms(p/'voice.db')]
        self.d,self.a,self.k,self.c,self.e,self.ch,self.v=self.stores
        self.s=Intelligence(*self.stores)
    def tearDown(self):
        for s in self.stores:s.db.close()
        self.tmp.cleanup()
    def solve(self,uid=A):
        r=self.ch.create(B,'Práce s daty','Vysvětli postup zpracování vlastních dat.','Vlastní izolované prostředí.','Ověřitelné vysvětlení výsledku.','data','beginner')
        self.ch.publish(r['id'],C,True,'Ověřeno')
        aid=self.ch.submit(r['id'],uid,'Vlastní vypracované řešení')
        self.ch.grade(aid,C,True,'Ověřeno')
        with self.ch.db:self.ch.db.execute('UPDATE attempts SET reviewed=100 WHERE id=?',(aid,))
        return aid
    def test_calendar_boundaries(self):
        now=datetime(2026,12,7,10,tzinfo=timezone.utc)
        self.assertEqual(period(2024,2,now),(1706745600,1709251200))
        self.assertEqual(period(2026,12,now)[1],int(now.timestamp())+1)
        self.assertEqual(period(2025,0,now),(1735689600,1767225600))
        for year,month in [(2027,0),(2026,13),(1999,0)]:
            with self.assertRaises(ValueError):period(year,month,now)
    def test_empty_real_zero(self):
        self.assertTrue(all(v==0 for v in self.s.aggregate(0,200).values()))
        self.assertTrue(all(v==0 for v in self.s.personal(A,0,200).values()))
        self.assertTrue(all(v==0 for v in self.s.operations().values()))
    def test_own_solutions_only_and_exclusive_end(self):
        self.solve(A);self.solve(G+4)
        self.assertEqual(self.s.personal(A,100,101)['solutions'],1)
        self.assertEqual(self.s.personal(A,0,100)['solutions'],0)
        self.assertEqual(self.s.aggregate(100,101)['accepted_solutions'],2)
    def test_derived_awards_no_role_reward(self):
        self.solve()
        awards={x['key']:x for x in self.s.achievements(A)}
        self.assertTrue(awards['first']['earned']);self.assertFalse(awards['practice']['earned'])
        self.assertEqual(self.ch.scoreboard(),[])
        self.assertFalse(any(x['earned'] for x in self.s.achievements(G+4)))
    def test_article_creation_cohort_not_publish_time(self):
        r=self.a.submit('brief',A,'Nadpis','Text','https://example.org/article',now=100)
        self.a.review(r['id'],B,True,now=200)
        self.a.claim(r['id'],now=200);self.a.finish(r['id'],G+10,G+11)
        self.assertEqual(self.s.aggregate(100,101)['articles_created_published'],1)
        self.assertEqual(self.s.aggregate(200,201)['articles_created_published'],0)
    def test_registrations_are_not_attendance(self):
        eid=self.e.create(A,'workshop','Linux','Program','Online',200,300,1,now=100)['id']
        self.e.publish(eid,B,now=100);self.e.join(eid,C,now=100);self.e.join(eid,G+4,now=100)
        self.assertEqual(self.s.aggregate(200,201)['confirmed_registrations_finished'],0)
        self.e.close(eid,A,'finished','Hotovo',now=300)
        self.assertEqual(self.s.aggregate(200,201)['confirmed_registrations_finished'],1)
        self.assertEqual(self.s.personal(G+4,200,201)['registrations'],0)
    def test_backlog_separates_uncertain(self):
        self.a.submit('brief',A,'Nadpis','Text','https://example.org/article',now=100)
        self.v.reserve(A)
        self.assertEqual(self.s.operations()['editorial_pending'],1)
        self.assertEqual(self.s.operations()['voice_reservations'],1)
    def test_missing_table_not_silently_zero(self):
        import sqlite3
        with self.ch.db:self.ch.db.execute('DROP TABLE attempts')
        with self.assertRaises(sqlite3.Error):self.s.aggregate(0,200)

    def detailed_fixture(self):
        from moderation import Moderation
        from audit_stream import AuditStream
        from guard import Guard
        from guard_containment import Containment
        from opportunities import Opportunities
        m=Moderation(Path(self.tmp.name)/'moderation.db');self.stores.append(m)
        a=AuditStream(m,self.d);a.start()
        g=Guard(a);Containment(g);Opportunities(self.e)
        self.s.moderation=m
        return m,g
    def test_expanded_backlog_and_legacy_digest_contract(self):
        m,g=self.detailed_fixture()
        self.assertTrue(all(v==0 for group in self.s.operations_detail().values() for v in group.values()))
        self.assertEqual(len(self.s.operations()),9)
        r=m.create(A,B,'warning',0,'Test')
        m.appeal(r['id'],A,'Test')
        m.create(C,B,'timeout',5,'Test')
        self.assertEqual(self.s.operations_detail()['moderation']['appeals'],1)
        self.assertEqual(self.s.operations_detail()['moderation']['uncertain'],1)
        self.assertEqual(self.s.moderation_backlog(B)['appeals'],0)
        self.assertEqual(self.s.moderation_backlog(A)['appeals'],0)
        self.assertEqual(self.s.moderation_backlog(G+9)['appeals'],1)
        m.decide(r['id'],C,True,'Oprava')
        self.assertEqual(self.s.operations_detail()['moderation']['remedies'],1)
        self.assertEqual(self.s.moderation_backlog(B)['remedies'],0)
        m.complete_remedy(r['id'],C,'warning_invalidated','Oprava')
        self.assertEqual(self.s.operations_detail()['moderation']['remedies'],0)
    def test_guard_counts_exclude_own_signal(self):
        m,g=self.detailed_fixture()
        g.configure('mentions',True,3,1,B)
        g.message(A,G+8,G+10,[],3)
        g.message(C,G+8,G+11,[],3)
        self.assertEqual(self.s.moderation_backlog()['incidents'],2)
        self.assertEqual(self.s.moderation_backlog(A)['incidents'],1)
    def test_missing_extended_schema_not_zero(self):
        import sqlite3
        m,g=self.detailed_fixture()
        with m.db:m.db.execute('DROP TABLE guard_containment')
        with self.assertRaises(sqlite3.Error):self.s.operations_detail()
