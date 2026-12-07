import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from navigator import capabilities,missing_permissions,BASE_PERMISSIONS
from navigator_ui import register,safe_ticket_panel

class NavigatorPolicyTests(unittest.TestCase):
    roles={'Administrator':1,'Moderator':2,'Research':3,'Media & Design':4,'Education Team':5,'Events Team':6,'Community Manager':7,'Engineering':8,'Infrastructure':9}
    def cap(self,roles=(),visible=(),write=(),owner=False,installed=True,mutations=True):
        return capabilities(roles,owner,self.roles,set(visible),set(write),installed,mutations,False)
    def test_member_only_visible_sections(self):
        sections,team=self.cap(visible=['help'])
        self.assertEqual(sections,{'start','learn','support'});self.assertEqual(team,set())
    def test_research_editorial_not_moderation(self):
        sections,team=self.cap([3],['security'],['security'])
        self.assertEqual(team,{'editorial','observatory'});self.assertIn('team',sections)
    def test_editorial_requires_writable_channel(self):
        self.assertEqual(self.cap([4],['brief'])[1],set())
    def test_education_only_visible_forums(self):
        self.assertEqual(self.cap([5],['archive'])[1],{'knowledge'})
    def test_timeout_and_uninstalled_hide_team(self):
        self.assertEqual(self.cap([1],owner=True,mutations=False)[1],set())
        self.assertEqual(self.cap([1],owner=True,installed=False)[1],set())
    def test_owner_control(self):
        self.assertIn('control',self.cap(owner=True)[1])
    def test_owner_control_separate_from_team(self):
        sections,team=self.cap(owner=True)
        self.assertIn('control',sections)
        self.assertNotIn('control',self.cap([1])[0])
    def test_discovery_only_showcase(self):
        self.assertIn('community',self.cap(visible=['show'])[0])
    def test_permission_flags(self):
        p=discord.Permissions.none()
        self.assertEqual(missing_permissions(p)['Základní provoz'],BASE_PERMISSIONS)
        p=discord.Permissions.all()
        self.assertTrue(all(not v for v in missing_permissions(p).values()))

class NavigatorUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.roles=NavigatorPolicyTests.roles
        self.bot=SimpleNamespace(tree=self.tree,installed=True,user=SimpleNamespace(id=900),is_ready=lambda:True,latency=.01)
        self.g=SimpleNamespace(id=123,owner_id=99,me=SimpleNamespace(id=900))
        self.channels={}
        self.g.get_channel=lambda cid:self.channels.get(cid)
        self.g.fetch_member=AsyncMock()
        self.ids={'general':200,'archive':201,'security':202,'cylab':203}
        for k,cid in self.ids.items():
            c=MagicMock(spec=discord.ForumChannel if k=='archive' else discord.TextChannel);c.guild=self.g;c.mention=f'<#{cid}>'
            c.permissions_for.return_value=SimpleNamespace(view_channel=k!='cylab',send_messages=True)
            self.channels[cid]=c
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.open=register(self.bot,discord.Object(id=123),self.roles,self.ids,SimpleNamespace(get=lambda k:None),
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123,lambda:False)
        self.group=self.tree.get_command('system',guild=discord.Object(id=123))
    async def asyncTearDown(self):await self.client.close()
    def user(self,uid=10,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],bot=False,pending=pending,is_timed_out=lambda:timed,guild_permissions=discord.Permissions.none())
    def interaction(self,u=None):
        response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u or self.user(),response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def test_private_navigator(self):
        i=self.interaction();await self.open(i)
        kw=i.response.send_message.call_args.kwargs;self.assertTrue(kw['ephemeral'])
        self.assertNotIn('team',[o.value for o in kw['view'].children[0].options])
        self.assertNotIn('203',str(kw['embed'].to_dict()))
    async def test_research_sees_observatory(self):
        i=self.interaction(self.user(roles=[3]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];v.children[0]._values=['team']
        j=self.interaction(i.user);await v.children[0].callback(j)
        e=str(j.response.edit_message.call_args.kwargs['embed'].to_dict())
        self.assertIn('Observatory',e);self.assertNotIn('Moderace a podpora',e)
    async def test_selection_rechecks_roles(self):
        i=self.interaction(self.user(roles=[3]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];v.children[0]._values=['team']
        i.user.roles=[];j=self.interaction(i.user);await v.children[0].callback(j)
        self.assertIn('Můj Polygon',j.response.edit_message.call_args.kwargs['embed'].title)
    async def test_other_user_rejected(self):
        i=self.interaction();await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];v.children[0]._values=['learn']
        j=self.interaction(self.user(20));await v.children[0].callback(j)
        j.response.edit_message.assert_not_awaited()
    async def test_pending_member_rejected(self):
        i=self.interaction(self.user(pending=True));await self.open(i)
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_diagnostics_role_loss(self):
        i=self.interaction(self.user(roles=[1]))
        self.g.fetch_member.side_effect=[self.user(),self.user(900)]
        await self.group.get_command('kontrola').callback(i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_diagnostics_no_false_readiness(self):
        i=self.interaction(self.user(roles=[1]));me=self.user(900);me.guild_permissions=discord.Permissions.all()
        self.g.fetch_member.side_effect=[i.user,me]
        await self.group.get_command('kontrola').callback(i)
        e=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Administrator',e);self.assertIn('Vypnuto konfigurací',e)
        self.assertTrue(i.followup.send.call_args.kwargs['ephemeral'])

    async def test_native_command_mentions(self):
        self.bot.command_ids={'zacni':100000000000000001}
        i=self.interaction();await self.open(i)
        e=str(i.response.send_message.call_args.kwargs['embed'].to_dict())
        self.assertIn('</zacni:100000000000000001>',e)
        self.assertIn('**/role**',e)
    async def test_admin_no_owner_only_links(self):
        i=self.interaction(self.user(roles=[1]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertNotIn('control',[o.value for o in v.children[0].options])
        v.children[0]._values=['team']
        j=self.interaction(i.user);await v.children[0].callback(j)
        e=str(j.response.edit_message.call_args.kwargs['embed'].to_dict())
        self.assertIn('/system kontrola',e);self.assertNotIn('/system retence',e)
    async def test_owner_control_compact(self):
        i=self.interaction(self.user(99));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertIn('control',[o.value for o in v.children[0].options])
        v.children[0]._values=['control']
        j=self.interaction(i.user);await v.children[0].callback(j)
        e=j.response.edit_message.call_args.kwargs['embed']
        self.assertIn('Control Centre',e.title);self.assertLessEqual(len(e.fields),7)
        self.assertIn('/system retence',str(e.to_dict()))
    async def test_refresh_rechecks_access(self):
        i=self.interaction(self.user(99));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];v.children[0]._values=['control']
        j=self.interaction(i.user);await v.children[0].callback(j)
        v=j.response.edit_message.call_args.kwargs['view']
        self.g.owner_id=88
        k=self.interaction(i.user);await v.children[1].callback(k)
        self.assertIn('Můj Polygon',k.response.edit_message.call_args.kwargs['embed'].title)
    async def test_other_user_refresh_denied(self):
        i=self.interaction();await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        j=self.interaction(self.user(20));await v.children[1].callback(j)
        j.response.edit_message.assert_not_awaited()

class TicketPanelTests(unittest.TestCase):
    def message(self):
        return SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,content='',attachments=[],
            embeds=[discord.Embed(title="Community Desk | Jak ti můžeme pomoci?").set_footer(text='POLYGON  /  COMMUNITY SERVICES / 01  •  Technologie patří všem.')],
            components=[SimpleNamespace(children=[SimpleNamespace(custom_id='polygon:ticket:open:v1')])])
    def test_known_panel(self):self.assertTrue(safe_ticket_panel(self.message(),900))
    def test_custom_content_and_components_preserved(self):
        m=self.message();m.content='Custom';self.assertFalse(safe_ticket_panel(m,900))
        m=self.message();m.components[0].children.append(SimpleNamespace(custom_id='custom'));self.assertFalse(safe_ticket_panel(m,900))
    def test_unknown_embed_and_author(self):
        m=self.message();m.embeds.append(discord.Embed());self.assertFalse(safe_ticket_panel(m,900))
        self.assertFalse(safe_ticket_panel(self.message(),901))

    def test_unknown_footer_preserved(self):
        m=self.message();m.embeds[0].set_footer(text='POLYGON / custom');self.assertFalse(safe_ticket_panel(m,900))
