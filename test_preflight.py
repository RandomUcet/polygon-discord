import json,sqlite3,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock,patch
import discord
from preflight import ReadOnlyDesk,check,inspect
from recovery import backup,verify,digest
from core import ROLE_KEYS,CHANNEL_KEYS
from experience import Cases
from desk import Desk

G=100000000000000000
BOT=G+500
OWNER=G+501
CASE=G+502
class LocalPreflightTests(unittest.TestCase):
    def test_legacy_and_missing_case_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cases.sqlite3'
            c=Cases(p);c.save(CASE,'open');c.db.close()
            before=digest(p);reader=ReadOnlyDesk(p)
            self.assertEqual(reader.phase(CASE),'open')
            self.assertEqual(reader.phase(CASE+1),'unknown')
            self.assertEqual(digest(p),before)
            absent=Path(d)/'absent.sqlite3'
            self.assertEqual(ReadOnlyDesk(absent).phase(CASE),'unknown')
            self.assertFalse(absent.exists())
    def test_current_case_phase(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cases.sqlite3';c=Desk(p)
            c.save(CASE,'open');c.track(CASE,OWNER,'support')
            c.db.execute("UPDATE desk_cases SET phase='closed'");c.db.commit();c.db.close()
            before=digest(p)
            self.assertEqual(ReadOnlyDesk(p).phase(CASE),'closed')
            self.assertEqual(digest(p),before)

    def test_pending_specialist_revocation_fails_closed_without_snapshot_write(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cases.sqlite3';c=Desk(p)
            mapped={'Infrastructure':G+1,'Engineering':G+2}
            c.save(CASE,'open');c.track(CASE,OWNER,'lab')
            c.record_route(CASE,OWNER,'lab',mapped)
            c.revoke_begin(CASE,OWNER,'lab',mapped);c.db.close()
            before=digest(p);reader=ReadOnlyDesk(p)
            with self.assertRaises(ValueError):reader.route(CASE,'lab',mapped)
            self.assertIn(str(CASE),reader.pending_routes)
            self.assertEqual(digest(p),before)
    def test_legacy_routing_schema_remains_readable(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cases.sqlite3';c=Desk(p)
            mapped={'Infrastructure':G+1,'Engineering':G+2}
            c.save(CASE,'open');c.track(CASE,OWNER,'lab')
            c.record_route(CASE,OWNER,'lab',mapped)
            c.db.execute('ALTER TABLE desk_routing DROP COLUMN revoking');c.db.commit();c.db.close()
            before=digest(p)
            self.assertEqual(ReadOnlyDesk(p).route(CASE,'lab',mapped),set(mapped.values()))
            self.assertEqual(digest(p),before)

class LivePreflightTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        data=self.root/'data';data.mkdir()
        inst=self.root/'installer';(inst/'state').mkdir(parents=True)
        self.roles={k:G+i+1 for i,k in enumerate(sorted(ROLE_KEYS))}
        self.channels={k:G+100+i for i,k in enumerate(sorted(CHANNEL_KEYS))}
        (inst/'state'/f'{G}.json').write_text(json.dumps(self.roles))
        (inst/'state'/f'{G}-server.json').write_text(json.dumps({'channels':self.channels}))
        self.state={'panel':G+300,'panel_message':G+301,'cases':G+302}
        (data/'state.json').write_text(json.dumps({'guild':G,'objects':self.state}))
        c=Cases(data/'cases.sqlite3');c.save(CASE,'open');c.db.close()
        self.snapshot=self.root/'snapshot';self.manifest=backup(data,inst,G,self.snapshot)
        self.member=SimpleNamespace(id=BOT,bot=True,_roles=[])
        self.panel=MagicMock(spec=discord.TextChannel);self.panel.id=self.state['panel'];self.panel.category_id=self.channels['feedback'];self.panel.overwrites={}
        self.msg=SimpleNamespace(id=self.state['panel_message'],author=SimpleNamespace(id=BOT),webhook_id=None,content='SECRET_PRIVATE_CONTENT',attachments=[],embeds=[],components=[])
        self.panel.fetch_message=AsyncMock(return_value=self.msg)
        self.g=SimpleNamespace(id=G,owner_id=OWNER,fetch_roles=AsyncMock(return_value=[SimpleNamespace(id=G,position=0,permissions=discord.Permissions.none(),managed=False)]),fetch_channels=AsyncMock(return_value=[self.panel]),fetch_member=AsyncMock(return_value=self.member))
        self.client=MagicMock()
        self.client.__aenter__.return_value=self.client
        self.client.user=SimpleNamespace(id=BOT,bot=True)
        self.client.login=AsyncMock();self.client.fetch_guild=AsyncMock(return_value=self.g)
        self.client.connect=AsyncMock();self.client.start=AsyncMock()
        self.factory=MagicMock(return_value=self.client)
    async def asyncTearDown(self):self.tmp.cleanup()
    async def test_rest_only_and_snapshot_unchanged(self):
        r=await check(self.snapshot,G,'SECRET_TOKEN',self.factory)
        self.client.login.assert_awaited_once_with('SECRET_TOKEN')
        self.client.connect.assert_not_awaited();self.client.start.assert_not_awaited()
        self.g.fetch_roles.assert_awaited_once();self.g.fetch_channels.assert_awaited_once()
        self.assertEqual(verify(self.snapshot,G),self.manifest)
        self.assertTrue(r['read_only']);self.assertFalse(r['production_ready'])
        self.assertFalse(r['gateway_connected']);self.assertFalse(r['live_workflows_verified'])
        self.assertNotIn('SECRET',str(r))
        self.assertTrue(any(x['area']=='evidence případů' for x in r['findings']))
    async def test_wrong_guild_stops_before_reads(self):
        self.g.id=G+1
        with self.assertRaises(ValueError):await check(self.snapshot,G,'token',self.factory)
        self.g.fetch_roles.assert_not_awaited()
    async def test_wrong_snapshot_stops_before_login(self):
        with self.assertRaises(ValueError):await check(self.snapshot,G+1,'token',self.factory)
        self.client.login.assert_not_awaited()
    async def test_wrong_bot_membership(self):
        self.member.id=BOT+1
        with self.assertRaises(ValueError):await check(self.snapshot,G,'token',self.factory)
        self.panel.fetch_message.assert_not_awaited()
    async def test_foreign_panel_author_is_finding(self):
        self.msg.author.id=OWNER
        r=await check(self.snapshot,G,'token',self.factory)
        self.assertTrue(any(x['area']=='panel' and 'identitu' in x['issues'][0] for x in r['findings']))
    async def test_snapshot_modification_detected(self):
        async def change(g):
            p=self.snapshot/'runtime'/'state.json'
            p.write_text(p.read_text()+' ')
            return self.g
        self.client.fetch_guild.side_effect=change
        with self.assertRaises(ValueError):await check(self.snapshot,G,'token',self.factory)
