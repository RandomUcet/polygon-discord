import unittest
from types import SimpleNamespace
import discord
from scripts.community_reform import PUBLIC_LAYOUT,REDIRECTS,KEEP,BASE_MOD,MANAGER,NEVER_MANAGER,PRIVATE_KEYS,channel_plan,role_plan
from core import PUBLISH

class CommunityReformTests(unittest.TestCase):
    def test_public_topology_preserves_publishers_and_has_no_redirect_cycles(self):
        self.assertEqual(len(KEEP),17)
        self.assertEqual(len(REDIRECTS),11)
        self.assertFalse(KEEP & REDIRECTS.keys())
        self.assertTrue(set(PUBLISH)<=KEEP)
        self.assertTrue(set(REDIRECTS.values())<=KEEP|{'panel'})
        self.assertFalse(PRIVATE_KEYS & (KEEP|REDIRECTS.keys()))
    def test_manager_has_moderator_capabilities_without_platform_administration(self):
        self.assertTrue(BASE_MOD < MANAGER)
        self.assertFalse(MANAGER & NEVER_MANAGER)
        self.assertIn('moderate_members',MANAGER)
    def test_plan_never_adopts_unknown_objects_or_deletes(self):
        mapped={'general':1,'discussion':2,'support':3}
        channels={i:SimpleNamespace(id=i,name=str(i)) for i in (1,2,3,99)}
        result=channel_plan(mapped,{},channels)
        by_key={x['key']:x for x in result['mapped_public']}
        self.assertEqual(by_key['discussion']['status'],'archive_candidate')
        self.assertEqual(by_key['support']['status'],'blocked_missing_endpoint')
        self.assertEqual(result['unmapped_channel_count'],1)
        self.assertEqual(result['delete_count'],0)
        self.assertNotIn(99,[x['id'] for x in result['mapped_public']])
    def test_role_plan_reports_missing_and_unexpected_profile_permissions(self):
        roles={1:SimpleNamespace(id=1,position=10,managed=False,permissions=discord.Permissions.none()),
               2:SimpleNamespace(id=2,position=5,managed=False,permissions=discord.Permissions(manage_events=True)),
               3:SimpleNamespace(id=3,position=3,managed=False,permissions=discord.Permissions.none()),
               4:SimpleNamespace(id=4,position=1,managed=False,permissions=discord.Permissions(manage_roles=True))}
        result=role_plan({'Administrator':1,'Community Manager':2,'Moderator':3,'Community':4},roles,{})
        self.assertTrue(result['hierarchy_position_ok'])
        self.assertIn('moderate_members',result['governance'][1]['add'])
        self.assertEqual(result['profile_findings'][0]['issues'],['nonzero_global_permissions'])
        self.assertFalse(role_plan({},roles,{})['hierarchy_position_ok'])
