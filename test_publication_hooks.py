import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from publication_hooks import PublicationHooks,IDENTITIES
from editorial_delivery import matches,receipt_footer
from datetime import datetime,timezone

G=100000000000000001
C=100000000000000002
B=100000000000000003
W=100000000000000004
class HookTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolve_and_no_fallback(self):
        state=SimpleNamespace(guild=G,get=lambda k:W if k=='publisher_brief' else None)
        guild=SimpleNamespace(id=G)
        ch=MagicMock(spec=discord.TextChannel);ch.id=C;ch.guild=guild
        ch.send=AsyncMock();guild.get_channel=lambda cid:ch if cid==C else None
        hook=SimpleNamespace(id=W,type=discord.WebhookType.incoming,guild_id=G,channel_id=C,user=SimpleNamespace(id=B),token='dummy',name=IDENTITIES['brief'],send=AsyncMock(side_effect=TimeoutError()))
        ch.webhooks=AsyncMock(return_value=[hook])
        svc=PublicationHooks(SimpleNamespace(user=SimpleNamespace(id=B)),state,{'brief':C})
        self.assertIs(await svc.resolve(guild,'brief',ch),hook)
        with self.assertRaises(TimeoutError):await svc.send(ch,hook,content='test')
        ch.send.assert_not_awaited()
        hook.user=SimpleNamespace(id=C)
        with self.assertRaises(ValueError):await svc.resolve(guild,'brief',ch)
    def test_receipt_requires_exact_webhook(self):
        r={'service':'brief','id':5,'revision':1,'created':100}
        e=discord.Embed(title='Title',description='Body').set_footer(text=receipt_footer(r))
        m=SimpleNamespace(id=1,channel=SimpleNamespace(id=C),guild=SimpleNamespace(id=G),author=SimpleNamespace(id=W),webhook_id=W,content='',attachments=[],components=[],embeds=[e.copy()],created_at=datetime.fromtimestamp(200,timezone.utc))
        self.assertFalse(matches(m,r,e,B,G,C,1))
        self.assertTrue(matches(m,r,e,B,G,C,1,webhook_id=W))
        self.assertFalse(matches(m,r,e,B,G,C,1,webhook_id=C))
