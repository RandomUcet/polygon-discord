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

    def test_partial_resume_only_original_remaining_roles(self):
        from scripts.compact_legacy_roles import review_previous
        rows=[{'key':'Alumni','id':2},{'key':'Cryptography','id':3}]
        j={'plan':{'guild':GUILD,'scope':'unassigned-legacy-role-retirement-v1','rows':rows},
           'original_map':{'Alumni':'2','Cryptography':'3','Other':'4'},
           'steps':[{'key':'Alumni','id':2,'status':'reconciled'},{'key':'Cryptography','id':3,'status':'pending'}]}
        report={'guild':GUILD,'read_only':True,'membership_complete':True,'roles':[{'id':3},{'id':4}]}
        self.assertEqual(review_previous(j,report,{'Cryptography':3,'Other':4}),({3},['Alumni']))
        with self.assertRaises(ValueError):review_previous(j,{**report,'roles':[{'id':4}]},{'Cryptography':3,'Other':4})
        with self.assertRaises(ValueError):review_previous(j,report,{'Cryptography':3,'Other':5})
        with self.assertRaises(ValueError):review_previous(j,{**report,'roles':[{'id':2},{'id':3}]},{'Cryptography':3,'Other':4})
