"""Product regression coverage of cached Opportunities discovery."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from directory_ui import build_directory_view
from opportunities_access import opportunities_key, opportunities_visible


class OpportunitiesDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild=SimpleNamespace(id=123)
        self.member=SimpleNamespace(id=42,bot=False,pending=False)
        self.channels={'events':200,'opportunities':201}
        self.events=self.channel(discord.TextChannel,200,discord.ChannelType.text)
        self.forum=self.channel(discord.ForumChannel,201,discord.ChannelType.forum)
        self.objects={200:self.events,201:self.forum}
        self.guild.get_channel=self.objects.get
        self.action=AsyncMock()
        self.actions={'opportunities':self.action}

    def channel(self,cls,cid,ctype):
        c=MagicMock(spec=cls)
        c.id=cid
        c.guild=self.guild
        c.type=ctype
        c.mention=f'<#{cid}>'
        return c

    def perms(self,forum,events,history=True):
        self.forum.permissions_for.return_value=discord.Permissions(view_channel=forum,read_message_history=history)
        self.events.permissions_for.return_value=discord.Permissions(view_channel=events,read_message_history=True)

    def shown(self,tab):
        view=build_directory_view(self.guild,self.member,self.channels,{},self.actions,tab=tab)
        return any(isinstance(c,discord.ui.Button) and c.label=='Příležitosti' for c in view.walk_children())

    async def test_directory_actions_follow_forum_not_events(self):
        for forum,events in ((True,False),(False,True)):
            self.perms(forum,events)
            for tab in ('overview','network'):
                self.assertEqual(self.shown(tab),forum)

    async def test_legacy_and_invalid_mapping(self):
        self.perms(False,True)
        del self.channels['opportunities']
        self.assertEqual(opportunities_key(self.channels),'events')
        self.assertTrue(self.shown('network'))
        self.channels['opportunities']=None
        self.assertFalse(self.shown('network'))
        self.channels['opportunities']=200  # wrong type even though events visible
        self.assertFalse(self.shown('network'))

    async def test_discovery_requires_history_and_identity(self):
        self.perms(True,True,history=False)
        self.assertFalse(self.shown('network'))
        self.perms(True,True)
        self.assertTrue(opportunities_visible(self.guild,self.member,self.channels,{'opportunities':self.forum}))
        self.forum.id=999
        self.assertFalse(self.shown('network'))
        self.forum.id=201
        self.forum.guild=SimpleNamespace(id=999)
        self.assertFalse(self.shown('network'))
