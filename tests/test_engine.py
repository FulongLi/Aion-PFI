"""Fabricated packets here exercise software only. They are never validation data."""
import asyncio
import io
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from pfi.csi import BINS, parse
from pfi.detector import Config, Detector
from pfi.presence import notify
from pfi.report import report
from pfi.server import Engine, Lines, service
from pfi.trial import Trial


def frame(seq=3, values=None, **changes):
    fields = ["CSI_DATA", str(seq), "00:00:00:00:00:00", "-55", "0", "1"] + ["0"]*15
    fields.extend(["1", "128", "0"])
    for k, value in changes.items():
        fields[int(k)] = value
    payload = json.dumps(values if values is not None else [3, -4]*64, separators=(",", ":"))
    return (",".join(fields) + ',"' + payload + '"\r\n').encode()


class ParserTests(unittest.TestCase):
    def test_split_bursts_and_overlong_rows(self):
        lines = Lines()
        self.assertEqual(list(lines.feed(frame()[:42])), [])
        self.assertEqual(list(lines.feed(b"")), [])
        self.assertEqual(list(lines.feed(frame()[42:] + frame(4))), [frame(), frame(4)])
        self.assertEqual(list(lines.feed(b"CSI_DATA," + b"x"*9000)), [])
        bad, good = lines.feed(b"\n" + frame())
        with self.assertRaises(ValueError):
            parse(bad)
        self.assertEqual(good, frame())

    def test_magnitude_and_fields(self):
        p = parse(frame())
        self.assertEqual((p.sequence, p.rssi, p.first_invalid), (3, -55, False))
        self.assertEqual(p.amplitude, (5,)*51)

    def test_guard_dc_invalid_word_and_order(self):
        values = [v for i in range(64) for v in (0, i)]
        for i in [0, 1, *range(27, 38)]:
            values[2*i] = 1000
        p = parse(frame(values=values, **{"23": "1"}))
        self.assertTrue(p.first_invalid)
        self.assertEqual(p.amplitude, (*range(38, 64), *range(2, 27)))
        self.assertEqual(BINS[25:27], (-1, 2))

    def test_bad_frames(self):
        self.assertIsNone(parse(b"boot text"))
        for raw in [frame()[:-5], frame(values=[0]*128), frame(values=[1]*126),
                    frame(values=[32768]*128), frame().replace(b"3,-4", b"1.0,2"),
                    frame().replace(b"CSI_DATA,", b"CSI_DATA,\xff"),
                    *(frame(**{key: value}) for key, value in [
                        ("2", "bad"), ("7", "1"), ("17", "2"), ("21", "0"),
                        ("22", "64"), ("23", "2"), ("3", "999")])]:
            with self.assertRaises(ValueError):
                parse(raw)


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.d = Detector(Config(calibration=3))
        self.fixed = np.arange(1, 52)
        self.readings = [self.d.observe(i/10, self.fixed*(i+1)) for i in range(50)]

    def test_gain_and_zero_mad(self):
        self.assertEqual(self.readings[0]["state"], "calibrating")
        self.assertEqual(self.readings[-1]["state"], "quiet")
        self.assertAlmostEqual(self.readings[-1]["score"], 0)
        self.assertEqual(self.d.scale, .005)

    def test_outlier(self):
        self.d.observe(5, self.fixed[::-1])
        self.assertFalse(self.d.active)

    def test_sustained_change_and_release(self):
        events = []
        for i in range(50, 140):
            signal = self.fixed[::-1] if i < 95 and i % 2 else self.fixed
            r = self.d.observe(i/10, signal)
            if r["event"]:
                events.append((r["event"], i))
        self.assertEqual([e for e, _ in events], ["motion_start", "motion_end"])
        self.assertGreaterEqual(events[0][1], 54)
        self.assertGreaterEqual(events[1][1], 103)

    def test_live_burst_timing(self):
        self.d.reset()
        for burst in range(8):
            for i in range(10):
                result = self.d.observe(1.06*burst + .005*i, self.fixed)
                if burst >= 4:
                    self.assertEqual(result["state"], "quiet")

    def test_gap_discards_baseline(self):
        self.assertEqual(self.d.observe(9, self.fixed)["state"], "calibrating")
        self.assertIsNone(self.d.center)

    def test_unstable_calibration_waits_for_quiet(self):
        self.d.reset()
        self.d.since = 0
        for i in range(40):
            self.assertIsNone(self.d.calibrate(i/10, .09 if i % 2 else .21))
        self.assertTrue(self.d.unstable)
        self.assertIsNone(self.d.center)
        for i in range(40, 80):
            if self.d.calibrate(i/10, .10):
                break
        self.assertFalse(self.d.unstable)
        self.assertAlmostEqual(self.d.center, .10)

    def test_invalid_options(self):
        for options in (dict(enter=2), dict(attack=-1), dict(leave=float("nan"))):
            with self.assertRaises(ValueError):
                Config(**options)


class PipelineTests(unittest.TestCase):
    def test_report_counts_each_trial_once(self):
        output = io.StringIO()
        engine = Engine("a", Config(calibration=3), output)
        for _ in range(2):
            engine.command("trial")
            for i in range(320):
                engine.ingest(frame(i), i/5)
        output.seek(0)
        aggregate = report(output)
        self.assertEqual(aggregate["measurements"], 640)
        self.assertEqual(len(aggregate["completed_prompt_sequences"]), 2)
        self.assertEqual(aggregate["starts"], 0)

    def test_stale_input_is_not_motion_end(self):
        engine = Engine("a", Config())
        engine.ingest(frame(), 0)
        engine.detector.active = True
        engine.ingest(b"", 3.1)
        status = json.loads(engine.latest)
        self.assertEqual((status["state"], status["event"]), ("stale", "reset"))
        self.assertFalse(engine.detector.active)

    def test_redaction_and_loss(self):
        recording = io.StringIO()
        engine = Engine("a", Config(), recording)
        engine.ingest(b"boot-secret", 0)
        engine.ingest(frame(1), 1)
        engine.ingest(frame(2)[:-7], 2)
        engine.ingest(frame(3), 2.1)
        self.assertEqual((engine.count, engine.missing, engine.rejected), (2, 1, 1))
        content = recording.getvalue()
        for term in ("00:00:00:00:00:00", "CSI_DATA", "boot-secret"):
            self.assertNotIn(term, content)
        self.assertEqual(json.loads(content.splitlines()[-1])["type"], "measurement")

    def test_stale_and_restart_abort_trial(self):
        engine = Engine("a", Config())
        for seq, t in [(1, 4), (0, 1.5)]:
            engine.command("trial")
            engine.ingest(frame(1), 1)
            engine.ingest(frame(seq), t)
            self.assertIsNone(engine.trial)

    def test_trial_survives_idle_period_until_next_burst(self):
        engine = Engine("a", Config())
        engine.ingest(frame(1), 0)
        with patch("pfi.server.time.monotonic", return_value=50):
            engine.command("trial")
        engine.check_timeout(50.25)
        engine.ingest(frame(2), 51.06)
        self.assertEqual(json.loads(engine.latest)["trial"]["phase"], "calibrating")

    def test_trial_guard_and_summary(self):
        trial = Trial()
        r = dict(score=1, event="calibrated", state="quiet")
        trial.update(0, r)
        for i in range(56):
            trial.update(i, {**r, "event": None})
        result = trial.update(56, r)
        self.assertEqual(result["phase"], "complete")
        self.assertEqual([v["count"] for v in result["summary"]], [6]*7)

    def test_presence_only_local_and_nonintrusive(self):
        with tempfile.TemporaryDirectory() as path, patch("pfi.presence.HTTPConnection") as client:
            home = Path(path)
            info = dict(hub="a", port=1234, version=1, url="http://example.org/")
            (home / "hub.json").write_text(json.dumps(info))
            (home / "token").write_text("test-only")
            self.assertEqual(notify(home, True), "unavailable")
            client.assert_not_called()
            info.update(url="http://127.0.0.1:1234/")
            (home / "hub.json").write_text(json.dumps(info))
            conn = client.return_value
            response = conn.getresponse.return_value
            response.status = 200
            snapshot = dict(hub=dict(id="a", viewers=1))
            response.read.return_value = json.dumps(dict(snapshot, presentation={"kind": "map"}))
            self.assertEqual(notify(home, True), "presenting")
            self.assertEqual(conn.request.call_count, 1)
            response.read.side_effect = [json.dumps(snapshot), '{"expression":{"gesture":"surprise"}}']
            self.assertEqual(notify(home, True), "accepted")
            self.assertEqual(conn.request.call_args.args[:2], ("POST", "/api/command"))


class NetworkTests(unittest.IsolatedAsyncioTestCase):
    async def test_origin_and_stream(self):
        engine = Engine("a", Config())
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"ws://127.0.0.1:{port}/ws"
        async with service(engine, port):
            with self.assertRaises(InvalidStatus):
                async with connect(url, origin="https://example.org"):
                    self.fail()
            async with connect(url) as ws:
                self.assertEqual(json.loads(await ws.recv())["state"], "waiting")
                engine.ingest(frame(), 1)
                self.assertEqual(json.loads(await ws.recv())["rssi"], -55)
            async with connect(url, origin=f"http://127.0.0.1:{port}") as ws:
                await ws.recv()
                await ws.send("trial")
                self.assertEqual(json.loads(await asyncio.wait_for(ws.recv(), 2))["event"], "reset")
                self.assertIsNotNone(engine.trial)
