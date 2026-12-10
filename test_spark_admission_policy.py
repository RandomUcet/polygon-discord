"""Additional product tests: queue, cancellation and cross-workflow admission."""
import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from spark import SparkConfig, SparkHTTPClient, SparkIntelligence, SparkStore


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


    async def test_failed_probe_invalidates_previous_health_and_falls_back(self):
        await self.svc.refresh_broker_health()
        self.assertTrue(self.svc.effective_config()['broker_healthy'])
        self.client.probe_broker_health.side_effect = ConnectionError('private diagnostic')
        health = await self.svc.refresh_broker_health(force=True)
        self.assertFalse(health['healthy'])
        self.assertNotIn('private diagnostic', health['detail'])
        answer = await self.svc.answer_question(42, 'Co je CYLAB?')
        self.assertFalse(answer.ai_generated)
        self.assertTrue(answer.citations)
        self.client.chat_json.assert_not_called()
        self.client.embed.assert_not_called()
        self.assertEqual(self.store.calls_today(), 0)
        self.assertFalse(self.svc._active_users)

    async def test_direct_chat_only_and_invalid_model_response_fallback(self):
        self.client.chat_json.return_value = {}
        answer = await self.svc.answer_question(42, 'Co je CYLAB?')
        self.assertFalse(answer.ai_generated)
        self.assertTrue(answer.citations)
        self.client.chat_json.assert_called_once()
        self.client.embed.assert_not_called()
        self.assertEqual(self.store.calls_today(), 1)
        self.assertFalse(self.svc._active_users)

    async def test_dispatch_is_submitted_before_next_loop_turn(self):
        await self.svc.refresh_broker_health()
        loop = asyncio.get_running_loop()
        submitted = []
        real_submit = loop.run_in_executor
        def submit(executor, fn, *args):
            submitted.append(self.store.calls_today())
            return real_submit(executor, fn, *args)
        with patch.object(loop, 'run_in_executor', side_effect=submit):
            task = asyncio.create_task(self.svc._infer('qa', 'qa', lambda: 'ok'))
            await asyncio.sleep(0)
            self.assertEqual(submitted, [1])
            self.assertEqual(await task, 'ok')

    async def test_executor_submission_failure_releases_reservation(self):
        await self.svc.refresh_broker_health()
        loop = asyncio.get_running_loop()
        with patch.object(loop, 'run_in_executor', side_effect=RuntimeError('executor closed')):
            answer = await self.svc.answer_question(42, 'Co je CYLAB?')
        self.assertFalse(answer.ai_generated)
        self.client.chat_json.assert_not_called()
        self.assertFalse(self.svc._active_users)
        self.assertEqual(self.svc._queued, 0)
        row = self.store.db.execute('SELECT status FROM spark_calls').fetchone()
        self.assertEqual(row['status'], 'error')


class SparkTransportConfigTests(unittest.TestCase):
    def test_explicit_incomplete_broker_never_falls_through_to_direct(self):
        cfg = SparkConfig.from_env({
            'POLYGON_SPARK_ENABLED': '1',
            'POLYGON_SPARK_TRANSPORT': 'broker',
            'POLYGON_SPARK_CHAT_URL': 'http://spark.invalid/v1',
            'POLYGON_SPARK_API_KEY': 'test-key',
        })
        self.assertFalse(cfg.direct)
        self.assertFalse(cfg.broker_configured())
        self.assertEqual(cfg.chat_url, '')
        self.assertEqual(cfg.service_token, '')
        client = SparkHTTPClient(cfg)
        with patch.object(client, '_opener') as opener:
            self.assertFalse(client.probe_broker_health()['healthy'])
            with self.assertRaises(RuntimeError):
                client.chat_json('system', 'question')
            opener.open.assert_not_called()

    def test_invalid_transport_and_endpoint_are_rejected_without_credentials(self):
        with self.assertRaises(ValueError):
            SparkConfig.from_env({'POLYGON_SPARK_TRANSPORT': 'typo'})
        for url in ('http://user:example-secret@spark.invalid/v1',
                    'http://spark.invalid:99999/v1', 'http://spark.invalid:0/v1',
                    'http://spark.invalid/v1?token=example-secret'):
            with self.subTest(url=url), self.assertRaises(ValueError) as err:
                SparkConfig.from_env({'POLYGON_SPARK_CHAT_URL': url})
            self.assertNotIn('example-secret', str(err.exception))
