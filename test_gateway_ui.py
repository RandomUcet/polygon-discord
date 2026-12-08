import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord
from discord import app_commands
from gateway import Result
from gateway_ui import register
class GatewayUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.guild=discord.Object(id=123)
        group=app_commands.Group(name='system',description='test');self.tree.add_command(group,guild=self.guild)
        self.bot=SimpleNamespace(tree=self.tree,installed=True,fetch_guild=AsyncMock())
        self.g=SimpleNamespace(id=123,owner_id=99,fetch_member=AsyncMock())
        self.bot.fetch_guild.return_value=self.g
        self.service=SimpleNamespace(report=lambda:{'cyris':Result('ok',100,(('Běžící verze','2.6.0'),),100),'readiness':Result('unavailable',200,(),100),'intranet':Result('disabled',0),'release':Result('verified',200,(('Verze vydání','v2.7.0'),),200)})
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,self.guild,self.service,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
    async def asyncTearDown(self):await self.client.close()
    def interaction(self,uid=99):
        u=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,i):await self.group.get_command('infrastruktura').callback(i)
    async def test_nonowner_denied_before_rest(self):
        i=self.interaction(10);await self.cmd(i)
        self.g.fetch_member.assert_not_awaited()
        self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
    async def test_owner_rechecked(self):
        i=self.interaction();self.g.fetch_member.return_value=self.interaction(10).user
        await self.cmd(i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_private_status_explicit_states(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.cmd(i)
        kw=i.followup.send.call_args.kwargs;self.assertTrue(kw['ephemeral'])
        e=str(kw['embed'].to_dict())
        for s in ('2.6.0','v2.7.0','Nepřipojeno','Odpověď nelze ověřit','Poslední ověřená odpověď'):self.assertIn(s,e)
        self.assertNotIn('https://',e)
        self.assertIn('CYLAB / CloudStack',e)
        self.assertIn('CzechCybertron / akce',e)
        self.assertIn('bez ověřeného adaptéru',e)
    async def test_optional_dependency_degradation_displayed_privately(self):
        self.service.report=lambda:{'readiness':Result('optional_degraded',100,(('mail','down'),),100)}
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.cmd(i)
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral'])
        e=str(kw['embed'].to_dict())
        self.assertIn('Jádro dostupné',e);self.assertIn('mail: nedostupné',e)
        self.assertNotIn('Kontrola OK',e)

    async def test_owner_drift_denies_report(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=88)
        await self.cmd(i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_cylab_legacy_failure_and_ctf_boundary(self):
        self.service.report=lambda:{'intranet':Result('degraded_untimestamped',100,(('Databáze','disconnected'),),100)}
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.cmd(i)
        e=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('bez časového razítka',e);self.assertIn('CYLAB / CTF',e)
        self.assertNotIn('Čas zdroje',e)
