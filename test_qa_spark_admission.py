"""Independent regressions for Spark admission; no Discord or DGX network calls."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from spark import SparkConfig, SparkIntelligence, SparkStore


class SparkAdmissionRegression(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = SparkStore(Path(self.tmp.name) / "spark.sqlite3")
        self.addCleanup(self.store.close)
        self.store.update_settings(1, enabled=True)
        self.client = Mock()
        self.client.probe_broker_health.return_value = {
            "state": "ok", "healthy": True, "detail": "test only",
            "spark_chat_ready": True, "spark_embedding_ready": False,
        }
        self.client.chat_json.return_value = {
            "title": "CYLAB", "answer_cs": "CYLAB je otevřená technologická komunita.",
            "key_points": [], "cited_source_ids": ["org:cylab"],
            "suggested_actions": [],
        }
        self.svc = SparkIntelligence(
            self.store,
            config=SparkConfig(env_enabled=True, chat_url="http://spark.invalid/v1",
                               max_concurrent=1, max_queue=8),
            client=self.client,
        )

    async def test_same_user_cannot_queue_twice_during_health_probe(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        original = self.svc.refresh_broker_health

        async def delayed_health(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)

        with patch.object(self.svc, "refresh_broker_health", side_effect=delayed_health):
            first = asyncio.create_task(self.svc.answer_question(42, "Co je CYLAB?"))
            try:
                await asyncio.wait_for(entered.wait(), 3)
                second = asyncio.create_task(self.svc.answer_question(42, "Co je CYLAB?"))
                # Let the second request reach the same await boundary.
                await asyncio.sleep(0)
            finally:
                release.set()
            answers = await asyncio.wait_for(asyncio.gather(first, second), 5)

        self.assertEqual(self.client.chat_json.call_count, 1)
        self.assertEqual(sum(a.ai_generated for a in answers), 1)
        self.assertEqual(self.svc._queued, 0)
        self.assertFalse(self.svc._active_users)

    async def test_owner_kill_switch_blocks_request_waiting_for_inference_slot(self):
        reached = asyncio.Event()
        original = self.svc.refresh_broker_health

        async def signal_health(*args, **kwargs):
            result = await original(*args, **kwargs)
            reached.set()
            return result

        with patch.object(self.svc, "refresh_broker_health", side_effect=signal_health):
            # Simulate another operation occupying the single inference slot.
            async with self.svc._sem:
                pending = asyncio.create_task(self.svc.answer_question(42, "Co je CYLAB?"))
                await asyncio.wait_for(reached.wait(), 3)
                self.assertFalse(pending.done())
                self.store.update_settings(1, enabled=False)
            result = await asyncio.wait_for(pending, 5)

        self.client.chat_json.assert_not_called()
        self.client.embed.assert_not_called()
        self.assertFalse(result.ai_generated)
        self.assertEqual(self.svc._queued, 0)
        self.assertFalse(self.svc._active_users)

    async def test_disabled_at_entry_never_contacts_external_service(self):
        self.store.update_settings(1, enabled=False)
        answer = await self.svc.answer_question(42, "Co je CYLAB?")
        self.assertFalse(answer.ai_generated)
        self.client.probe_broker_health.assert_not_called()
        self.client.chat_json.assert_not_called()
        self.client.embed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
