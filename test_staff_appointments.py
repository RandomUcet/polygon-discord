import unittest
from types import SimpleNamespace as S
import discord
from staff_appointments import plan_role,POSITIONS
class AppointmentPolicyTests(unittest.TestCase):
    def setUp(self):
        def role(id,name,position,**kw):return S(id=id,name=name,position=position,managed=False,permissions=discord.Permissions(**kw))
        self.roles={1:role(1,'@everyone',0),2:role(2,'Community Manager',2,moderate_members=True),3:role(3,'bot',5,manage_roles=True)}
    def test_manager_allowed_no_other_role(self):
        self.assertEqual(plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set()).id,2)
        self.assertNotIn('Community',POSITIONS)
        self.assertNotIn('Administrator',POSITIONS)
    def test_privilege_and_hierarchy(self):
        self.roles[2].permissions=discord.Permissions(administrator=True)
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set())
        self.roles[2].permissions=discord.Permissions.none();self.roles[2].position=9
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set())
    def test_unknown_role_and_duplicate_mapping(self):
        with self.assertRaises(ValueError):plan_role({'Community Manager':2,'Other':2},'Community Manager',self.roles,{3},1,set())
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,{99})
