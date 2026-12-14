"""Independent cycle-2 verification callback scenarios (coordination #52)."""
import unittest
from types import SimpleNamespace as S
from unittest.mock import MagicMock
import discord
import test_verification_grant as fixtures
from verification_grant import CommunityGrant, GrantPolicy, VIEW


@unittest.skipUnless("optional_channels" in GrantPolicy.__dataclass_fields__,
                     "Requires verification-flexibility PR #46")
class VerificationDriftQA(unittest.IsolatedAsyncioTestCase):
    setUp = fixtures.CommunityGrantTests.setUp
    ow = fixtures.CommunityGrantTests.ow
    ch = fixtures.CommunityGrantTests.ch

    def text_channel(self, cid, category, *overwrites):
        channel = MagicMock(spec=discord.TextChannel)
        channel.id = cid
        channel.guild = self.g
        channel.category_id = category
        channel._overwrites = list(overwrites)
        return channel

    def everyone(self, allow=0, deny=VIEW):
        return S(id=1, allow=allow, deny=deny, is_role=lambda: True)

    async def test_combined_benign_drift_clone_and_deleted_optional_channel(self):
        send = discord.Permissions(send_messages=True).value
        invite = discord.Permissions(create_instant_invite=True).value
        self.roles[1].permissions = discord.Permissions(
            create_instant_invite=True, change_nickname=True)
        self.p = GrantPolicy(1, 99, 10, frozenset({2}),
                             ((3, VIEW, 0), (4, VIEW, 0)),
                             optional_channels=frozenset({4}))
        rows = (self.everyone(), self.ow(VIEW | invite, send))
        # Optional channel 4 deleted; same-category text clone 5 added;
        # normal use rights adjusted on canonical channel 3.
        self.channels[:] = [self.ch(2), self.text_channel(3, 44, *rows),
                            self.text_channel(5, 44, *rows)]
        self.assertEqual(await self.s(self.i), "granted")
        self.member.add_roles.assert_awaited_once()

    async def test_cross_category_or_privileged_clone_never_writes(self):
        manage = discord.Permissions(manage_webhooks=True).value
        self.channels[:] = [self.ch(2), self.text_channel(3, 44, self.everyone(), self.ow()),
                            self.text_channel(5, 45, self.everyone(), self.ow())]
        with self.assertRaises(ValueError):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
        self.g.fetch_member.reset_mock(side_effect=True)
        self.g.fetch_member.side_effect = [self.me, self.member, self.verified]
        self.channels[-1] = self.text_channel(5, 44, self.everyone(), self.ow(VIEW | manage))
        with self.assertRaises(ValueError):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_approved_custom_channel_losing_everyone_deny_blocks_grant(self):
        self.p = GrantPolicy(1, 99, 10, frozenset({2}),
                             ((3, VIEW, 0), (4, VIEW, 0)),
                             optional_channels=frozenset({4}))
        # Custom channel was approved with everyone denied; after drift,
        # the Community row remains identical but unverified users can see it.
        self.channels[:] = [self.ch(2), self.text_channel(3, 44, self.everyone(), self.ow()),
                            self.text_channel(4, 44, self.everyone(allow=VIEW, deny=0), self.ow())]
        with self.assertRaises(ValueError):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_community_role_deleted_while_panel_remains_never_writes(self):
        self.roles.pop(1)
        with self.assertRaises(ValueError):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
