import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from community_ui import sync_welcome_panel,WELCOME_IDS

class WelcomePanelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name);(self.root/'state').mkdir()
        self.state=self.root/'state'/'123-server.json'
        self.state.write_text(json.dumps({'channels':{'welcome':'200'},'messages':{'welcome':'300'}}))
        self.message=SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,
            embeds=[discord.Embed(title='Original').set_footer(text='POLYGON / START')],
            components=[],edit=AsyncMock())
        self.channel=MagicMock(spec=discord.TextChannel)
        self.channel.guild=SimpleNamespace(id=123)
        self.channel.fetch_message=AsyncMock(return_value=self.message)
        self.guild=SimpleNamespace(id=123,me=SimpleNamespace(id=900),get_channel=lambda cid:self.channel if cid==200 else None)
        self.view=discord.ui.View(timeout=None)
    async def asyncTearDown(self):
        self.tmp.cleanup()
    async def sync(self):
        return await sync_welcome_panel(self.guild,self.root,200,lambda:self.view)
    async def test_updates_components_only(self):
        self.assertEqual(await self.sync(),'updated')
        self.channel.fetch_message.assert_awaited_once_with(300)
        self.assertEqual(set(self.message.edit.call_args.kwargs),{'view','allowed_mentions'})
        self.assertIs(self.message.edit.call_args.kwargs['view'],self.view)
    async def test_repeat_is_noop(self):
        self.message.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=x) for x in WELCOME_IDS])]
        self.assertEqual(await self.sync(),'already-current')
        self.message.edit.assert_not_awaited()
    async def test_custom_controls_preserved(self):
        self.message.components=[SimpleNamespace(children=[SimpleNamespace(custom_id='custom:other')])]
        self.assertEqual(await self.sync(),'custom-components-preserved')
        self.message.edit.assert_not_awaited()
    async def test_link_button_preserved(self):
        self.message.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=None)])]
        self.assertEqual(await self.sync(),'custom-components-preserved')
        self.message.edit.assert_not_awaited()
    async def test_wrong_author(self):
        self.message.author.id=901
        self.assertEqual(await self.sync(),'unmanaged-message')
        self.message.edit.assert_not_awaited()
    async def test_unmanaged_footer(self):
        self.message.embeds=[discord.Embed(title='Custom')]
        self.assertEqual(await self.sync(),'unmanaged-message')
        self.message.edit.assert_not_awaited()
    async def test_missing_state(self):
        self.state.unlink()
        self.assertEqual(await self.sync(),'unavailable')
        self.channel.fetch_message.assert_not_awaited()
    async def test_channel_mismatch(self):
        self.state.write_text(json.dumps({'channels':{'welcome':'201'},'messages':{'welcome':'300'}}))
        self.assertEqual(await self.sync(),'state-mismatch')
        self.channel.fetch_message.assert_not_awaited()

    async def test_unrecognized_top_level_component_preserved(self):
        self.message.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=next(iter(WELCOME_IDS)))]),SimpleNamespace(type=17)]
        self.assertEqual(await self.sync(),'custom-components-preserved')
        self.message.edit.assert_not_awaited()

    async def test_old_controls_upgrade_in_place(self):
        old={'polygon:community:start:v1','polygon:community:roles:v1'}
        self.message.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=x) for x in old])]
        self.assertEqual(await self.sync(),'updated')
        self.assertEqual(set(self.message.edit.call_args.kwargs),{'view','allowed_mentions'})
