import unittest
from core import GUILD
from scripts.compact_legacy_roles import candidates,eligible_dependencies
class CompactLegacyTests(unittest.TestCase):
    def row(self,key,name,id,holders=0):
        return dict(key=key,name=name,id=id,holders=holders,managed=False,permission_mask=0,acl=[])
    def test_styled_empty_and_assigned(self):
        rows=[self.row('Alumni','✦ Alumni',2),self.row('── TEAMS ──','━━・TEAMS・━━',3,2),self.row('Mentor','✦ Mentor',4)]
        ready,skip=candidates(dict(guild=GUILD,read_only=True,membership_complete=True,roles=rows),{'Alumni':2,'── TEAMS ──':3,'Mentor':4})
        self.assertEqual([r['key'] for r in ready],['Alumni'])
        self.assertEqual([r['key'] for r in skip],['── TEAMS ──'])
    def test_only_own_role_map_reference_allowed(self):
        row={'key':'Alumni','id':2}
        dep={'id':2,'maps':[{'file':'roles','path':'Alumni'}],'db_reference_locations':0}
        self.assertEqual(eligible_dependencies([row],{'complete':True,'objects':[dep]})[0],[row])
        dep['maps'].append({'file':'runtime','path':'objects.example'})
        self.assertEqual(eligible_dependencies([row],{'complete':True,'objects':[dep]})[0],[])
