import unittest
from types import SimpleNamespace as S
from unittest.mock import AsyncMock
import discord
from verification_grant import CommunityGrant,GrantPolicy,check_channel_acl,VIEW
from discord_channel_compat import ServerHubInventory

class CommunityGrantTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),))
        self.member=S(id=20,bot=False,pending=False,is_timed_out=lambda:False,_roles=[],add_roles=AsyncMock())
        self.me=S(id=30,bot=True,_roles=[11])
        self.verified=S(id=20,bot=False,pending=False,is_timed_out=lambda:False,_roles=[10])
        self.g=S(id=1,owner_id=99)
        def role(id,pos,**kw):return S(id=id,position=pos,managed=False,permissions=discord.Permissions(**kw))
        self.roles=[role(1,0),role(10,1),role(11,5,manage_roles=True)]
        self.g.fetch_roles=AsyncMock(return_value=self.roles)
        self.g.fetch_member=AsyncMock(side_effect=[self.me,self.member,self.verified])
        self.onboarding=S(guild=self.g,prompts=[])
        self.g.onboarding=AsyncMock(return_value=self.onboarding)
        self.channels=[self.ch(2),self.ch(3,self.ow())]
        self.g.fetch_channels=AsyncMock(return_value=self.channels)
        self.bot=S(user=S(id=30),fetch_guild=AsyncMock(return_value=self.g))
        self.i=S(guild=self.g,channel_id=2,user=S(id=20))
        self.s=CommunityGrant(self.bot,{'Community':10,'Moderator':12},lambda:self.p)
    def ow(self,allow=VIEW,deny=0):return S(id=10,allow=allow,deny=deny,is_role=lambda:True)
    def ch(self,id,*ows):return S(id=id,guild=self.g,_overwrites=ows)
    async def test_exact_grant_and_readback(self):
        self.assertEqual(await self.s(self.i),'granted')
        self.member.add_roles.assert_awaited_once_with(self.roles[1],reason='CYLAB: ověření komunitního přístupu',atomic=True)
    async def test_existing_role_no_write(self):
        self.member._roles=[10]
        self.assertEqual(await self.s(self.i),'already_verified')
        self.member.add_roles.assert_not_awaited()
    async def test_onboarding_bypass_denied(self):
        self.onboarding.prompts=[S(options=[S(role_ids={10})])]
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_unapproved_channel_overwrite_denied(self):
        self.channels.append(self.ch(4,self.ow()))
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_privileged_role_denied(self):
        self.roles[1].permissions=discord.Permissions(manage_roles=True)
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_pending_member_denied(self):
        self.member.pending=True
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_uncertain_write_not_retried(self):
        import asyncio
        self.member.add_roles.side_effect=asyncio.TimeoutError()
        self.verified._roles=[]
        self.assertEqual(await self.s(self.i),'uncertain')
        self.member.add_roles.assert_awaited_once()
    async def test_policy_disabled_no_api(self):
        self.p=None
        with self.assertRaises(ValueError):await self.s(self.i)
        self.bot.fetch_guild.assert_not_awaited()
    async def test_policy_change_before_write_denied(self):
        old=self.p
        self.s.policy=lambda:old if not self.g.fetch_channels.await_count else None
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_entry_only_visibility_deny_supported(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((2,0,VIEW),(3,VIEW,0)))
        self.channels[0]=self.ch(2,self.ow(0,VIEW))
        self.assertEqual(await self.s(self.i),'granted')
    def test_entry_role_allow_or_excess_deny_rejected(self):
        for allow,deny in ((VIEW,0),(0,VIEW|discord.Permissions(send_messages=True).value)):
            p=GrantPolicy(1,99,10,frozenset({2}),((2,allow,deny),(3,VIEW,0)))
            with self.assertRaises(ValueError):p.checked_acl()
    def test_bad_acl_policy_rejected(self):
        p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW|discord.Permissions(manage_channels=True).value,0),))
        with self.assertRaises(ValueError):check_channel_acl(self.channels,p)

    async def test_transient_onboarding_read_retried_only(self):
        import asyncio
        self.g.onboarding.side_effect=[asyncio.TimeoutError(),self.onboarding]
        self.assertEqual(await self.s(self.i),'granted')
        self.assertEqual(self.g.onboarding.await_count,2)
        self.member.add_roles.assert_awaited_once()
    async def test_onboarding_failure_never_writes(self):
        import asyncio
        self.g.onboarding.side_effect=asyncio.TimeoutError()
        with self.assertRaises(asyncio.TimeoutError):await self.s(self.i)
        self.assertEqual(self.g.onboarding.await_count,2)
        self.member.add_roles.assert_not_awaited()

    async def test_safe_global_invite_and_nickname_are_allowed(self):
        self.roles[1].permissions=discord.Permissions(create_instant_invite=True,change_nickname=True)
        self.assertEqual(await self.s(self.i),'granted')
    async def test_global_view_is_still_rejected(self):
        self.roles[1].permissions=discord.Permissions(view_channel=True,change_nickname=True)
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()
    async def test_safe_member_acl_edit(self):
        everyone=S(id=1,allow=0,deny=VIEW,is_role=lambda:True)
        self.channels[1]=self.ch(3,everyone,self.ow(VIEW|discord.Permissions(send_messages=True,create_instant_invite=True).value))
        self.assertEqual(await self.s(self.i),'granted')
    async def test_duplicate_public_text_channel(self):
        from unittest.mock import MagicMock
        def ch(id,category,allow=VIEW):
            c=MagicMock(spec=discord.TextChannel)
            c.id=id;c.guild=self.g;c.category_id=category
            c._overwrites=[S(id=1,allow=0,deny=VIEW,is_role=lambda:True),self.ow(allow)]
            return c
        # MagicMock type is not the Discord class; use __class__ comparison
        # through isinstance and a common mock spec.
        self.channels[:]=[self.ch(2),ch(3,44),ch(4,44)]
        self.assertEqual(await self.s(self.i),'granted')
    async def test_duplicate_in_different_category_denied(self):
        from unittest.mock import MagicMock
        def ch(id,category):
            c=MagicMock(spec=discord.TextChannel);c.id=id;c.guild=self.g;c.category_id=category
            c._overwrites=[S(id=1,allow=0,deny=VIEW,is_role=lambda:True),self.ow()]
            return c
        self.channels[:]=[self.ch(2),ch(3,44),ch(4,45)]
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_optional_channel_can_be_removed(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),(4,VIEW,0)),optional_channels=frozenset({4}))
        self.assertEqual(await self.s(self.i),'granted')
    async def test_new_channel_with_privileged_acl_rejected(self):
        self.channels.append(self.ch(4,self.ow(VIEW|discord.Permissions(manage_webhooks=True).value)))
        with self.assertRaises(ValueError):await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_safe_channel_deny_does_not_break_verification(self):
        send=discord.Permissions(send_messages=True).value
        self.channels[1]=self.ch(3,S(id=1,allow=0,deny=VIEW,is_role=lambda:True),self.ow(VIEW,send))
        self.assertEqual(await self.s(self.i),'granted')
    def test_denial_of_ordinary_usage_is_valid_in_approved_policy(self):
        send=discord.Permissions(send_messages=True).value
        p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,send),))
        self.assertEqual(p.checked_acl()[3],(VIEW,send))

    async def test_optional_channel_requires_everyone_boundary_on_every_grant(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),(4,VIEW,0)),optional_channels=frozenset({4}))
        self.channels.append(self.ch(4,S(id=1,allow=VIEW,deny=0,is_role=lambda:True),self.ow()))
        with self.assertRaisesRegex(ValueError,'Schválený vlastní kanál'):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_hub_replacing_optional_approved_channel_denies_role_write(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),(4,VIEW,0)),optional_channels=frozenset({4}))
        self.channels.append(ServerHubInventory(4,self.g,'Synthetic hub'))
        with self.assertRaisesRegex(ValueError,'nepodporovaný typ'):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_hub_replacing_required_approved_channel_denies_role_write(self):
        self.channels[1]=ServerHubInventory(3,self.g,'Synthetic hub')
        with self.assertRaisesRegex(ValueError,'nepodporovaný typ'):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_hub_replacing_entry_channel_denies_role_write(self):
        self.channels[0]=ServerHubInventory(2,self.g,'Synthetic hub')
        with self.assertRaisesRegex(ValueError,'nepodporovaný typ'):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_hub_replacing_dynamic_voice_category_denies_role_write(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),),dynamic_voice_category=4)
        self.channels.append(ServerHubInventory(4,self.g,'Synthetic hub'))
        with self.assertRaisesRegex(ValueError,'nepodporovaný typ'):
            await self.s(self.i)
        self.member.add_roles.assert_not_awaited()

    async def test_unrelated_hub_and_removed_optional_channel_preserve_grant(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),(4,VIEW,0)),optional_channels=frozenset({4}))
        self.channels.append(ServerHubInventory(5,self.g,'Synthetic hub'))
        self.assertEqual(await self.s(self.i),'granted')
        self.member.add_roles.assert_awaited_once()

    async def test_supported_optional_channel_without_community_row_remains_allowed(self):
        self.p=GrantPolicy(1,99,10,frozenset({2}),((3,VIEW,0),(4,VIEW,0)),optional_channels=frozenset({4}))
        self.channels.append(self.ch(4))
        self.assertEqual(await self.s(self.i),'granted')
        self.member.add_roles.assert_awaited_once()
