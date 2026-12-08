import asyncio,unittest
from unittest.mock import AsyncMock,MagicMock
from worker_health import WorkerHealth,stop_workers
class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now=1000;self.h=WorkerHealth(lambda:self.now);self.h.add('editorial',60);self.h.add('off',60,False)
        self.running={'editorial':True,'off':False}
    def report(self):return self.h.report(self.running)['editorial']
    async def test_initial_and_disabled(self):
        self.assertEqual(self.report()['state'],'pending')
        self.assertEqual(self.h.report(self.running)['off']['state'],'disabled')
        f=AsyncMock();await self.h.run('off',f);f.assert_not_awaited()
    async def test_success_and_staleness(self):
        await self.h.run('editorial',AsyncMock())
        self.assertEqual(self.report()['state'],'completed')
        self.assertEqual(self.report()['last_success'],1000)
        self.now+=181;self.assertEqual(self.report()['state'],'stale')
    async def test_failure_retains_last_success(self):
        await self.h.run('editorial',AsyncMock());self.now+=1
        await self.h.run('editorial',AsyncMock(side_effect=RuntimeError('sensitive')))
        self.assertEqual(self.report()['state'],'failed')
        self.assertEqual(self.report()['last_success'],1000)
        self.assertEqual(self.report()['consecutive_failures'],1)
        self.assertEqual(self.report()['last_error'],'RuntimeError')
        await self.h.run('editorial',AsyncMock())
        self.assertEqual(self.report()['consecutive_failures'],0)
        self.assertIsNone(self.report()['last_error'])
    async def test_stopped_not_healthy(self):
        await self.h.run('editorial',AsyncMock());self.running['editorial']=False
        self.assertEqual(self.report()['state'],'stopped')
    async def test_overlapping_cycles(self):
        start=asyncio.Event();end=asyncio.Event()
        async def operation():start.set();await end.wait()
        task=asyncio.create_task(self.h.run('editorial',operation));await start.wait()
        self.assertEqual(self.report()['state'],'running')
        f=AsyncMock();await self.h.run('editorial',f);f.assert_not_awaited()
        end.set();await task
    async def test_cancelled_cycle(self):
        with self.assertRaises(asyncio.CancelledError):
            await self.h.run('editorial',AsyncMock(side_effect=asyncio.CancelledError()))
        self.assertEqual(self.report()['state'],'interrupted')
        self.assertIsNone(self.report()['last_success'])
    async def test_shutdown_awaits_worker_finally(self):
        start=asyncio.Event();done=asyncio.Event()
        async def operation():
            start.set()
            try:await asyncio.Event().wait()
            finally:done.set()
        task=asyncio.create_task(operation());await start.wait()
        worker=MagicMock();worker.get_task.return_value=task;worker.cancel.side_effect=task.cancel
        await stop_workers([worker])
        self.assertTrue(done.is_set());self.assertTrue(task.done())
    async def test_shutdown_skips_current_and_stopped(self):
        current=MagicMock();current.get_task.return_value=asyncio.current_task()
        stopped=MagicMock();stopped.get_task.return_value=None
        await stop_workers([current,stopped]);current.cancel.assert_not_called();stopped.cancel.assert_not_called()
