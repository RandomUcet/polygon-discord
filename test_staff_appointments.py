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

    def test_project_and_recognition_roles_have_no_global_permissions(self):
        for key in ('Founder','Directorate','Mentor','ACL · Internal','ACL · CYRIS','ACL · EXCON','ACL · Beta Testing'):
            self.assertIn(key,POSITIONS)
            self.roles[2].name=key
            self.roles[2].permissions=discord.Permissions.none()
            self.assertEqual(plan_role({key:2},key,self.roles,{3},1,set()).id,2)
            self.roles[2].permissions=discord.Permissions(ban_members=True)
            with self.assertRaises(ValueError):plan_role({key:2},key,self.roles,{3},1,set())
    def test_moderator_cannot_inherit_event_privilege(self):
        self.roles[2].name='Moderator'
        self.roles[2].permissions=discord.Permissions(manage_events=True)
        with self.assertRaises(ValueError):plan_role({'Moderator':2},'Moderator',self.roles,{3},1,set())
    def test_acl_report_shows_exact_allow_deny(self):
        from staff_appointments import acl_report
        report=acl_report([(42,1024,2048)])
        self.assertIn('42',report)
        self.assertIn('view_channel',report)
        self.assertIn('send_messages',report)
        self.assertIn('mask 2048',report)
