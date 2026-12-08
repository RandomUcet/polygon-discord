import tempfile,unittest,asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from desk import Desk
from moderation import Moderation
from audit_stream import AuditStream
from guard import Guard
from guard_containment import Containment,ContainmentService
G=100000000000000001
OWNER=G+1
CH=G+2
class ContainmentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db');self.now=1800000000
        self.a=AuditStream(self.m,self.d,lambda:self.now);self.a.start()
        self.guard=Guard(self.a,lambda:self.now,lambda:0)
        self.guard.configure('raid',True,3,60,OWNER)
        for uid in (G+3,G+4,G+5):self.incident=self.guard.join(uid,[])
        self.guard.resolve(self.incident,OWNER,'confirmed')
        self.store=Containment(self.guard)
        self.g=SimpleNamespace(id=G,owner_id=OWNER,unavailable=False,fetch_member=AsyncMock(return_value=SimpleNamespace(id=OWNER,bot=False,pending=False,is_timed_out=lambda:False)))
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.id=CH;self.ch.guild=self.g;self.ch.slowmode_delay=2
        async def edit(**kw):self.ch.slowmode_delay=kw['slowmode_delay']
        self.ch.edit=AsyncMock(side_effect=edit)
        self.bot=SimpleNamespace(installed=True,is_ready=lambda:True,fetch_guild=AsyncMock(return_value=self.g),fetch_channel=AsyncMock(return_value=self.ch))
        self.audit=MagicMock();self.audit.active.return_value=True;self.audit.visible_public.return_value=True
        self.s=ContainmentService(self.bot,discord.Object(id=G),self.audit,self.store)
    async def asyncTearDown(self):
        self.m.db.close();self.d.db.close();self.tmp.cleanup()
    def begin(self):return self.store.begin(self.incident,CH,OWNER,2,30)
    async def test_apply_and_restore_only_slowmode(self):
        cid=self.begin()
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER),'active')
        self.assertEqual(self.ch.slowmode_delay,30)
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER,True),'restored')
        self.assertEqual(self.ch.slowmode_delay,2)
        self.assertEqual(set(self.ch.edit.call_args.kwargs),{'slowmode_delay','reason'})
    async def test_drift_does_not_overwrite(self):
        cid=self.begin();await self.s.mutate(self.g,cid,OWNER)
        self.ch.slowmode_delay=50;self.ch.edit.reset_mock()
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER,True),'active')
        self.ch.edit.assert_not_awaited()
    async def test_ambiguous_apply_no_blind_retry(self):
        cid=self.begin()
        async def edit(**kw):
            self.ch.slowmode_delay=kw['slowmode_delay'];raise RuntimeError('lost response')
        self.ch.edit.side_effect=edit
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER),'uncertain_apply')
        with self.assertRaises(ValueError):await self.s.mutate(self.g,cid,OWNER)
        self.ch.edit.assert_awaited_once()
        self.assertEqual(self.store.reconcile(cid,30,OWNER),'active')
    async def test_restart_pending_requires_reconciliation(self):
        cid=self.begin();other=Containment(self.guard)
        self.assertEqual(other.get(cid)['state'],'uncertain_apply')
        self.assertEqual(other.reconcile(cid,2,OWNER),'not_applied')
        self.ch.edit.assert_not_awaited()
    async def test_private_channel_or_owner_drift_denied(self):
        cid=self.begin();self.audit.visible_public.return_value=False
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER),'uncertain_apply')
        self.ch.edit.assert_not_awaited()
        self.store.reconcile(cid,2,OWNER);cid=self.begin()
        self.audit.visible_public.return_value=True
        self.bot.fetch_guild.return_value=SimpleNamespace(id=G,owner_id=OWNER+1)
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER),'uncertain_apply')
        self.ch.edit.assert_not_awaited()
    async def test_incident_age_and_duplicate_guard(self):
        cid=self.begin()
        with self.assertRaises(ValueError):self.begin()
        self.now+=3601
        with self.assertRaises(ValueError):self.store.begin(self.incident,CH+1,OWNER,0,20)
    async def test_audit_pause_stops_apply_but_not_restore(self):
        cid=self.begin();await self.s.mutate(self.g,cid,OWNER)
        self.audit.active.return_value=False;self.a.pause()
        self.assertEqual(await self.s.mutate(self.g,cid,OWNER,True),'restored')
    async def test_reconcile_unknown_value_no_mutation(self):
        cid=self.begin();other=Containment(self.guard)
        with self.assertRaises(ValueError):other.reconcile(cid,99,OWNER)
        self.assertEqual(other.get(cid)['state'],'uncertain_apply')
        self.ch.edit.assert_not_awaited()
    async def test_no_increase_or_excessive_delay(self):
        for before,after in [(10,5),(10,10),(0,121)]:
            with self.assertRaises(ValueError):self.store.begin(self.incident,CH,OWNER,before,after)

    async def test_owner_can_close_external_drift_without_edit(self):
        cid=self.begin();await self.s.mutate(self.g,cid,OWNER)
        self.ch.slowmode_delay=50;self.ch.edit.reset_mock()
        self.assertEqual(await self.s.accept_external(self.g,cid,OWNER),'external_change')
        self.assertEqual(self.store.get(cid)['external_delay'],50)
        self.assertEqual(self.store.pending(),[])
        self.ch.edit.assert_not_awaited()
        self.assertEqual(self.store.get(cid)['before_delay'],2)
        with self.assertRaises(ValueError):await self.s.mutate(self.g,cid,OWNER,True)
        self.assertIsNotNone(self.begin())
    async def test_external_close_rejects_applied_value_and_owner_drift(self):
        cid=self.begin();await self.s.mutate(self.g,cid,OWNER)
        self.ch.edit.reset_mock()
        with self.assertRaises(ValueError):await self.s.accept_external(self.g,cid,OWNER)
        self.ch.slowmode_delay=50
        self.bot.fetch_guild.return_value=SimpleNamespace(id=G,owner_id=OWNER+1)
        with self.assertRaises(ValueError):await self.s.accept_external(self.g,cid,OWNER)
        self.assertEqual(self.store.get(cid)['state'],'active')
        self.ch.edit.assert_not_awaited()
    async def test_uncertain_external_close_only_for_distinct_value(self):
        cid=self.begin();other=Containment(self.guard)
        for observed in (2,30,-1,21601):
            with self.assertRaises(ValueError):other.accept_external(cid,observed,OWNER)
        self.assertEqual(other.accept_external(cid,45,OWNER),'external_change')
        self.assertEqual(other.get(cid)['external_delay'],45)
        self.assertEqual(Containment(self.guard).get(cid)['state'],'external_change')
        self.ch.edit.assert_not_awaited()
    async def test_active_original_value_can_be_acknowledged_without_claiming_restore(self):
        cid=self.begin();await self.s.mutate(self.g,cid,OWNER)
        self.ch.slowmode_delay=2;self.ch.edit.reset_mock()
        self.assertEqual(await self.s.accept_external(self.g,cid,OWNER),'external_change')
        self.assertEqual(self.store.get(cid)['external_delay'],2)
        self.ch.edit.assert_not_awaited()
