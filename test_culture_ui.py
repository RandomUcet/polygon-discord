import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from culture import Culture
from culture_ui import register

class CultureUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Culture(Path(self.tmp.name)/'culture.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree)
        self.gobj=discord.Object(id=123)
        self.forum=MagicMock(spec=discord.ForumChannel)
        self.forum.permissions_for.return_value=SimpleNamespace(view_channel=True)
        self.g=SimpleNamespace(id=123,owner_id=99,get_channel=lambda cid:self.forum if cid==200 else None)
        async def respond(i,text):await i.response.send_message(text,ephemeral=True)
        self.group,self.panel=register(self.bot,self.gobj,{'Moderator':111,'Administrator':112,'Community Manager':113},
            {'suggestions':200},self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,
            lambda i:i.guild.id==123)
        self.author=self.member(10);self.mod=self.member(20,[111]);self.voter=self.member(30)
        self.p=self.store.submit(10,'education','Workshop Linux','Praktické ukázky pro začátečníky.',False,True)['id']
    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],bot=False,pending=pending,is_timed_out=lambda:timed)
    def interaction(self,user):
        return SimpleNamespace(guild=self.g,user=user,response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    def publish(self):self.store.review(self.p,20,True,'Vhodné k hlasování')
    async def test_pending_private(self):
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        i.response.send_message.assert_awaited_once_with('Návrh není dostupný.',ephemeral=True)
        j=self.interaction(self.author);await self.cmd('detail',j,self.p)
        self.assertIn('embed',j.response.send_message.call_args.kwargs)
    async def test_no_self_approval(self):
        self.author.roles=[discord.Object(id=111)]
        i=self.interaction(self.author);await self.cmd('posoudit',i,self.p,True,'Důvod')
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_review_requires_confirmation_and_rechecks_role(self):
        i=self.interaction(self.mod);await self.cmd('posoudit',i,self.p,True,'Důvod')
        v=i.response.send_message.call_args.kwargs['view']
        self.assertEqual(self.store.get(self.p)['status'],'pending')
        self.mod.roles=[]
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(self.p)['status'],'pending')
    async def test_vote_change_remove(self):
        self.publish()
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        v=i.response.send_message.call_args.kwargs['view']
        await v.children[0].callback(i);self.assertEqual(self.store.counts(self.p)['yes'],1)
        await v.children[1].callback(i);self.assertEqual(self.store.counts(self.p)['no'],1)
        self.assertEqual(self.store.counts(self.p)['yes'],0)
        await v.children[3].callback(i);self.assertEqual(sum(self.store.counts(self.p).values()),0)
    async def test_vote_bound_to_original_user(self):
        self.publish()
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        v=i.response.send_message.call_args.kwargs['view']
        await v.children[0].callback(self.interaction(self.author))
        self.assertEqual(sum(self.store.counts(self.p).values()),0)
    async def test_vote_after_review_started_denied(self):
        self.publish()
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        v=i.response.send_message.call_args.kwargs['view']
        self.store.decide(self.p,20,'review','Posouzení')
        await v.children[0].callback(i)
        self.assertEqual(sum(self.store.counts(self.p).values()),0)
    async def test_access_denied_after_preview(self):
        self.publish()
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        v=i.response.send_message.call_args.kwargs['view']
        self.forum.permissions_for.return_value.view_channel=False
        await v.children[0].callback(i)
        self.assertEqual(sum(self.store.counts(self.p).values()),0)
    async def test_pending_and_timeout_cannot_submit(self):
        for member in [self.member(50,pending=True),self.member(51,timed=True)]:
            i=self.interaction(member);await self.cmd('pridat',i,app_commands.Choice(name='Lab',value='lab'))
            self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_optional_credit_not_disclosed(self):
        self.publish()
        i=self.interaction(self.voter);await self.cmd('detail',i,self.p)
        e=i.response.send_message.call_args.kwargs['embed'].to_dict()
        self.assertNotIn('<@10>',str(e))
    async def test_moderator_hide_and_public_access(self):
        self.publish()
        i=self.interaction(self.mod);await self.cmd('skryt',i,self.p,'Porušení pravidel')
        v=i.response.send_message.call_args.kwargs['view']
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(self.p)['status'],'hidden')
        j=self.interaction(self.voter);await self.cmd('detail',j,self.p)
        self.assertNotIn('embed',j.response.send_message.call_args.kwargs)
    async def test_panel_is_persistent(self):
        self.assertTrue(self.panel().is_persistent())
