import tempfile,unittest,asyncio
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from culture import Culture
from digests import Digests,periods,WINDOW
from digest_ui import DigestService
from intelligence_ui import AGG,OPS

OWNER=100000000000000001
OTHER=OWNER+1
def ts(y,m,d,h=0):return int(datetime(y,m,d,h,tzinfo=timezone.utc).timestamp())
class DigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.c=Culture(Path(self.tmp.name)/'culture.db')
        self.now=ts(2026,11,30);self.s=Digests(self.c,lambda:self.now)
    def tearDown(self):
        self.c.db.close();self.tmp.cleanup()
    def enable(self,kind='weekly'):
        self.s.configure(kind,OWNER,True)
        self.now=ts(2026,12,7,1) if kind=='weekly' else ts(2026,12,1,1)
    def test_calendar_boundaries(self):
        p=periods(ts(2024,3,1))
        self.assertEqual(p['monthly'],(ts(2024,2,1),ts(2024,3,1)))
        self.assertEqual(periods(ts(2027,1,4))['weekly'],(ts(2026,12,28),ts(2027,1,4)))
    def test_default_off(self):self.assertEqual(list(self.s.due(OWNER)),[])
    def test_no_backfill(self):
        self.now=ts(2026,12,7,1);self.s.configure('weekly',OWNER,True)
        self.assertEqual(list(self.s.due(OWNER)),[])
    def test_owner_transfer(self):
        self.enable();self.assertEqual(list(self.s.due(OTHER)),[])
        self.assertEqual(len(list(self.s.due(OWNER))),1)
    def test_expired_window(self):
        self.enable();self.now=ts(2026,12,7)+WINDOW
        self.assertEqual(list(self.s.due(OWNER)),[])
    def test_single_durable_attempt(self):
        self.enable();kind,start,end=list(self.s.due(OWNER))[0]
        self.assertTrue(self.s.claim(kind,start,end,OWNER,{'metrics':{'example':2}}))
        self.assertFalse(self.s.claim(kind,start,end,OWNER,{}))
        self.assertEqual(self.s.recover(),1);self.assertEqual(self.s.history(OWNER)[0]['state'],'uncertain')
        self.assertEqual(list(Digests(self.c,lambda:self.now).due(OWNER)),[])
        self.assertEqual(self.s.history(OTHER),[])
    def test_revocation_before_claim(self):
        self.enable();kind,start,end=list(self.s.due(OWNER))[0]
        self.s.configure(kind,OWNER,False)
        self.assertFalse(self.s.claim(kind,start,end,OWNER,{}))
    def test_monthly_independent(self):
        self.enable('monthly')
        self.assertEqual(list(self.s.due(OWNER)),[('monthly',ts(2026,11,1),ts(2026,12,1))])

class DigestServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.c=Culture(Path(self.tmp.name)/'culture.db')
        self.now=ts(2026,11,30);self.store=Digests(self.c,lambda:self.now)
        self.store.configure('weekly',OWNER,True);self.now=ts(2026,12,7,1)
        self.member=SimpleNamespace(id=OWNER,bot=False,pending=False,is_timed_out=lambda:False,send=AsyncMock())
        self.g=SimpleNamespace(id=123,owner_id=OWNER,unavailable=False,fetch_member=AsyncMock(return_value=self.member))
        self.guild=discord.Object(id=123);self.client=discord.Client(intents=discord.Intents.none())
        tree=app_commands.CommandTree(self.client);tree.add_command(app_commands.Group(name='prehledy',description='test'),guild=self.guild)
        self.bot=SimpleNamespace(installed=True,is_ready=lambda:True,tree=tree,fetch_guild=AsyncMock(return_value=self.g))
        self.intelligence=MagicMock()
        self.intelligence.aggregate.return_value=dict.fromkeys(AGG,2)
        self.intelligence.operations.return_value=dict.fromkeys(OPS,3)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.s=DigestService(self.bot,self.guild,self.store,self.intelligence,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.group=self.s.register()
    async def asyncTearDown(self):
        self.c.db.close();self.tmp.cleanup();await self.client.close()
    async def test_send_once_and_aggregate_only(self):
        self.intelligence.aggregate.return_value['unexpected_private']='SECRET'
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once()
        e=self.member.send.call_args.kwargs['embed'];self.assertNotIn('SECRET',str(e.to_dict()))
        self.assertLessEqual(len(e.fields),25);self.assertLessEqual(len(e),6000)
        self.assertEqual(self.store.history(OWNER)[0]['state'],'sent')
    async def test_fresh_owner_mismatch(self):
        self.bot.fetch_guild.return_value=SimpleNamespace(owner_id=OTHER)
        await self.s.collect(self.g);self.member.send.assert_not_awaited()
    async def test_no_due_no_rest(self):
        self.store.configure('weekly',OWNER,False)
        await self.s.collect(self.g);self.bot.fetch_guild.assert_not_awaited()
    async def test_timeout_not_retried(self):
        self.member.send.side_effect=asyncio.TimeoutError()
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once();self.assertEqual(self.store.history(OWNER)[0]['state'],'uncertain')
    async def test_forbidden_terminal(self):
        self.member.send.side_effect=discord.Forbidden(SimpleNamespace(status=403,reason='test'),'blocked')
        await self.s.collect(self.g);await self.s.collect(self.g)
        self.member.send.assert_awaited_once();self.assertEqual(self.store.history(OWNER)[0]['state'],'unavailable')
    async def test_cancelled_send(self):
        self.member.send.side_effect=asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):await self.s.collect(self.g)
        self.assertEqual(self.store.history(OWNER)[0]['state'],'uncertain')
    async def test_source_error_no_false_zero(self):
        self.intelligence.aggregate.side_effect=RuntimeError('test')
        with self.assertRaises(RuntimeError):await self.s.collect(self.g)
        self.member.send.assert_not_awaited();self.assertEqual(self.store.history(OWNER),[])
    def interaction(self,uid=OWNER):
        u=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
        r=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        r.is_done=lambda:bool(r.defer.await_count or r.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u,response=r,followup=SimpleNamespace(send=AsyncMock()))
    async def test_nonowner_and_confirmation(self):
        cmd=self.group.get_command('digest').callback;choice=app_commands.Choice(name='Měsíční',value='monthly')
        await cmd(self.interaction(OTHER),choice,True,True)
        self.bot.fetch_guild.assert_not_awaited()
        await cmd(self.interaction(),choice,True,False)
        self.assertFalse(self.store.policies()['monthly']['enabled'])
        await cmd(self.interaction(),choice,True,True)
        self.assertTrue(self.store.policies()['monthly']['enabled'])
