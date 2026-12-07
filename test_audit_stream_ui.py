import unittest,asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from audit_stream_ui import AuditService,policy
from audit_stream import STREAMS
G=123
BOT=99
class RoleKey(discord.Object):
    def is_default(self):return False
class AuditUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.default=discord.Object(id=G);self.staff=[RoleKey(id=5),RoleKey(id=6)]
        self.g=SimpleNamespace(id=G,owner_id=88,default_role=self.default,me=discord.Object(id=BOT),unavailable=False)
        self.g.get_role=lambda rid:next(r for r in self.staff if r.id==rid)
        self.state=MagicMock()
        self.ids={'audit_category':200,'audit_reports':201,'audit_hook_reports':202}
        self.state.get.side_effect=self.ids.get
        self.store=MagicMock();self.store.ready.return_value=True;self.store.claim.return_value=True
        self.store.due.return_value=[{'id':1,'stream':'reports','event':'flood_signal','subject':'10','object_id':'300','actor':None,'created':100}]
        self.bot=SimpleNamespace(user=SimpleNamespace(id=BOT),installed=True,is_ready=lambda:True,fetch_channel=AsyncMock(),get_channel=MagicMock())
        self.s=AuditService(self.bot,discord.Object(id=G),self.state,{'Administrator':5,'Moderator':6},{'general':300},self.store,True)
        self.cat=MagicMock(spec=discord.CategoryChannel);self.cat.guild=self.g;self.cat.id=200
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.guild=self.g;self.ch.id=201;self.ch.category_id=200
        for c in (self.cat,self.ch):
            c.overwrites=policy(self.g,self.staff,self.g.me)
            c.permissions_for.return_value=SimpleNamespace(view_channel=False)
        self.hook=SimpleNamespace(id=202,type=discord.WebhookType.incoming,channel_id=201,guild_id=G,user=SimpleNamespace(id=BOT),token='synthetic-token',send=AsyncMock(return_value=SimpleNamespace(id=203,webhook_id=202,channel=self.ch)))
        self.ch.webhooks=AsyncMock(return_value=[self.hook])
        self.bot.fetch_channel.side_effect=lambda cid:{200:self.cat,201:self.ch}[cid]
        self.embed=lambda t,d,c,s:discord.Embed(title=t,description=d,color=c)
    async def test_private_verified_webhook(self):
        await self.s.collect(self.g,self.embed)
        self.hook.send.assert_awaited_once()
        kw=self.hook.send.call_args.kwargs
        self.assertNotIn('synthetic-token',str(kw['embed'].to_dict()))
        self.store.finish.assert_called_once_with(self.store.due.return_value[0],'sent',(201,202,203))
    async def test_acl_drift_blocks_send(self):
        self.ch.overwrites[self.default]=discord.PermissionOverwrite(view_channel=True)
        await self.s.collect(self.g,self.embed)
        self.hook.send.assert_not_awaited();self.store.claim.assert_not_called()
    async def test_foreign_webhook_blocks(self):
        self.hook.user.id=98
        await self.s.collect(self.g,self.embed);self.hook.send.assert_not_awaited()
    async def test_extra_webhook_blocks(self):
        self.ch.webhooks.return_value.append(SimpleNamespace(id=333))
        await self.s.collect(self.g,self.embed);self.hook.send.assert_not_awaited()
    async def test_moved_channel_blocks(self):
        self.ch.category_id=999
        await self.s.collect(self.g,self.embed);self.hook.send.assert_not_awaited()
    async def test_ambiguous_send_not_retried(self):
        self.hook.send.side_effect=asyncio.TimeoutError()
        await self.s.collect(self.g,self.embed)
        self.store.finish.assert_called_once_with(self.store.due.return_value[0],'uncertain')
    async def test_inactive_no_network(self):
        self.store.ready.return_value=False
        await self.s.collect(self.g,self.embed);self.bot.fetch_channel.assert_not_awaited()
    async def test_raw_message_public_only_no_content(self):
        ch=MagicMock(spec=discord.TextChannel);ch.id=300;ch.guild=self.g
        ch.permissions_for.return_value=SimpleNamespace(view_channel=True)
        self.bot.get_channel.return_value=ch
        p=SimpleNamespace(guild_id=G,channel_id=300,message_id=400,data={'content':'SECRET'})
        self.s.raw_message(p,'message_edit')
        self.store.record.assert_called_once_with('messages','message_edit',subject=300,object_id=400,actor=None)
        self.store.record.reset_mock();ch.permissions_for.return_value.view_channel=False
        self.s.raw_message(p,'message_delete');self.store.record.assert_not_called()
    async def test_guard_never_punishes(self):
        ch=MagicMock(spec=discord.TextChannel);ch.id=300;ch.guild=self.g
        ch.permissions_for.return_value=SimpleNamespace(view_channel=True)
        m=SimpleNamespace(author=SimpleNamespace(id=10,bot=False),webhook_id=None,channel=ch)
        for _ in range(8):self.s.message(m)
        self.store.record.assert_called_once_with('reports','flood_signal',10,300)
    async def test_acl_policy_staff_read_only(self):
        p=policy(self.g,self.staff,self.g.me)
        self.assertFalse(p[self.default].view_channel)
        self.assertFalse(p[self.staff[0]].manage_webhooks);self.assertFalse(p[self.staff[0]].send_messages)
        self.assertTrue(p[self.g.me].manage_webhooks)

    async def test_unverified_receipt_not_marked_sent(self):
        self.hook.send.return_value.webhook_id=999
        await self.s.collect(self.g,self.embed)
        self.store.finish.assert_called_once_with(self.store.due.return_value[0],'uncertain')
