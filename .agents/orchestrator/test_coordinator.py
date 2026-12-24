import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from coordinator import Checkout, Lane, Target, dispatch, reconcile


class CoordinationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.sha = "a" * 40

    async def ready(self, job):
        return Checkout(job.candidate, True, True)

    def state(self, job):
        data = json.loads((self.store / job.run_id / f"{job.target}.json").read_bytes())
        self.assertEqual((data["run_id"], data["candidate"]), (job.run_id, self.sha))
        return data["state"]

    async def test_parallel_hosts_serial_guest(self):
        barrier = asyncio.Barrier(2)
        events = []

        async def execute(job):
            events.append((job.target, "start"))
            if job.target is not Target.GUEST:
                await barrier.wait()
            events.append((job.target, "end"))
            return True

        lanes = tuple(Lane(target, self.ready, execute, 2) for target in reversed(list(Target)))
        jobs = await dispatch(self.store, self.sha, lanes)
        self.assertEqual(len({job.run_id for job in jobs.values()}), 1)
        self.assertTrue(all(self.state(job) == "PASSED" for job in jobs.values()))
        self.assertLess(events.index((Target.WINDOWS, "end")), events.index((Target.GUEST, "start")))

    async def test_disconnect_holds_guest_until_inspected(self):
        calls = []

        async def broken(job):
            calls.append(job.target)
            raise ConnectionError

        windows = Lane(Target.WINDOWS, self.ready, broken)
        guest = Lane(Target.GUEST, self.ready, broken)
        jobs = await dispatch(self.store, self.sha, (guest, windows))
        previous = jobs[Target.WINDOWS]
        self.assertEqual(self.state(previous), "RECONCILE_REQUIRED")
        self.assertEqual(self.state(jobs[Target.GUEST]), "RECONCILE_REQUIRED")
        self.assertFalse(reconcile(self.store, previous, lambda _: False))
        await dispatch(self.store, self.sha, (windows,))
        self.assertEqual(calls, [Target.WINDOWS])
        self.assertTrue(reconcile(self.store, previous, lambda job: job == previous))
        await dispatch(self.store, self.sha, (windows,))
        self.assertEqual(len(calls), 2)

    async def test_timeout_preserves_other_result_and_blocks_concurrent_dispatch(self):
        async def wait(job):
            await asyncio.Event().wait()

        async def success(job):
            return True

        linux = Lane(Target.LINUX, self.ready, success)
        windows = Lane(Target.WINDOWS, self.ready, wait, 0.1)
        task = asyncio.create_task(dispatch(self.store, self.sha, (linux, windows)))
        while not (self.store / "windows.pending").exists():
            await asyncio.sleep(0)
        guest = Lane(Target.GUEST, self.ready, success)
        concurrent = await dispatch(self.store, self.sha, (guest,))
        self.assertEqual(self.state(concurrent[Target.GUEST]), "BUSY")
        jobs = await task
        self.assertEqual(self.state(jobs[Target.LINUX]), "PASSED")
        self.assertEqual(self.state(jobs[Target.WINDOWS]), "RECONCILE_REQUIRED")

    async def test_late_callback_cannot_approve_timeout(self):
        async def late(job):
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                return True

        lane = Lane(Target.LINUX, self.ready, late, 0.01)
        jobs = await dispatch(self.store, self.sha, (lane,))
        self.assertEqual(self.state(jobs[Target.LINUX]), "RECONCILE_REQUIRED")
        self.assertTrue((self.store / "linux.pending").exists())

    async def test_isolation_and_checkout_drift(self):
        async def invalid(job):
            return Checkout("b" * 40, False, False)

        async def never(job):
            self.fail("unexpected dispatch")

        jobs = await dispatch(self.store, self.sha, (Lane(Target.LINUX, invalid, never),))
        self.assertEqual(self.state(jobs[Target.LINUX]), "CHECKOUT_REJECTED")


if __name__ == "__main__":
    unittest.main()
