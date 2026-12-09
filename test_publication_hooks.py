import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock,patch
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
    def publisher_fixture(self,legacy=False,owner=B,recorded=True):
        saved={'publisher_brief':W} if recorded else {}
        state=SimpleNamespace(guild=G,get=saved.get,put=saved.__setitem__)
        guild=SimpleNamespace(id=G)
        ch=MagicMock(spec=discord.TextChannel);ch.id=C;ch.guild=guild
        guild.get_channel=lambda cid:ch if cid==C else None
        name=IDENTITIES['brief'].replace('CYLAB','Polygon',1) if legacy else IDENTITIES['brief']
        hook=SimpleNamespace(id=W,type=discord.WebhookType.incoming,guild_id=G,channel_id=C,user=SimpleNamespace(id=owner),token='dummy',name=name,avatar='old')
        async def edit(**kwargs):
            if 'name' in kwargs:hook.name=kwargs['name']
            if 'avatar' in kwargs:hook.avatar='new'
            return SimpleNamespace(avatar=hook.avatar)
        hook.edit=AsyncMock(side_effect=edit)
        ch.webhooks=AsyncMock(return_value=[hook]);ch.create_webhook=AsyncMock(return_value=hook)
        svc=PublicationHooks(SimpleNamespace(user=SimpleNamespace(id=B)),state,{'brief':C})
        return svc,guild,ch,hook,saved
    async def test_legacy_requires_explicit_rename_before_send_or_avatar_refresh(self):
        svc,g,ch,h,saved=self.publisher_fixture(legacy=True)
        with self.assertRaises(ValueError):await svc.resolve(g,'brief',ch)
        with self.assertRaises(ValueError):await svc.refresh_avatar(g,'brief')
        h.edit.assert_not_awaited()
        self.assertEqual(await svc.provision(g,'brief'),'Ověřeno')
        self.assertIs(await svc.resolve(g,'brief',ch),h)
        self.assertEqual(saved['publisher_brief'],W)
        ch.create_webhook.assert_not_awaited()
    async def test_service_avatar_refresh_and_missing_asset(self):
        svc,g,ch,h,saved=self.publisher_fixture()
        with patch('publication_hooks.service_icon',return_value=None):
            self.assertEqual(await svc.refresh_avatar(g,'brief'),'Ikona služby zatím není v balíčku')
        h.edit.assert_not_awaited()
        with patch('publication_hooks.service_icon',return_value=b'png-test'):
            self.assertEqual(await svc.refresh_avatar(g,'brief'),'Ikona aktualizována a ověřena')
        self.assertEqual(h.edit.call_args.kwargs['avatar'],b'png-test')
        self.assertEqual(saved['publisher_brief'],W)
    async def test_foreign_publisher_never_mutated(self):
        svc,g,ch,h,_=self.publisher_fixture(owner=C)
        with patch('publication_hooks.service_icon',return_value=b'png-test'):
            with self.assertRaises(ValueError):await svc.refresh_avatar(g,'brief')
        h.edit.assert_not_awaited()
    async def test_legacy_name_collision_never_adopted(self):
        svc,g,ch,h,saved=self.publisher_fixture(legacy=True,recorded=False)
        with self.assertRaises(ValueError):await svc.provision(g,'brief')
        ch.create_webhook.assert_not_awaited()
        self.assertEqual(saved,{})
    async def test_new_publisher_uses_service_icon_and_persists_intent(self):
        svc,g,ch,h,saved=self.publisher_fixture(recorded=False)
        ch.webhooks.side_effect=[[],[h]]
        async def create(**kwargs):
            self.assertEqual(saved['publisher_pending_brief'],C)
            return h
        ch.create_webhook.side_effect=create
        with patch('publication_hooks.service_icon',return_value=b'png-test'):
            self.assertEqual(await svc.provision(g,'brief'),'Vytvořeno a ověřeno')
        self.assertEqual(ch.create_webhook.call_args.kwargs['avatar'],b'png-test')
        self.assertEqual(saved['publisher_brief'],W)
    def test_receipt_requires_exact_webhook(self):
        r={'service':'brief','id':5,'revision':1,'created':100}
        e=discord.Embed(title='Title',description='Body').set_footer(text=receipt_footer(r))
        m=SimpleNamespace(id=1,channel=SimpleNamespace(id=C),guild=SimpleNamespace(id=G),author=SimpleNamespace(id=W),webhook_id=W,content='',attachments=[],components=[],embeds=[e.copy()],created_at=datetime.fromtimestamp(200,timezone.utc))
        self.assertFalse(matches(m,r,e,B,G,C,1))
        self.assertTrue(matches(m,r,e,B,G,C,1,webhook_id=W))
        self.assertFalse(matches(m,r,e,B,G,C,1,webhook_id=C))
