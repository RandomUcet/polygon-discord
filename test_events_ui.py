import tempfile,unittest,time,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from events import Events
from events_ui import register,sync_events_panel,PANEL_IDS

class EventsUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.store=Events(self.root/'events.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree)
        self.gobj=discord.Object(id=123)
        self.channel=MagicMock(spec=discord.TextChannel)
        self.channel.permissions_for.return_value=SimpleNamespace(view_channel=True)
        self.g=SimpleNamespace(id=123,owner_id=99,get_channel=lambda cid:self.channel if cid==200 else None,me=SimpleNamespace(id=900))
        self.channel.guild=self.g
        async def respond(i,text):await i.response.send_message(text,ephemeral=True)
        self.group,self.panel=register(self.bot,self.gobj,{'Events Team':111,'Administrator':112},{'events':200},self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.author=self.member(10,[111]);self.reviewer=self.member(20,[111]);self.attendee=self.member(30)
        now=int(time.time())
        self.eid=self.store.create(10,'workshop','Linux workshop','Úvod do Linuxu','Online',now+3600,now+7200,1)['id']
    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],bot=False,pending=pending,is_timed_out=lambda:timed)
    def interaction(self,user):
        return SimpleNamespace(guild=self.g,user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    def publish(self):self.store.publish(self.eid,20)
    async def test_draft_private(self):
        i=self.interaction(self.attendee);await self.cmd('detail',i,self.eid)
        self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
    async def test_self_review_rejected(self):
        i=self.interaction(self.author);await self.cmd('schvalit',i,self.eid)
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_review_permission_recheck(self):
        i=self.interaction(self.reviewer);await self.cmd('schvalit',i,self.eid)
        v=i.response.send_message.call_args.kwargs['view']
        self.reviewer.roles=[]
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(self.eid)['status'],'draft')
    async def test_signup_capacity_and_promotion(self):
        self.publish()
        i=self.interaction(self.attendee);await self.cmd('detail',i,self.eid)
        v=i.response.send_message.call_args.kwargs['view'];await v.children[0].callback(i)
        self.assertEqual(self.store.registration(self.eid,30),'confirmed')
        j=self.interaction(self.member(40));await self.cmd('detail',j,self.eid)
        await j.response.send_message.call_args.kwargs['view'].children[0].callback(j)
        self.assertEqual(self.store.registration(self.eid,40),'waiting')
        await v.children[1].callback(i)
        self.assertEqual(self.store.registration(self.eid,40),'confirmed')
    async def test_registration_bound_to_member_and_access(self):
        self.publish()
        i=self.interaction(self.attendee);await self.cmd('detail',i,self.eid)
        v=i.response.send_message.call_args.kwargs['view']
        await v.children[0].callback(self.interaction(self.member(40)))
        self.channel.permissions_for.return_value.view_channel=False
        await v.children[0].callback(i)
        self.assertEqual(self.store.counts(self.eid)['confirmed'],0)
    async def test_cancelled_event_rejects_old_button(self):
        self.publish()
        i=self.interaction(self.attendee);await self.cmd('detail',i,self.eid)
        v=i.response.send_message.call_args.kwargs['view']
        self.store.close(self.eid,10,'cancelled','Důvod')
        await v.children[0].callback(i)
        self.assertIsNone(self.store.registration(self.eid,30))
    async def test_roster_only_organizer_and_admin(self):
        self.publish();self.store.join(self.eid,30)
        for u in (self.attendee,self.reviewer):
            i=self.interaction(u);await self.cmd('ucastnici',i,self.eid)
            self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
        i=self.interaction(self.author);await self.cmd('ucastnici',i,self.eid)
        self.assertIn('<@30>',str(i.response.send_message.call_args.kwargs['embed'].to_dict()))
        self.assertTrue(i.response.send_message.call_args.kwargs['ephemeral'])
    async def test_panel_persistent(self):self.assertTrue(self.panel().is_persistent())
    async def test_calendar_reconciliation(self):
        (self.root/'state').mkdir()
        (self.root/'state'/'123-server.json').write_text(json.dumps({'channels':{'events':200},'messages':{'events':300}}))
        m=SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,embeds=[discord.Embed().set_footer(text='POLYGON / EVENTS')],components=[],edit=AsyncMock())
        self.channel.fetch_message=AsyncMock(return_value=m)
        self.assertEqual(await sync_events_panel(self.g,self.root,200,self.panel),'updated')
        self.assertEqual(set(m.edit.call_args.kwargs),{'view','allowed_mentions'})
        m.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=x) for x in PANEL_IDS])]
        self.assertEqual(await sync_events_panel(self.g,self.root,200,self.panel),'already-current')
        m.components=[SimpleNamespace(children=[SimpleNamespace(custom_id='custom')])]
        self.assertEqual(await sync_events_panel(self.g,self.root,200,self.panel),'custom-components-preserved')
        m.edit.assert_awaited_once()
