"""Independent cycle-2 Desk interaction tests (coordination #52)."""
import asyncio
import unittest
from unittest.mock import AsyncMock
import discord
import desk
import test_desk_ui as fixtures


@unittest.skipUnless(hasattr(desk, "desk_rank"), "Requires scoped Desk PR #47")
class DeskLifecycleQA(unittest.IsolatedAsyncioTestCase):
    # Reuse the production command registration and transport-only fixture,
    # not the original test methods (no duplicate discovery).
    asyncSetUp = fixtures.DeskUITests.asyncSetUp
    asyncTearDown = fixtures.DeskUITests.asyncTearDown
    member = fixtures.DeskUITests.member
    interaction = fixtures.DeskUITests.interaction
    cmd = fixtures.DeskUITests.cmd
    confirm = fixtures.DeskUITests.confirm
    archive_fixture = fixtures.DeskUITests.archive_fixture

    def remove_supervisor(self):
        # REST member record changes, while guild role object still exists.
        self.manager._roles = []
        self.manager.roles = []

    async def test_delete_rechecks_supervisor_after_webhook_read(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation, self.store)
        await self.confirm(self.interaction())
        async def webhooks():
            self.remove_supervisor()
            return []
        self.c.webhooks = AsyncMock(side_effect=webhooks)
        async def delete(**kwargs):
            self.g.fetch_channels.return_value = []
        self.c.delete = AsyncMock(side_effect=delete)
        await self.cmd("smazat", self.interaction(self.manager), "Hotovo", True)
        self.c.delete.assert_not_awaited()
        self.assertIsNone(self.store.meta(300)["delete_actor"])
        self.assertIsNone(self.store.meta(300)["channel_deleted"])

    async def test_archive_rechecks_supervisor_after_webhook_read(self):
        await self.archive_fixture()
        async def webhooks():
            self.remove_supervisor()
            return []
        self.c.webhooks.side_effect = webhooks
        await self.cmd("archivovat", self.interaction(self.manager), True)
        self.c.edit.assert_not_awaited()
        self.assertEqual(self.store.archive_state(300), {"location": "active", "pending": None})

    async def test_two_independent_close_confirmations_commit_once(self):
        first, second = self.interaction(), self.interaction()
        for i in (first, second):
            await self.cmd("uzavrit", i, "Případ vyřešen")
        a = first.followup.send.call_args.kwargs["view"]
        b = second.followup.send.call_args.kwargs["view"]
        await asyncio.gather(a.children[0].callback(first), b.children[0].callback(second))
        self.c.edit.assert_awaited_once()
        self.assertEqual(self.store.phase(300), "closed")
        history = [r["action"] for r in self.store.history(300)]
        self.assertEqual(history.count("close_requested"), 1)
        self.assertEqual(history.count("closed"), 1)

    async def test_legacy_history_denied_for_combined_new_scope_roles(self):
        # A legacy ticket has scope 1. CM + Directorate is not a legacy
        # ticket participant, even if a cached permission says it is visible.
        self.mapped["Directorate"] = 116
        roles = [discord.Object(id=115), discord.Object(id=116)]
        self.g.fetch_roles.return_value = [self.g.default_role, *self.roles, *roles]
        actor = self.member(88, roles)
        self.members[88] = actor
        self.assertEqual(self.store.meta(300)["staff_scope"], 1)
        i = self.interaction(actor)
        await self.cmd("historie", i)
        self.assertNotIn("embed", i.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()
        self.assertEqual(self.store.meta(300)["staff_scope"], 1)

    async def test_delete_applied_but_readback_failed_then_reconcile_no_replay(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation, self.store)
        await self.confirm(self.interaction())
        self.c.webhooks = AsyncMock(return_value=[])
        self.c.delete = AsyncMock()
        self.g.fetch_channels.side_effect = asyncio.TimeoutError
        await self.cmd("smazat", self.interaction(self.manager), "Hotovo", True)
        self.c.delete.assert_awaited_once()
        self.assertIsNotNone(self.store.meta(300)["delete_actor"])
        self.assertIsNone(self.store.meta(300)["channel_deleted"])
        self.g.fetch_channels.side_effect = None
        self.g.fetch_channels.return_value = []
        await self.cmd("smazani-overit", self.interaction(self.manager), "300")
        self.assertIsNotNone(self.store.meta(300)["channel_deleted"])
        self.assertIsNone(self.store.meta(300)["delete_actor"])
        self.c.delete.assert_awaited_once()
