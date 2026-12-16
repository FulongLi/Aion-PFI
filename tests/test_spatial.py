"""Software fixtures only. Hardware results live in the experiment notes."""
import io
import json
from pathlib import Path
import tempfile
import unittest

try:
    from pfi.alignment import align, Clock, NAMES
    from pfi.spatial import cue_at, CUES, DURATION
    from pfi.spatial_report import evaluate, summarize, sensitivity
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("Install requirements-v031.txt for wireless tests") from exc


def packet(i, dt=0, boot=0, lag=0):
    t = i*100_000 + dt
    return dict(type="measurement", host_rx_us=t+2000+lag, device_us=(t-1_500_000) % 2**32,
                reboots=boot, rtt_ms=4, sequence=i, variation=.03)


class AlignmentTest(unittest.TestCase):
    def test_wrap_drift_and_large_offset(self):
        clock = Clock()
        for i in range(500):
            row = packet(i)
            row["device_us"] += 3*i
            t = clock.map(row)
            if i >= 12:
                self.assertLess(abs(t-i*100_000), 250)
        self.assertEqual(clock.counts["wraps"], 1)

    def test_invalid_and_reset(self):
        c = Clock()
        for i in range(20):
            c.map(packet(i))
        self.assertIsNone(c.map(packet(19, lag=1)))
        self.assertIsNone(c.map(packet(20, lag=20_000)))
        self.assertIsNone(c.map(dict(packet(21), rtt_ms=50)))
        self.assertEqual(c.map(packet(22)), 2_200_000)
        self.assertIsNone(c.map(packet(23, boot=1)))
        self.assertIsNone(c.map(packet(60, boot=1)))
        self.assertEqual(c.counts["resets"], 2)
        self.assertEqual(c.counts["stale"], 1)
        self.assertEqual(c.counts["outlier"], 1)
        self.assertEqual(c.counts["slow"], 1)

    def test_grid_partial_far_and_nearest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in NAMES:
                rows = [packet(i) for i in range(20)]
                if name == NAMES[-1]:
                    rows.extend([packet(20, 42000), packet(22,-30000), packet(22,5000)])
                else:
                    rows.extend(packet(i) for i in range(20,23))
                (root/(name+".jsonl")).write_text("".join(json.dumps(r)+"\n" for r in rows))
            output = io.StringIO()
            s, frames = align(root, 2_300_000, output)
            self.assertEqual((s["ticks"],s["complete"],s["usable"]), (3,2,1))
            self.assertEqual(frames[0]["links"][NAMES[-1]]["dt_us"], 5000)
            self.assertEqual(len(output.getvalue().splitlines()),3)


class ZonesTest(unittest.TestCase):
    def test_counterbalance_and_boundaries(self):
        self.assertEqual(cue_at(12)["phase"], "still")
        self.assertEqual(cue_at(19)["phase"], "move")
        self.assertEqual(cue_at(27)["zone"], "B")
        self.assertEqual(cue_at(DURATION)["phase"], "done")
        self.assertEqual("".join(c["zone"] for c in CUES[::3]), "ABBABAAB")

    def test_drop_transitions_and_sparse_pairs(self):
        protocol = dict(start_us=0, cues=CUES)
        frames = [dict(t_us=i*100_000, links={n:dict(variation=.1 if i<150 else .02)
                                              for n in NAMES}) for i in range(190)]
        v = summarize(frames, protocol)
        self.assertEqual(v[0]["still"], [.02]*4)
        self.assertEqual(v[0]["still_frames"], 35)
        self.assertFalse(v[0]["valid"])
        self.assertEqual(evaluate(v)["total"], 0)

    def test_pair_held_out_and_ties(self):
        visits = [dict(pair=p, zone=z, valid=True, still=[.01]*4,
                       move=[.05,.02,.02,.02] if z=="A" else [.02,.05,.02,.02])
                  for p in range(4) for z in "AB"]
        self.assertEqual(evaluate(visits)["correct"],8)
        for i, v in enumerate(visits, 1):
            v["visit"] = i
        check = sensitivity(visits, [3])
        self.assertEqual(check["excluded_pairs"], [1])
        self.assertEqual(check["total"], 6)
        self.assertTrue(all("prediction" in v for v in visits))
        visits[0]["valid"] = False
        self.assertEqual(evaluate(visits)["total"],6)
        for v in visits:
            v["move"] = [.05]*4
        self.assertEqual(evaluate(visits)["correct"],0)

    def test_invalid_operator_flags(self):
        for flags in ([], [0], [True], [9], "1"):
            with self.assertRaises(ValueError):
                sensitivity([dict(visit=1)], flags)
