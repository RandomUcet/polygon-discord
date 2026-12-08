import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from guard_reactions import Reactions
class ReactionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.g=SimpleNamespace(id=123,owner_id=99,unavailable=False,fetch_roles=AsyncMock(),fetch_member=AsyncMock())
        self.g.fetch_roles.return_value=[SimpleNamespace(id=123,permissions=discord.Permissions.none()),SimpleNamespace(id=5,permissions=discord.Permissions.none()),SimpleNamespace(id=6,permissions=discord.Permissions.none())]
        self.member=SimpleNamespace(id=10,bot=False,pending=False,is_timed_out=lambda:False,_roles=[5])
        self.g.fetch_member.return_value=self.member
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.id=200;self.ch.guild=self.g
        self.ch.permissions_for.return_value=discord.Permissions(view_channel=True)
        self.msg=SimpleNamespace(id=300,channel=self.ch,guild=self.g,author=SimpleNamespace(id=10,bot=False),webhook_id=None,edited_at=None)
        self.ch.fetch_message=AsyncMock(return_value=self.msg)
        self.bot=SimpleNamespace(user=SimpleNamespace(id=90),is_ready=lambda:True,fetch_channel=AsyncMock(return_value=self.ch),fetch_guild=AsyncMock(return_value=self.g))
        self.audit=MagicMock();self.audit.active.return_value=True;self.audit.visible_public.return_value=True
        self.store=MagicMock()
        self.store.get.return_value={'rule':'mentions','state':'open','subject':'10','channel':'200','message':'300'}
        self.store.rules.return_value={'mentions':{'enabled':True,'reaction':'warning'}}
        self.r=Reactions(self.bot,discord.Object(id=123),self.audit,self.store,{'Moderator':6})
    async def test_valid_local_warning(self):
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_called_once_with(1,90,[5],200)
    async def test_protected_role(self):
        self.member._roles=[6];self.g.fetch_roles.return_value.append(SimpleNamespace(id=6,permissions=discord.Permissions.none()))
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_administrator(self):
        self.g.fetch_roles.return_value[1].permissions=discord.Permissions(administrator=True)
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_source_edited(self):
        self.msg.edited_at=discord.utils.utcnow()
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_source_access_lost(self):
        self.audit.visible_public.return_value=False
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_signal_no_rest(self):
        self.store.rules.return_value['mentions']['reaction']='signal'
        await self.r.apply(self.g,1)
        self.g.fetch_roles.assert_not_awaited()
    async def test_missing_role_fail_closed(self):
        self.member._roles=[999]
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_owner_excluded(self):
        self.store.get.return_value['subject']='99'
        await self.r.apply(self.g,1)
        self.g.fetch_roles.assert_not_awaited()

    async def test_wrong_member_channel_message_or_guild_never_warns(self):
        self.member.id=11;await self.r.apply(self.g,1);self.member.id=10
        self.ch.id=201;await self.r.apply(self.g,1);self.ch.id=200
        self.msg.id=301;await self.r.apply(self.g,1);self.msg.id=300
        self.msg.guild=SimpleNamespace(id=999);await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_missing_protected_role_never_warns(self):
        self.g.fetch_roles.return_value=self.g.fetch_roles.return_value[:-1]
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_owner_changed_during_source_fetch_never_warns(self):
        self.bot.fetch_guild.side_effect=[self.g,SimpleNamespace(id=123,owner_id=10)]
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
    async def test_rest_timeout_never_warns(self):
        import asyncio
        self.ch.fetch_message.side_effect=asyncio.TimeoutError()
        await self.r.apply(self.g,1)
        self.store.automatic_warning.assert_not_called()
