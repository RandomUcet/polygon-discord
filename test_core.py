import json,tempfile,unittest,ast
from pathlib import Path
from core import *
from grant import plan_overwrite,ALLOW
class CoreTests(unittest.TestCase):
    def test_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'state';root.mkdir();roles={k:str(GUILD+1+i) for i,k in enumerate(sorted(ROLE_KEYS))};channels={k:str(GUILD+100+i) for i,k in enumerate(sorted(CHANNEL_KEYS))}
            (root/f'{GUILD}.json').write_text(json.dumps(roles));(root/f'{GUILD}-server.json').write_text(json.dumps({'channels':channels}));r,c=load_install(Path(tmp),GUILD);self.assertEqual(r['Moderator'],int(roles['Moderator']));self.assertEqual(c['general'],int(channels['general']))
            roles['Moderator']=roles['Administrator'];(root/f'{GUILD}.json').write_text(json.dumps(roles));self.assertRaises(ValueError,load_install,Path(tmp),GUILD)
    def test_authorize(self):
        self.assertTrue(authorized(1,1,[],{'Moderator':10},['Moderator']));self.assertTrue(authorized(2,1,[10],{'Moderator':10},['Moderator']));self.assertFalse(authorized(2,1,[11],{'Moderator':10},['Moderator']))
    def test_topic(self):
        self.assertEqual(parse_ticket(ticket_topic(GUILD,'safety')),(GUILD,'safety'));self.assertIsNone(parse_ticket('POLYGON-TICKET:v1:42:safety'));self.assertIsNone(parse_ticket(f'{TOPIC}{GUILD}:invalid'));self.assertIsNone(parse_ticket(ticket_topic(GUILD,'support')+'!'))
    def test_stats(self):
        self.assertIn('~0',stat_names(0,0)['members']);self.assertIn('—',stat_names(None,None)['online']);self.assertIn('~12',stat_names(22,12)['online'])
    def test_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'state.json';s=State(p,GUILD);s.put('panel',GUILD+1);self.assertEqual(State(p,GUILD).get('panel'),GUILD+1);self.assertRaises(ValueError,State,p,GUILD+2)
    def test_scoped_acl(self):
        o=plan_overwrite({'allow':str(1<<15),'deny':str(ALLOW|1<<17)});self.assertEqual(int(o['allow']),ALLOW|1<<15);self.assertEqual(int(o['deny']),1<<17);self.assertEqual(o,plan_overwrite(o))
    def test_syntax(self):
        for p in Path(__file__).parent.glob('*.py'):ast.parse(p.read_text())
if __name__=='__main__':unittest.main()
