import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord
from discord import app_commands
from worker_health import WorkerHealth
from worker_health_ui import register
class WorkerUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client);self.guild=discord.Object(id=123)
        group=app_commands.Group(name='system',description='test');self.tree.add_command(group,guild=self.guild)
        self.g=SimpleNamespace(id=123,owner_id=99,fetch_member=AsyncMock())
        self.h=WorkerHealth();self.h.add('stats',600);self.h.add('gateway',300,False)
        workers={k:SimpleNamespace(is_running=lambda:False) for k in self.h.cycles}
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(SimpleNamespace(tree=self.tree),self.guild,self.h,workers,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
    async def asyncTearDown(self):await self.client.close()
    def interaction(self,uid=99):
        user=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,i):await self.group.get_command('sluzby').callback(i)
    async def test_nonowner_denied(self):
        await self.cmd(self.interaction(10));self.g.fetch_member.assert_not_awaited()
    async def test_owner_rechecked(self):
        i=self.interaction();self.g.fetch_member.return_value=self.interaction(10).user
        await self.cmd(i);self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_private_explicit_not_service_health(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.cmd(i);kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral'])
        e=str(kw['embed'].to_dict())
        for s in ('Smyčka neběží','Vypnuto konfigurací','neznamená úspěch'):self.assertIn(s,e)
