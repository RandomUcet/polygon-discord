import unittest
from types import SimpleNamespace as S
import discord
from scripts.prune_inventory import role_inventory,KEEP_ROLES
class PruneInventoryTests(unittest.TestCase):
    def test_role_dependencies_and_protected_roles(self):
        def role(i,name):return S(id=i,name=name,managed=False,permissions=discord.Permissions.none())
        roles={1:role(1,'Infrastructure'),2:role(2,'Legacy'),3:role(3,'Unused'),4:role(4,'Assigned')}
        report=role_inventory({r.name:r.id for r in roles.values()},roles,{}, {'complete':True,'counts':{4:1}}, {'prompts':[]},{'Legacy':['bot.py']})
        self.assertIn('Infrastructure',KEEP_ROLES)
        self.assertEqual({x['key']:x['status'] for x in report},{'Assigned':'review_dependencies','Legacy':'review_dependencies','Unused':'candidate_for_review'})
        report=role_inventory({'Unused':3},roles,{}, {'complete':False,'counts':{}},None,{})
        self.assertIn('membership_unverified',report[0]['findings'])
        self.assertIn('onboarding_unverified',report[0]['findings'])
