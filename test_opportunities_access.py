"""Product regression coverage of cached Opportunities discovery."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from directory_ui import build_directory_view
from navigator_ui import register as register_navigator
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


    async def test_directory_and_spark_discovery_do_not_treat_hub_as_forum(self):
        self.perms(True,True)
        hub=SimpleNamespace(id=299,guild=self.guild,type=20,name='Synthetic Server Hub',
                            permissions_for=MagicMock(side_effect=AssertionError('unsupported channel')))
        self.objects[299]=hub
        self.channels['server_hub']=299
        self.assertTrue(self.shown('network'))
        self.channels['opportunities']=299
        for tab in ('overview','network'):
            self.assertFalse(self.shown(tab))
        self.assertFalse(opportunities_visible(self.guild,self.member,self.channels,
                                                {'opportunities':hub,'events':self.events}))
        hub.permissions_for.assert_not_called()

    async def test_navigator_actions_highlights_and_stale_click(self):
        client=discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        bot=SimpleNamespace(tree=discord.app_commands.CommandTree(client),installed=True)
        self.guild.owner_id=99
        self.guild.me=SimpleNamespace(id=900)
        self.member.roles=[]
        self.member.is_timed_out=lambda:False
        store=MagicMock()
        store.list.return_value=[{'title':'Jedinečný testovací program'}]
        respond=AsyncMock()
        opened=register_navigator(bot,discord.Object(id=123),{},self.channels,{}, 
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),
            respond,lambda i:i.guild.id==123,lambda:False,
            actions=self.actions,content={'opportunities':store})
        def interaction():
            return SimpleNamespace(guild=self.guild,user=self.member,
                response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()))
        async def panel():
            i=interaction()
            await opened(i)
            start=i.response.send_message.call_args.kwargs['view']
            select=next(x for x in start.walk_children() if isinstance(x,discord.ui.Select))
            select._values=['community']
            j=interaction()
            await select.callback(j)
            return start,j.response.edit_message.call_args.kwargs['view']
        def button(view):
            return next((x for x in view.walk_children() if isinstance(x,discord.ui.Button) and x.label=='Příležitosti'),None)
        self.perms(True,False)
        start,community=await panel()
        self.assertIn('Jedinečný testovací program',str(start.to_components()))
        self.assertIsNotNone(button(community))
        self.assertIn('/akce prilezitosti',str(community.to_components()))
        self.perms(False,True)
        await button(community).callback(interaction())
        self.action.assert_not_awaited()
        start,community=await panel()
        self.assertNotIn('Jedinečný testovací program',str(start.to_components()))
        self.assertIsNone(button(community))
        self.assertNotIn('/akce prilezitosti',str(community.to_components()))
        # A non-operable Hub cannot be promoted to a catalogue target.
        hub=SimpleNamespace(id=201,guild=self.guild,type=20,name='Synthetic Server Hub')
        self.objects[201]=hub
        start,community=await panel()
        self.assertNotIn('Jedinečný testovací program',str(start.to_components()))
        self.assertIsNone(button(community))
        del self.channels['opportunities']
        start,community=await panel()
        self.assertIsNotNone(button(community))
        self.assertIn('Jedinečný testovací program',str(start.to_components()))
