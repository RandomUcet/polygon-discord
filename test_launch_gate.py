import unittest
from types import SimpleNamespace as S
import discord
from launch_gate import public_plan
from topology_migration import KEEP
from verification_grant import VIEW

class PublicLaunchTests(unittest.TestCase):
    def fixture(self):
        roles={1:S(permissions=discord.Permissions(view_channel=True)),10:S(permissions=discord.Permissions.none(),managed=False,position=1),11:S(permissions=discord.Permissions.none())}
        cm={k:100+i for i,k in enumerate(sorted(KEEP))}
        sm={'panel':200}
        channels={v:S(id=v,guild=S(id=1),name=k,_overwrites=[]) for k,v in {**cm,**sm}.items()}
        return roles,cm,sm,channels
    def test_public_gate_only_changes_mapped_channels(self):
        roles,cm,sm,channels=self.fixture()
        private=S(id=999,guild=S(id=1),name='audit',_overwrites=[S(id=1,allow=0,deny=VIEW,is_role=lambda:True,is_member=lambda:False)])
        channels[999]=private
        policy,changes,expected=public_plan(1,99,{'Community':10,'Moderator':11},cm,sm,roles,channels,55)
        self.assertNotIn(999,{x[0] for x in changes})
        self.assertEqual(expected[cm['welcome']],(True,False))
        self.assertEqual(expected[sm['panel']],(True,True))
        self.assertEqual(expected[cm['general']],(False,True))
        self.assertEqual(expected[cm['labaccess']],(False,False))
        self.assertEqual(policy.checked_acl()[cm['general']],(VIEW,0))
    def test_refuses_unmapped_public_channel_without_touching_it(self):
        roles,cm,sm,channels=self.fixture()
        channels[999]=S(id=999,guild=S(id=1),name='unknown',_overwrites=[])
        with self.assertRaisesRegex(ValueError,'mimo známou mapu'):public_plan(1,99,{'Community':10},cm,sm,roles,channels,55)
