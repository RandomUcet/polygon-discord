import unittest,json
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from intelligence_ui import register,PERSONAL,AGG,OPS
class IntelligenceUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree,installed=True)
        self.g=SimpleNamespace(id=123,owner_id=99,fetch_member=AsyncMock())
        self.store=MagicMock()
        self.store.personal.return_value=dict.fromkeys(PERSONAL,2)
        self.store.aggregate.return_value=dict.fromkeys(AGG,3)
        self.store.operations.return_value=dict.fromkeys(OPS,4)
        self.store.achievements.return_value=[{'key':'first','label':'První výzva','value':1,'target':1,'earned':True}]
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,discord.Object(id=123),self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
    async def asyncTearDown(self):await self.client.close()
    def interaction(self,uid=10,pending=False):
        user=SimpleNamespace(id=uid,bot=False,pending=pending,is_timed_out=lambda:False)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    async def test_member_report_is_private_and_bound_to_self(self):
        i=self.interaction();await self.cmd('moje',i,2025,1)
        self.assertEqual(self.store.personal.call_args.args[0],10)
        self.assertTrue(i.response.send_message.call_args.kwargs['ephemeral'])
    async def test_member_cannot_query_aggregate_or_ops(self):
        i=self.interaction();await self.cmd('souhrn',i,2025,1)
        await self.cmd('provoz',self.interaction())
        self.store.aggregate.assert_not_called();self.store.operations.assert_not_called()
    async def test_owner_recheck(self):
        i=self.interaction(99);self.g.fetch_member.return_value=self.interaction(10).user
        await self.cmd('souhrn',i,2025,1)
        self.store.aggregate.assert_not_called()
    async def test_owner_export_has_definitions(self):
        i=self.interaction(99);self.g.fetch_member.return_value=i.user
        await self.cmd('souhrn',i,2025,1)
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral'])
        report=json.load(kw['file'].fp)
        self.assertEqual(report['metrics'],dict.fromkeys(AGG,3))
        self.assertEqual(report['definitions'],AGG)
        self.assertIn('Registrace nejsou docházka',report['limitations'])
        kw['file'].close()
    async def test_pending_user_denied(self):
        await self.cmd('odznaky',self.interaction(pending=True))
        self.store.achievements.assert_not_called()
    async def test_db_failure_no_false_zero(self):
        import sqlite3
        self.store.personal.side_effect=sqlite3.OperationalError('unavailable')
        i=self.interaction();await self.cmd('moje',i,2025,1)
        self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
    async def test_awards_private(self):
        i=self.interaction();await self.cmd('odznaky',i)
        self.store.achievements.assert_called_once_with(10)
        self.assertTrue(i.response.send_message.call_args.kwargs['ephemeral'])
    async def test_operations_does_not_claim_health(self):
        i=self.interaction(99);self.g.fetch_member.return_value=i.user
        await self.cmd('provoz',i)
        self.assertIn('není důkazem',i.followup.send.call_args.kwargs['embed'].description)
