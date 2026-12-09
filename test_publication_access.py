import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from publication_access import PublicationAccess
G=100;OWNER=101;BOT=102;AUTHOR=103;REVIEWER=104;EDITOR=105;ADMIN=106;COMMUNITY=107;CHANNEL=108
class PublicationAccessTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        def role(id,**p):return SimpleNamespace(id=id,position=1,managed=False,permissions=discord.Permissions(**p))
        self.roles=[role(G,view_channel=True),role(EDITOR,send_messages=True),role(ADMIN,administrator=True),role(COMMUNITY),role(109,send_messages=True,embed_links=True,read_message_history=True)]
        def member(id,roles,bot=False):return SimpleNamespace(id=id,_roles=roles,pending=False,bot=bot,is_timed_out=lambda:False)
        self.members={AUTHOR:member(AUTHOR,[EDITOR]),REVIEWER:member(REVIEWER,[EDITOR]),OWNER:member(OWNER,[]),BOT:member(BOT,[109],True)}
        self.g=SimpleNamespace(id=G,owner_id=OWNER,unavailable=False,fetch_roles=AsyncMock(return_value=self.roles),fetch_member=AsyncMock(side_effect=lambda uid:self.members[uid]))
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.id=CHANNEL;self.ch.guild=self.g;self.ch.overwrites={}
        self.bot=SimpleNamespace(user=SimpleNamespace(id=BOT),is_ready=lambda:True,fetch_guild=AsyncMock(return_value=SimpleNamespace(id=G,owner_id=OWNER)),fetch_channel=AsyncMock(return_value=self.ch))
        self.access=PublicationAccess(self.bot,G,{'ACL · Editorial':EDITOR,'Administrator':ADMIN,'Community Manager':COMMUNITY},{'brief':CHANNEL})
    async def test_author_and_reviewer_fresh(self):
        self.assertIs(await self.access.target(self.g,'brief',[AUTHOR,REVIEWER]),self.ch)
        self.assertEqual(self.g.fetch_member.await_count,3)
    async def test_revoked_role(self):
        self.members[REVIEWER]._roles=[]
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR,REVIEWER])
    async def test_unknown_raw_role_fails_closed(self):
        self.members[AUTHOR]._roles.append(999)
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_pending_or_timed_out_denied(self):
        self.members[AUTHOR].pending=True
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
        self.members[AUTHOR].pending=False;self.members[AUTHOR].is_timed_out=lambda:True
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_bot_impersonation_denied(self):
        self.members[AUTHOR].bot=True
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_view_denial(self):
        self.ch.overwrites={discord.Object(id=AUTHOR,type=discord.Member):discord.PermissionOverwrite(view_channel=False)}
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_bot_embed_permission_required(self):
        self.ch.overwrites={discord.Object(id=BOT,type=discord.Member):discord.PermissionOverwrite(embed_links=False)}
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_owner_transfer(self):
        self.bot.fetch_guild.return_value.owner_id=999
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_wrong_channel_identity(self):
        self.ch.id=999
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[AUTHOR])
    async def test_owner_bypass_member_acl_not_bot_acl(self):
        self.ch.overwrites={discord.Object(id=OWNER,type=discord.Member):discord.PermissionOverwrite(view_channel=False)}
        self.assertIs(await self.access.target(self.g,'brief',[OWNER]),self.ch)
        self.ch.overwrites[discord.Object(id=BOT,type=discord.Member)]=discord.PermissionOverwrite(send_messages=False)
        with self.assertRaises(ValueError):await self.access.target(self.g,'brief',[OWNER])
