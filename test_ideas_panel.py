import tempfile,unittest,json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from culture_ui import sync_ideas_panel,IDEAS_IDS,SEED_TEXT

class IdeasPanelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);(self.root/'state').mkdir()
        self.state=self.root/'state'/'123-server.json'
        self.state.write_text(json.dumps({'channels':{'suggestions':'200'},'forums':{'suggestions':'300'}}))
        self.g=SimpleNamespace(id=123)
        self.m=SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,content=SEED_TEXT,components=[],edit=AsyncMock())
        self.t=MagicMock(spec=discord.Thread)
        self.t.id=300;self.t.guild=self.g;self.t.parent_id=200;self.t.owner_id=900;self.t.archived=False;self.t.locked=False
        self.t.fetch_message=AsyncMock(return_value=self.m)
        self.bot=SimpleNamespace(user=SimpleNamespace(id=900),fetch_channel=AsyncMock(return_value=self.t))
        self.view=discord.ui.View(timeout=None)
    async def asyncTearDown(self):self.tmp.cleanup()
    async def sync(self):return await sync_ideas_panel(self.bot,self.g,self.root,200,lambda:self.view)
    async def test_updates_only_components(self):
        self.assertEqual(await self.sync(),'updated')
        self.t.fetch_message.assert_awaited_once_with(300)
        self.assertEqual(set(self.m.edit.call_args.kwargs),{'view','allowed_mentions'})
    async def test_idempotent(self):
        self.m.components=[SimpleNamespace(children=[SimpleNamespace(custom_id=x) for x in IDEAS_IDS])]
        self.assertEqual(await self.sync(),'already-current')
        self.m.edit.assert_not_awaited()
    async def test_archived_or_locked(self):
        self.t.archived=True
        self.assertEqual(await self.sync(),'archived-or-locked')
        self.t.archived=False;self.t.locked=True
        self.assertEqual(await self.sync(),'archived-or-locked')
        self.t.fetch_message.assert_not_awaited()
    async def test_author_mismatch(self):
        self.m.author.id=901
        self.assertEqual(await self.sync(),'unmanaged-message')
        self.m.edit.assert_not_awaited()
    async def test_content_mismatch(self):
        self.m.content='Changed manually'
        self.assertEqual(await self.sync(),'unmanaged-message')
        self.m.edit.assert_not_awaited()
    async def test_custom_component(self):
        self.m.components=[SimpleNamespace(children=[SimpleNamespace(custom_id='custom')])]
        self.assertEqual(await self.sync(),'custom-components-preserved')
        self.m.edit.assert_not_awaited()
    async def test_wrong_parent(self):
        self.t.parent_id=201
        self.assertEqual(await self.sync(),'unmanaged-thread')
        self.t.fetch_message.assert_not_awaited()
