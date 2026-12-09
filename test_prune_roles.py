import unittest
from core import GUILD
from scripts.prune_roles import targets,OBSOLETE,SEPARATORS
class RoleRetirementTests(unittest.TestCase):
    def row(self,key,i,holders=0):
        return {'key':key,'id':i,'name':key,'holders':holders,'acl_channels':[],
                'findings':['source_reference']+(['assigned_to_members'] if holders else [])}
    def report(self,rows):
        return {'guild':GUILD,'read_only':True,'member_inventory_complete':True,'role_candidates':rows}
    def test_exact_allowlist_and_retention(self):
        self.assertEqual(len(OBSOLETE),39)
        self.assertEqual(len(SEPARATORS),8)
        rows=[self.row('Lab Builder',1,1),self.row('Alumni',2),self.row('── TEAMS ──',3,2),self.row('Partner',4)]
        self.assertEqual([x['key'] for x in targets(self.report(rows),{'Partner':4},False)],['Alumni'])
        self.assertEqual([x['key'] for x in targets(self.report(rows),{'Partner':4},True)],['Alumni','── TEAMS ──'])
    def test_acl_and_alias_fail_closed(self):
        row=self.row('Alumni',2);row['acl_channels']=[9]
        with self.assertRaises(ValueError):targets(self.report([row]),{},False)
        with self.assertRaises(ValueError):targets(self.report([self.row('Alumni',2)]),{'other':2},False)
    def test_no_assigned_non_decorative_removal(self):
        self.assertEqual(targets(self.report([self.row('Alumni',2,1)]),{},True),[])
