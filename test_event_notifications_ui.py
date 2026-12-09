import tempfile,unittest,asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from events import Events
from event_notifications import Notices
from event_notifications_ui import NotificationService
NOW=1800000000
A=100000000000000001
B=A+1
C=A+2
class NoticeUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.e=Events(Path(self.tmp.name)/'events.db');self.n=Notices(self.e)
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.guild=discord.Object(id=123)
        for name in ('akce','system'):self.tree.add_command(app_commands.Group(name=name,description='test'),guild=self.guild)
        self.member=SimpleNamespace(id=C,bot=False,pending=False,is_timed_out=lambda:False,_roles=[5],roles=[discord.Object(id=5)],send=AsyncMock(return_value=SimpleNamespace(id=A+100)))
        self.g=SimpleNamespace(id=123,owner_id=A,unavailable=False,fetch_member=AsyncMock(return_value=self.member))
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.guild=self.g
        self.ch.permissions_for.return_value=SimpleNamespace(view_channel=True,read_message_history=True)
        self.g.get_channel=lambda cid:self.ch
        self.bot=SimpleNamespace(tree=self.tree,installed=True,is_ready=lambda:True,fetch_channel=AsyncMock(return_value=self.ch))
        self.s=NotificationService(self.bot,self.guild,200,self.n,True,lambda:NOW)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=self.s.register(lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.eid=self.e.create(A,'workshop','SECRET TITLE','Program','SECRET LOCATION',NOW+1800,NOW+3600,1,now=NOW-1)['id']
        self.e.publish(self.eid,B,now=NOW-1);self.e.join(self.eid,C,NOW);self.n.preference(C,True,NOW)
    async def asyncTearDown(self):
        self.e.db.close();await self.client.close();self.tmp.cleanup()
    async def test_send_once_without_event_content(self):
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once()
        text=self.member.send.call_args.args[0]
        self.assertIn('CYLAB',text);self.assertNotIn('POLYGON',text);self.assertNotIn('SECRET',text)
        self.assertEqual(self.n.counts(),{'sent':1})
    async def test_disabled_no_network(self):
        self.s.enabled=False;await self.s.collect(self.g);self.g.fetch_member.assert_not_awaited()
    async def test_no_access_no_dm(self):
        self.ch.permissions_for.return_value.view_channel=False
        await self.s.collect(self.g);self.member.send.assert_not_awaited()
        self.assertEqual(self.n.counts(),{'skipped':1})
    async def test_missing_role_cache_no_dm(self):
        self.member.roles=[]
        await self.s.collect(self.g);self.member.send.assert_not_awaited()
    async def test_revocation_during_lookup(self):
        async def lookup(uid):
            self.n.preference(C,False,NOW)
            return self.member
        self.g.fetch_member.side_effect=lookup
        await self.s.collect(self.g);self.member.send.assert_not_awaited()
    async def test_lookup_timeout_backoff(self):
        self.g.fetch_member.side_effect=asyncio.TimeoutError()
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.g.fetch_member.assert_awaited_once()
        self.assertEqual(self.n.counts(),{'pending':1})
    async def test_forbidden_dm_terminal(self):
        self.member.send.side_effect=discord.Forbidden(SimpleNamespace(status=403,reason='test'),'blocked')
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once();self.assertEqual(self.n.counts(),{'unavailable':1})
    async def test_timeout_uncertain_no_retry(self):
        self.member.send.side_effect=asyncio.TimeoutError()
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once();self.assertEqual(self.n.counts(),{'uncertain':1})
    async def test_cancelled_send_uncertain(self):
        self.member.send.side_effect=asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):await self.s.collect(self.g)
        self.assertEqual(self.n.counts(),{'uncertain':1})
    async def test_disconnect_before_claim(self):
        async def lookup(uid):
            self.g.unavailable=True
            return self.member
        self.g.fetch_member.side_effect=lookup
        await self.s.collect(self.g);self.member.send.assert_not_awaited()
        self.assertEqual(self.n.counts(),{'pending':1})
    def interaction(self,user):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def test_opt_out_without_calendar_access(self):
        self.ch.permissions_for.return_value.view_channel=False
        i=self.interaction(self.member)
        await self.group.get_command('upozorneni').callback(i,False)
        self.assertFalse(self.n.enabled(C))
    async def test_diagnostics_owner_only(self):
        i=self.interaction(self.member)
        await self.tree.get_command('system',guild=self.guild).get_command('automatizace').callback(i)
        self.g.fetch_member.assert_not_awaited()
