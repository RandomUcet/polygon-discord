import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from guard_links import domain,hosts,matches
from guard import Guard
from desk import Desk
from moderation import Moderation
from audit_stream import AuditStream
A=100000000000000001
B=A+1
CH=A+2
M=A+3
class HostTests(unittest.TestCase):
    def test_exact_and_subdomain(self):
        self.assertEqual(matches('https://bad.example/x https://a.bad.example/',['bad.example']),{'bad.example','a.bad.example'})
    def test_no_substring_match(self):
        self.assertEqual(matches('https://notbad.example https://bad.example.good.example/',['bad.example']),set())
    def test_destination_not_path_query_or_userinfo(self):
        self.assertEqual(matches('https://good.example/bad.example?url=bad.example https://bad.example@good.example/',['bad.example']),set())
        self.assertEqual(matches('https://good.example@bad.example/',['bad.example']),{'bad.example'})
    def test_normalization(self):
        self.assertEqual(domain('BÜCHER.example.'),'xn--bcher-kva.example')
        self.assertEqual(matches('HTTPS://BÜCHER.example./',['xn--bcher-kva.example']),{'xn--bcher-kva.example'})
    def test_markdown_and_ports(self):
        self.assertEqual(hosts('[label](https://bad.example:443/a) <http://good.example>'),{'bad.example','good.example'})
    def test_reject_invalid_entries(self):
        for v in ('https://bad.example','bad.example/path','bad.example:443','bad.example?x=1','127.0.0.1','localhost','*.bad.example',' bad.example','bad..example','bad.example\\x','bad.example@other.example'):
            with self.subTest(v=v):
                with self.assertRaises(ValueError):domain(v)
    def test_unsupported_content(self):
        self.assertEqual(hosts('bad.example www.bad.example ftp://bad.example http://127.0.0.1 http://bad.example:99999'),set())
    def test_bounded_hosts(self):
        self.assertEqual(len(hosts(' '.join(f'https://x{i}.example' for i in range(100)))),50)
class LinkGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db');self.a=AuditStream(self.m,self.d);self.a.start()
        self.now=0
        self.g=Guard(self.a,monotonic=lambda:self.now)
        self.g.domain_change('bad.example',True,B)
    def tearDown(self):
        self.m.db.close();self.d.db.close();self.tmp.cleanup()
    def enable(self):self.g.configure('links',True,1,1,B)
    def test_default_off(self):
        self.assertIsNone(self.g.link_message(A,CH,M,[],'https://bad.example'))
    def test_incident_no_content(self):
        self.enable()
        cid=self.g.link_message(A,CH,M,[],'PRIVATE https://bad.example/SECRET?token=SECRET')
        r=self.g.get(cid)
        self.assertEqual((r['rule'],r['observed']),('links',1))
        self.assertNotIn('SECRET',str(r));self.assertNotIn('bad.example',str(self.a.due()))
        self.assertEqual(r['state'],'open')
        self.assertIsNone(self.g.automatic_warning(cid,B,[],CH))
    def test_cooldown(self):
        self.enable();self.assertIsNotNone(self.g.link_message(A,CH,M,[],'https://bad.example'))
        self.assertIsNone(self.g.link_message(A,CH,M+1,[],'https://bad.example'))
        self.now=61
        self.assertIsNotNone(self.g.link_message(A,CH,M+2,[],'https://bad.example'))
    def test_exemption_and_pause(self):
        self.enable();self.g.exempt('role',B,True,A)
        self.assertIsNone(self.g.link_message(A,CH,M,[B],'https://bad.example'))
        self.a.pause()
        self.assertIsNone(self.g.link_message(A,CH,M,[],'https://bad.example'))
    def test_domain_removal_and_persistence(self):
        self.enable();self.g.domain_change('BAD.example.',False,B)
        self.assertEqual(Guard(self.a).domains(),[])
        self.assertIsNone(self.g.link_message(A,CH,M,[],'https://bad.example'))
    def test_limit_and_no_auto_warning(self):
        with patch('guard.MAX_DOMAINS',1):
            with self.assertRaises(ValueError):self.g.domain_change('other.example',True,B)
        with self.assertRaises(ValueError):self.g.reaction('links','warning',B)

    def test_same_message_is_not_reported_again_after_restart_or_edit(self):
        self.enable()
        cid=self.g.link_message(A,CH,M,[],'https://bad.example/a')
        self.assertIsNotNone(cid)
        self.now=61
        self.assertIsNone(self.g.link_message(A,CH,M,[],'https://bad.example/b'))
        other=Guard(self.a,monotonic=lambda:self.now)
        self.assertIsNone(other.link_message(A,CH,M,[],'https://bad.example/c'))
        self.assertIsNotNone(other.link_message(A,CH,M+1,[],'https://bad.example/c'))
    def test_classify_links_invites_and_suspicious_indicators(self):
        from guard_links import classify_links
        res=classify_links('Join discord.gg/test123 or http://192.0.2.1/phish and https://bit.ly/abc and https://xn--bcher-kva.example/',['bad.example'],check_invites=True,check_suspicious=True)
        self.assertEqual(res['invites'],1)
        self.assertEqual(res['suspicious'],{'ip_literal','shortener','punycode_idn'})
    def test_invite_rule_off_by_default_and_deduplicated(self):
        self.assertIsNone(self.g.invite_message(A,CH,M,[],'discord.gg/secretcode'))
        self.g.configure('invites',True,1,1,B)
        cid=self.g.invite_message(A,CH,M,[],'discord.gg/secretcode')
        self.assertIsNotNone(cid)
        self.assertNotIn('secretcode',str(self.g.get(cid)))
        self.now=61
        self.assertIsNone(self.g.invite_message(A,CH,M,[],'discord.gg/secretcode'))
