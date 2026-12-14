import asyncio,tempfile,unittest,time,json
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
        self.channel.guild=self.g;self.channel.id=200;self.channel.overwrites={}
        async def respond(i,text):
            if i.response.defer.await_count:await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group,self.panel=register(self.bot,self.gobj,{'Events Team':111,'Administrator':112},{'events':200},self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.author=self.member(10,[111]);self.reviewer=self.member(20,[111]);self.attendee=self.member(30)
        now=int(time.time())
        self.eid=self.store.create(10,'workshop','Linux workshop','Úvod do Linuxu','Online',now+3600,now+7200,1)['id']
    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],_roles=list(roles),bot=False,pending=pending,is_timed_out=lambda:timed)
    def interaction(self,user):
        return SimpleNamespace(guild=self.g,user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock(),defer=AsyncMock()),followup=SimpleNamespace(send=AsyncMock()))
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

    def native_fixture(self):
        from datetime import timedelta
        self.g.fetch_member=AsyncMock(return_value=self.attendee)
        self.g.fetch_roles=AsyncMock(return_value=[SimpleNamespace(id=123,position=0,permissions=discord.Permissions(view_channel=True,connect=True,read_message_history=True))])
        public=MagicMock(spec=discord.VoiceChannel);public.id=201;public.guild=self.g;public.overwrites={}
        private=MagicMock(spec=discord.VoiceChannel);private.id=202;private.guild=self.g
        private.overwrites={discord.Object(id=123,type=discord.Role):discord.PermissionOverwrite(view_channel=False)}
        self.g.fetch_channels=AsyncMock(return_value=[self.channel,public,private])
        now=discord.utils.utcnow()
        def event(eid,name,kind,channel=None,gid=123,status=discord.EventStatus.scheduled):
            return SimpleNamespace(id=eid,name=name,guild_id=gid,entity_type=kind,channel_id=channel,status=status,privacy_level=discord.PrivacyLevel.guild_only,start_time=now+timedelta(hours=1),end_time=now+timedelta(hours=2))
        self.g.fetch_scheduled_events=AsyncMock(return_value=[
            event(301,'Public external',discord.EntityType.external),
            event(302,'Public voice',discord.EntityType.voice,201),
            event(303,'SECRET private',discord.EntityType.voice,202),
            event(304,'SECRET other guild',discord.EntityType.external,gid=999),
            event(305,'Cancelled',discord.EntityType.external,status=discord.EventStatus.cancelled)])
    async def test_native_events_only_public_and_no_local_registration(self):
        self.native_fixture()
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        card=i.followup.send.call_args.kwargs['embed'].to_dict()
        self.assertIn('Public external',str(card));self.assertIn('Public voice',str(card))
        self.assertNotIn('SECRET',str(card));self.assertNotIn('Cancelled',str(card))
        self.assertIn('https://discord.com/events/123/301',str(card))
        self.g.fetch_scheduled_events.assert_awaited_once_with(with_counts=False)
        self.assertEqual(self.store.counts(self.eid),{'confirmed':0,'waiting':0})
    async def test_native_event_failure_not_empty_success(self):
        self.native_fixture();self.g.fetch_scheduled_events.side_effect=asyncio.TimeoutError()
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
        self.assertIn('nelze ověřit',i.followup.send.call_args.args[0])
    async def test_native_access_denial_no_network(self):
        self.native_fixture();self.channel.permissions_for.return_value.view_channel=False
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        self.g.fetch_scheduled_events.assert_not_awaited()
    async def test_native_calendar_survives_unmapped_opaque_server_hub(self):
        self.native_fixture()
        # Downstream contract fixture, not a Discord REST decoder test:
        # type 20 is not a voice, stage or text channel.
        hub=SimpleNamespace(id=203,guild=self.g,type=20,name='Synthetic Server Hub')
        self.g.fetch_channels.return_value.append(hub)
        self.g.fetch_scheduled_events.return_value.append(SimpleNamespace(
            **{**vars(self.g.fetch_scheduled_events.return_value[1]),
               'id':306,'name':'Unsupported Hub event','channel_id':hub.id}))
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        card=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Public external',card)
        self.assertIn('Public voice',card)
        self.assertNotIn('SECRET',card)
        self.assertNotIn('Unsupported Hub event',card)
        self.assertEqual(self.store.counts(self.eid),{'confirmed':0,'waiting':0})

    async def test_native_calendar_invalid_inventory_is_explicit_failure(self):
        self.native_fixture()
        self.g.fetch_channels.side_effect=discord.InvalidData('synthetic unsupported type')
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
        self.assertIn('nelze ověřit',i.followup.send.call_args.args[0])
        self.assertNotIn('synthetic unsupported type',i.followup.send.call_args.args[0])
        self.assertEqual(self.store.counts(self.eid),{'confirmed':0,'waiting':0})

    async def test_native_calendar_rejects_opaque_mapped_events_channel(self):
        self.native_fixture()
        self.g.fetch_channels.return_value[0]=SimpleNamespace(id=200,guild=self.g,type=20)
        i=self.interaction(self.attendee);await self.cmd('discord',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
        self.assertIn('nelze ověřit',i.followup.send.call_args.args[0])

    async def test_native_panel_upgrades_old_components_without_replacing_custom(self):
        (self.root/'state').mkdir()
        (self.root/'state'/'123-server.json').write_text(json.dumps({'channels':{'events':200},'messages':{'events':300}}))
        m=SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,embeds=[discord.Embed().set_footer(text='POLYGON / EVENTS')],components=[SimpleNamespace(children=[SimpleNamespace(custom_id='polygon:events:upcoming:v1'),SimpleNamespace(custom_id='polygon:events:mine:v1')])],edit=AsyncMock())
        self.channel.fetch_message=AsyncMock(return_value=m)
        self.assertEqual(await sync_events_panel(self.g,self.root,200,self.panel),'updated')
        self.assertEqual({b.custom_id for b in m.edit.call_args.kwargs['view'].children},PANEL_IDS)
