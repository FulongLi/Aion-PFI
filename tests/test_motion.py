"""Fixtures exercise transitions without sending cues or using a sensor."""
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

try:
    from pfi.motion import link, Motion, Monitor
    from pfi.presence import MotionLight
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("Install requirements-v031.txt for motion tests") from exc


def sample(name, state, score=0, age=10):
    return link(dict(node=name, state=state, online=True, score=score, age_ms=age), None)


class MotionTest(unittest.TestCase):
    def test_overlapping_disturbances(self):
        m = Motion()
        q = sample("n1","quiet")
        one = sample("n1","disturbed",6)
        two = sample("n2","disturbed",15)
        self.assertEqual(m.update(0,[q])["state"],"quiet")
        first = m.update(1,[one])
        self.assertEqual(first["event"],"start")
        overlap = m.update(2,[one,two])
        self.assertIsNone(overlap["event"])
        self.assertGreater(overlap["level"],first["level"])
        self.assertEqual(m.update(3,[q,two])["count"],1)
        end = m.update(5,[q,sample("n2","quiet")])
        self.assertEqual(end["event"],"end")
        self.assertEqual(end["last"]["duration"],4)
        self.assertEqual(end["last"]["peak"],overlap["level"])
        self.assertEqual(m.update(6,[one])["count"],2)

    def test_stale_source_does_not_prove_motion_stopped(self):
        m = Motion()
        m.update(0,[sample("n1","disturbed",9)])
        stale = sample("n1","disturbed",9,601)
        self.assertIsNone(stale["level"])
        self.assertEqual(m.update(1,[stale])["event"],"lost")
        self.assertEqual(m.update(2,[stale])["state"],"offline")

    def test_no_output_from_calibration_or_single_spike(self):
        m = Motion()
        self.assertEqual(m.update(0,[sample("a","unstable")])["state"],"calibrating")
        spike = m.update(1,[sample("a","quiet",18)])
        self.assertEqual(spike["level"],0)
        self.assertIsNone(spike["event"])


class MotionLightTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"base.json"
        self.light = MotionLight(self.path)
        self.base = dict(name="Original",hex="#a8bed1")
        self.state = dict(hub=dict(viewers=1),appearance=dict(base=self.base))
        self.sent = []

    def request(self, path, command):
        self.assertEqual(path, "/api/command")
        self.assertEqual(set(command), {"type","base"})
        self.assertEqual(command["type"], "appearance")
        self.sent.append(command["base"])
        self.state["appearance"]["base"] = command["base"]
        return self.state

    def test_only_transition_writes(self):
        for active in [False,True,True,True,False,False]:
            self.light.sync(self.state,self.request,active)
        self.assertEqual(self.sent,[self.light.red,self.base])
        self.assertEqual(self.light.transitions,1)
        self.assertFalse(self.light.showing)

    def test_manual_edit_wins(self):
        self.light.sync(self.state,self.request,True)
        self.state["appearance"]["base"] = dict(name="Custom",hex="#123456")
        for active in [True,True,False]:
            self.light.sync(self.state,self.request,active)
        self.assertEqual(self.sent,[self.light.red])

    def test_restart_recovers_exact_original(self):
        self.light.sync(self.state,self.request,True)
        MotionLight(self.path).sync(self.state,self.request,False)
        self.assertEqual(self.sent,[self.light.red,self.base])

    def test_pause_and_restore_during_presentation(self):
        self.state["hub"]["viewers"] = 0
        self.light.sync(self.state,self.request,True)
        self.assertEqual(self.sent,[])
        self.state["hub"]["viewers"] = 1
        self.light.sync(self.state,self.request,True)
        self.state["presentation"] = dict(kind="map")
        self.light.sync(self.state,self.request,True)
        self.assertEqual(self.sent,[self.light.red,self.base])


class BridgeTest(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_restores_after_inflight_change(self):
        monitor = Monitor(None, "local")
        monitor.latest = dict(state="active",level=.9)
        calls = []
        started = asyncio.Event()
        loop = asyncio.get_running_loop()

        def fake_notify(home, trigger=False, *, light, active):
            if active:
                loop.call_soon_threadsafe(started.set)
                time.sleep(.04)
            light.original = {"hex":"#a8bed1"} if active else None
            calls.append(active)
            return "connected"

        with patch("pfi.motion.notify",side_effect=fake_notify):
            task = asyncio.create_task(monitor.bridge())
            monitor.changed.set()
            await asyncio.wait_for(started.wait(),2)
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            self.assertEqual(calls,[True,False])

    async def test_rate_limit(self):
        monitor = Monitor(None, "local")
        monitor.latest = dict(state="active",level=.9)
        with patch("pfi.motion.notify",return_value="accepted") as notify:
            task = asyncio.create_task(monitor.bridge())
            try:
                monitor.changed.set()
                async with asyncio.timeout(2):
                    while not monitor.accepted:
                        await asyncio.sleep(.01)
                monitor.changed.set()
                await asyncio.sleep(.03)
                notify.assert_called_once_with("local",True,light=monitor.light,active=True)
                self.assertGreater(monitor.next_cue,time.monotonic())
            finally:
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
