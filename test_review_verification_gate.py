import unittest
from types import SimpleNamespace as S
import discord
from topology_migration import KEEP
from scripts.review_verification_gate import review

class ReviewVerificationGateTests(unittest.TestCase):
    def test_detects_public_bypass_and_missing_onboarding(self):
        gid=1;cid=10
        roles={gid:S(permissions=discord.Permissions(view_channel=True)),cid:S(permissions=discord.Permissions.none(),managed=False,position=1)}
        cm={k:100+i for i,k in enumerate(sorted(KEEP))}
        sm={'panel':200}
        channels={v:S(id=v,guild=S(id=gid),name=k,type=discord.ChannelType.text,_overwrites=[]) for k,v in {**cm,**sm}.items()}
        channels[300]=S(id=300,guild=S(id=gid),name='other',type=discord.ChannelType.text,_overwrites=[])
        out=review(gid,99,{'Community':cid},cm,sm,roles,channels,None)
        self.assertTrue(any(x.startswith('general:') for x in out['blockers']))
        self.assertFalse(out['onboarding_available'])
        self.assertEqual(out['outside_visible'][0]['channel'],'other')
