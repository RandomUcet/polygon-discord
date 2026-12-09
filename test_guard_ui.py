import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from guard_ui import GuardService
from guard import RULES
class GuardUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.guild=discord.Object(id=123)
        self.bot=SimpleNamespace(tree=self.tree,installed=True,is_ready=lambda:True,fetch_guild=AsyncMock())
        self.audit=MagicMock();self.audit.active.return_value=True;self.audit.visible_public.return_value=True
        self.store=MagicMock();self.store.summary.return_value={'counts':{'open':0},'open_limit':2000,'dropped':0};self.store.rules.return_value={k:{'enabled':False,'threshold':v[1],'window':v[2]} for k,v in RULES.items()}
        self.g=SimpleNamespace(id=123,owner_id=99,fetch_member=AsyncMock(),fetch_roles=AsyncMock())
        self.bot.fetch_guild.return_value=self.g
        self.s=GuardService(self.bot,self.guild,self.audit,self.store,{'Moderator':5,'Community Manager':6},False)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=self.s.register(lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
    async def asyncTearDown(self):await self.client.close()
    def interaction(self,uid=99,roles=()):
        user=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False,roles=[discord.Object(id=x) for x in roles],guild_permissions=discord.Permissions(moderate_members=True),_roles=roles)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def test_owner_config_confirmation(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        cmd=self.group.get_command('nastavit').callback
        await cmd(i,app_commands.Choice(name='Flood',value='flood'),True,8,8,False)
        self.store.configure.assert_not_called()
        j=self.interaction()
        await cmd(j,app_commands.Choice(name='Flood',value='flood'),True,8,8,True)
        self.store.configure.assert_called_once_with('flood',True,8,8,99)
    async def test_manager_cannot_change_owner_policy(self):
        i=self.interaction(10,[6])
        await self.group.get_command('nastavit').callback(i,app_commands.Choice(name='Flood',value='flood'),True,8,8,True)
        self.store.configure.assert_not_called();self.g.fetch_member.assert_not_awaited()
    async def test_moderator_cannot_change_policy(self):
        i=self.interaction(10,[5])
        await self.group.get_command('nastavit').callback(i,app_commands.Choice(name='Flood',value='flood'),True,8,8,True)
        self.store.configure.assert_not_called();self.g.fetch_member.assert_not_awaited()
    async def test_member_cannot_read_incidents(self):
        i=self.interaction(10)
        await self.group.get_command('fronta').callback(i)
        self.store.list.assert_not_called()
    async def test_moderator_role_loss(self):
        i=self.interaction(10,[5]);self.g.fetch_member.return_value=self.interaction(10).user
        self.g.fetch_roles.return_value=[SimpleNamespace(id=123,permissions=discord.Permissions.none())]
        await self.group.get_command('fronta').callback(i)
        self.store.list.assert_not_called()
    async def test_raid_disabled_without_member_events(self):
        self.s.join(SimpleNamespace(guild=self.g,bot=False,id=100,roles=[]))
        self.store.join.assert_not_called()
    async def test_mentions_metadata_no_content(self):
        author=MagicMock(spec=discord.Member);author.id=10;author.bot=False;author.roles=[]
        message=SimpleNamespace(author=author,webhook_id=None,channel=SimpleNamespace(id=100),id=200,mentions=[discord.Object(id=1),discord.Object(id=1)],role_mentions=[discord.Object(id=2)],mention_everyone=False)
        self.s.message(message);self.store.message.assert_called_once_with(10,100,200,[],2)
    async def test_private_message_ignored(self):
        self.audit.visible_public.return_value=False
        self.s.message(SimpleNamespace(author=SimpleNamespace(bot=False),webhook_id=None,channel=None))
        self.store.message.assert_not_called()

    async def test_link_activation_requires_content_intent(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.group.get_command('odkazy').callback(i,True,True)
        self.store.configure.assert_not_called()
    async def test_link_activation_requires_confirmation(self):
        self.s.content_events=True
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.group.get_command('odkazy').callback(i,True,False)
        self.store.configure.assert_not_called()
        j=self.interaction()
        await self.group.get_command('odkazy').callback(j,True,True)
        self.store.configure.assert_called_once_with('links',True,1,1,99)
    async def test_disabled_intent_does_not_read_content(self):
        author=MagicMock(spec=discord.Member);author.id=10;author.bot=False;author.roles=[]
        message=SimpleNamespace(author=author,webhook_id=None,channel=SimpleNamespace(id=100),id=200,mentions=[],role_mentions=[],mention_everyone=False)
        self.s.message(message)
        self.store.link_message.assert_not_called()
    async def test_content_only_for_allowed_channels(self):
        self.s.content_events=True
        author=MagicMock(spec=discord.Member);author.id=10;author.bot=False;author.roles=[]
        message=SimpleNamespace(author=author,webhook_id=None,channel=SimpleNamespace(id=100),id=200,mentions=[],role_mentions=[],mention_everyone=False,content='test')
        self.audit.visible_public.return_value=False
        self.s.message(message);self.store.link_message.assert_not_called()
        self.audit.visible_public.return_value=True
        self.s.message(message);self.store.link_message.assert_called_once_with(10,100,200,[],'test')

    async def test_minimize_owner_preview_then_confirm(self):
        self.store.can_minimize.return_value=True
        self.bot.fetch_guild.return_value=self.g
        i=self.interaction();self.g.fetch_member.return_value=i.user
        cmd=self.group.get_command('minimalizovat').callback
        await cmd(i,12,False)
        self.store.minimize.assert_not_called()
        await cmd(self.interaction(),12,True)
        self.store.minimize.assert_called_once_with(12,99)
    async def test_minimize_denies_moderator_and_changed_owner(self):
        cmd=self.group.get_command('minimalizovat').callback
        await cmd(self.interaction(10,[5]),12,True)
        self.bot.fetch_guild.assert_not_awaited()
        i=self.interaction();self.g.fetch_member.return_value=i.user
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=10)
        await cmd(i,12,True)
        self.store.minimize.assert_not_called()

    async def test_owner_drift_denies_policy(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=10)
        await self.group.get_command('odkazy').callback(i,False,True)
        self.store.configure.assert_not_called()
    async def test_wrong_member_identity_denies_incident_read(self):
        i=self.interaction();self.g.fetch_member.return_value=self.interaction(10).user
        await self.group.get_command('fronta').callback(i)
        self.store.list.assert_not_called()
    async def test_rest_timeout_denies_policy(self):
        import asyncio
        i=self.interaction();self.g.fetch_member.side_effect=asyncio.TimeoutError()
        await self.group.get_command('odkazy').callback(i,False,True)
        self.store.configure.assert_not_called()
    def test_cached_edit_checks_only_changed_public_content(self):
        self.s.content_events=True
        self.store.rules.return_value['links']['enabled']=True
        a=MagicMock(spec=discord.Member);a.id=10;a.bot=False;a.roles=[]
        before=SimpleNamespace(id=200,channel=SimpleNamespace(id=100),author=a,webhook_id=None,content='hello')
        after=SimpleNamespace(**vars(before))
        self.s.edited(before,after);self.store.link_message.assert_not_called()
        after.content='https://bad.example'
        self.s.edited(before,after)
        self.store.link_message.assert_called_once_with(10,100,200,[],'https://bad.example')
        self.store.message.assert_not_called()
    def test_cached_edit_ignores_private_disabled_and_wrong_identity(self):
        self.s.content_events=True
        self.store.rules.return_value['links']['enabled']=True
        a=MagicMock(spec=discord.Member);a.id=10;a.bot=False;a.roles=[]
        before=SimpleNamespace(id=200,channel=SimpleNamespace(id=100),author=a,webhook_id=None,content='hello')
        after=SimpleNamespace(**vars(before));after.content='https://bad.example'
        self.audit.visible_public.return_value=False;self.s.edited(before,after)
        self.audit.visible_public.return_value=True;self.s.content_events=False;self.s.edited(before,after)
        self.s.content_events=True;after.id=201;self.s.edited(before,after)
        self.store.link_message.assert_not_called()

    async def test_history_filters_ephemeral(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        self.store.list.return_value=[{'id':21,'rule':'links','state':'dismissed','observed':1,'threshold':1,'created':100}]
        await self.group.get_command('fronta').callback(i,1,app_commands.Choice(name='Nepotvrzeno',value='dismissed'),app_commands.Choice(name='Odkazy',value='links'),30)
        self.store.list.assert_called_once_with(1,'dismissed','links',30,viewer=99)
        self.assertTrue(i.followup.send.call_args.kwargs['ephemeral'])
        self.assertIn('Nepotvrzeno',str(i.followup.send.call_args.kwargs['embed'].to_dict()))

    def incident(self):
        return {'id':21,'rule':'mentions','state':'open','observed':3,'threshold':3,'window':1,'created':100,'subject':'10','channel':'200','message':'300','case_id':None}
    async def test_select_incident_and_stale_scope(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        self.store.list.return_value=[self.incident()]
        await self.group.get_command('fronta').callback(i)
        v=i.followup.send.call_args.kwargs['view'];v.children[0]._values=['21']
        j=self.interaction()
        self.store.list.return_value=[]
        await v.children[0].callback(j)
        self.assertNotIn('embed',j.followup.send.call_args.kwargs)
        self.store.list.return_value=[self.incident()]
        k=self.interaction();await v.children[0].callback(k)
        self.assertIn('#21',k.followup.send.call_args.kwargs['embed'].title)
        self.assertTrue(k.followup.send.call_args.kwargs['ephemeral'])
    async def test_other_member_cannot_use_incident_queue(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user;self.store.list.return_value=[self.incident()]
        await self.group.get_command('fronta').callback(i)
        v=i.followup.send.call_args.kwargs['view'];v.children[0]._values=['21']
        j=self.interaction(10,[5]);await v.children[0].callback(j)
        self.store.list.assert_called_once()
    async def test_direct_detail_uses_scoped_query(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user;self.store.list.return_value=[]
        await self.group.get_command('detail').callback(i,21)
        self.store.list.assert_called_once_with(1,'all',viewer=99,incident_id=21)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
