"""Additional product tests: queue, cancellation and cross-workflow admission."""
import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from spark import SparkConfig, SparkIntelligence, SparkStore


class SparkAdmissionPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = SparkStore(Path(self.tmp.name) / 'spark.sqlite3')
        self.addCleanup(self.store.close)
        self.store.update_settings(1, enabled=True, daily_budget=10)
        self.client = Mock()
        self.client.probe_broker_health.return_value = dict(
            state='ok', healthy=True, spark_chat_ready=True, spark_embedding_ready=False)
        self.client.chat_json.return_value = dict(
            title='CYLAB', answer_cs='CYLAB je otevřená technologická komunita.',
            key_points=[], cited_source_ids=['org:cylab'], suggested_actions=[])
        self.svc = SparkIntelligence(self.store, SparkConfig(
            env_enabled=True, chat_url='http://spark.invalid/v1',
            max_concurrent=2, max_queue=1, user_cooldown_seconds=0), self.client)
        self.item = dict(id=1, feed='kev', title='Bezpečnostní upozornění',
                         summary='Test redakčního zdroje', url='https://example.org/advisory')

    async def test_queue_bound_includes_health_probe_and_cancellation_releases(self):
        entered = asyncio.Event()
        async def hold():
            entered.set()
            await asyncio.Event().wait()
        with patch.object(self.svc, 'refresh_broker_health', side_effect=hold):
            first = asyncio.create_task(self.svc.answer_question(42, 'Co je CYLAB?'))
            try:
                await asyncio.wait_for(entered.wait(), 3)
                second = await self.svc.answer_question(43, 'Co je CYLAB?')
                self.assertIn('Fronta', second.fallback_reason)
                self.assertEqual(self.svc._queued, 1)
            finally:
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
        self.assertEqual(self.svc._queued, 0)
        self.assertFalse(self.svc._active_users)
        self.assertEqual(self.store.calls_today(), 0)
        self.assertTrue((await self.svc.answer_question(42, 'Co je CYLAB?')).ai_generated)

    async def test_editorial_and_digest_recheck_disabled_at_slot(self):
        await self.svc.refresh_broker_health()
        # Occupy both slots before launching the two workflows.
        async with self.svc._sem, self.svc._sem:
            tasks = [
                asyncio.create_task(self.svc.enrich_observatory_item(self.item)),
                asyncio.create_task(self.svc.prepare_editorial_digest([self.item], 'test')),
            ]
            await asyncio.sleep(0)
            self.store.update_settings(1, enabled=False)
        results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 5)
        self.assertTrue(all(isinstance(x, RuntimeError) for x in results))
        self.client.chat_json.assert_not_called()
        self.assertEqual(self.store.calls_today(), 0)

    async def test_parallel_slots_cannot_exceed_budget(self):
        for _ in range(9):
            self.store.record_call('qa', 'ok')
        await self.svc.refresh_broker_health()
        entered = threading.Event()
        release = threading.Event()
        def infer():
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return 'ok'
        first = asyncio.create_task(self.svc._infer('qa', 'qa', infer))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            self.assertEqual(self.store.calls_today(), 10)
            with self.assertRaises(RuntimeError):
                await self.svc._infer('editorial', 'digest', self.client.chat_json)
            self.client.chat_json.assert_not_called()
        finally:
            release.set()
            await first
        self.assertEqual(self.store.calls_today(), 10)

    async def test_embedding_consumes_budget_before_chat(self):
        for _ in range(9):
            self.store.record_call('qa', 'ok')
        self.client.probe_broker_health.return_value['spark_embedding_ready'] = True
        self.client.embed.return_value = [0.1, 0.2]
        answer = await self.svc.answer_question(42, 'Co je CYLAB?')
        self.assertFalse(answer.ai_generated)
        self.client.embed.assert_called_once()
        self.client.chat_json.assert_not_called()
        self.assertEqual(self.store.calls_today(), 10)

    async def test_cancel_dispatched_call_holds_slot_and_reservation(self):
        entered = threading.Event()
        release = threading.Event()
        response = self.client.chat_json.return_value
        def chat(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError()
            return response
        self.client.chat_json.side_effect = chat
        task = asyncio.create_task(self.svc.answer_question(42, 'Co je CYLAB?'))
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertIn(42, self.svc._active_users)
            self.assertEqual(self.store.calls_today(), 1)
            self.assertFalse((await self.svc.answer_question(42, 'Co je CYLAB?')).ai_generated)
        finally:
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(self.svc._active_users)
        self.assertEqual(self.svc._queued, 0)
        self.assertEqual(self.store.calls_today(), 1)

    async def test_background_embedding_paused_while_waiting(self):
        self.client.probe_broker_health.return_value['spark_embedding_ready'] = True
        await self.svc.refresh_broker_health()
        self.svc.sync_public_index()
        async with self.svc._sem, self.svc._sem:
            pending = asyncio.create_task(self.svc.embed_missing_chunks(limit=1))
            await asyncio.sleep(0)
            self.store.update_settings(1, background_enabled=False)
        self.assertEqual(await asyncio.wait_for(pending, 5), 0)
        self.client.embed.assert_not_called()
        self.assertEqual(self.store.calls_today(), 0)
