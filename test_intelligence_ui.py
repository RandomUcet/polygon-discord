import unittest,json
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from intelligence_ui import register,PERSONAL,AGG,OPS,WORK_GROUPS,MOD_TASKS
class IntelligenceUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree,installed=True,fetch_guild=AsyncMock())
        self.g=SimpleNamespace(id=123,owner_id=99,fetch_member=AsyncMock(),fetch_roles=AsyncMock())
        self.bot.fetch_guild.return_value=self.g
        self.store=MagicMock()
        self.store.personal.return_value=dict.fromkeys(PERSONAL,2)
        self.store.aggregate.return_value=dict.fromkeys(AGG,3)
        self.store.operations.return_value=dict.fromkeys(OPS,4)
        self.store.operations_detail.return_value={k:dict.fromkeys([metric for metric,_ in metrics],4) for k,(_,metrics,_) in WORK_GROUPS.items()}
        self.store.moderation_backlog.return_value={k:2 for k,_,_ in MOD_TASKS}
        self.store.achievements.return_value=[{'key':'first','label':'První výzva','value':1,'target':1,'earned':True}]
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,discord.Object(id=123),self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123,{'Moderator':5,'Administrator':6})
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
        self.store.aggregate.assert_not_called();self.store.operations.assert_not_called();self.store.operations_detail.assert_not_called()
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

    def moderator(self):
        i=self.interaction()
        i.user.roles=[discord.Object(id=5)];i.user._roles=[5]
        self.g.fetch_member.return_value=i.user
        self.g.fetch_roles.return_value=[
            SimpleNamespace(id=123,permissions=discord.Permissions.none()),
            SimpleNamespace(id=5,permissions=discord.Permissions(moderate_members=True)),
            SimpleNamespace(id=6,permissions=discord.Permissions.none())]
        return i
    async def test_moderator_workbench_aggregate_only(self):
        i=self.moderator()
        await self.cmd('moderace',i)
        self.store.moderation_backlog.assert_called_once_with(i.user.id)
        self.store.operations_detail.assert_not_called()
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral']);self.assertEqual(len(kw['embed'].fields),4)
        self.assertNotIn('Community Desk',str(kw['embed'].to_dict()))
    async def test_moderator_role_loss_and_owner_drift_deny(self):
        i=self.moderator();i.user._roles=[]
        await self.cmd('moderace',i)
        self.store.moderation_backlog.assert_not_called()
        i=self.interaction(99);self.g.fetch_member.return_value=i.user
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=88)
        await self.cmd('provoz',i)
        self.store.operations_detail.assert_not_called()
    async def test_owner_dashboard_uses_grouped_counts_and_synced_links(self):
        i=self.interaction(99);self.g.fetch_member.return_value=i.user
        self.bot.command_ids={'desk prehled':12345}
        await self.cmd('provoz',i)
        card=i.followup.send.call_args.kwargs['embed']
        self.assertEqual(len(card.fields),5)
        self.assertIn('</desk prehled:12345>',str(card.to_dict()))
        self.store.operations.assert_not_called()
