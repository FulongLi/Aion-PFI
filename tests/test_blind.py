"""Offline safeguards for the label-blind experiment. Fixtures are software tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    from pfi.blind import (classify, digest, freeze, predict, read, score, shuffle, write,
                           CUES, DURATION)
    from pfi.alignment import NAMES
    from pfi.blind_review import render
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("Install requirements-v031.txt for wireless tests") from exc


class BlindTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.pilot = self.p / "train"
        self.pilot.mkdir()
        self.visits = [dict(visit=i, valid=True, zone=c["zone"], still=[.02]*4,
                            move=[.1,.02,.02,.02] if c["zone"] == "A" else [.02,.1,.02,.02])
                       for i,c in enumerate(CUES[::3], 1)]
        write(self.pilot / "protocol.json", dict(version="0.3.3", cues=CUES))
        write(self.pilot / "summary.json", dict(visits=self.visits))
        self.model = freeze(self.pilot)
        self.key = dict(zones=list("BBBBAAAA"), nonce="test")
        write(self.p / "model.json", self.model)
        write(self.p / "lock.json", dict(model=digest(self.model), key=digest(self.key)))
        write(self.p / "timing-blind.json", dict(start_us=0, duration=DURATION))
        write(self.p / "finished.json", dict(duration=DURATION))

    def test_randomization_constraints(self):
        for _ in range(30):
            z = shuffle()
            self.assertEqual(sorted(z), list("AAAABBBB"))
            self.assertNotEqual(z, [v["zone"] for v in self.visits])

    def test_classifier_ignores_zone(self):
        v = self.visits[0]
        self.assertEqual(classify(self.model, dict(v, zone="B")), "A")
        self.assertIsNone(classify(self.model, dict(v, valid=False)))
        self.assertIsNone(classify(self.model, dict(v, move=v["still"])))

    def empty_run(self):
        # No answer key exists at prediction time. Missing visits remain in the denominator.
        with patch("pfi.blind.align", return_value=({}, [])):
            return predict(self.p)

    def test_predict_without_key_and_no_overwrite(self):
        expected = self.empty_run()
        pred = read(self.p / "predictions.json")
        self.assertTrue(all("zone" not in v for v in pred["visits"]))
        with self.assertRaises(FileExistsError):
            self.empty_run()
        write(self.p / "answer-key.json", self.key)
        result = score(self.p, expected)
        self.assertEqual((result["matches"],result["total"],result["abstentions"]), (0,8,8))
        self.assertEqual(digest(read(self.p / "predictions.json")), expected)

    def test_reject_tampering(self):
        expected = self.empty_run()
        write(self.p / "answer-key.json", dict(self.key, nonce="changed"))
        with self.assertRaisesRegex(ValueError, "schedule"):
            score(self.p, expected)
        with self.assertRaisesRegex(ValueError, "Prediction"):
            score(self.p, "wrong")
        (self.p / "model.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "model"):
            predict(self.p)

    def test_training_keeps_all_visits(self):
        self.assertEqual(self.model["training_visits"],8)
        self.visits[2]["valid"] = False
        with patch("pfi.blind.read", side_effect=[dict(visits=self.visits),
                                                 dict(version="0.3.3", cues=CUES)]):
            with self.assertRaises(ValueError):
                freeze(self.pilot)

    def test_review_uses_locked_predictions(self):
        frames = []
        for cue in CUES:
            if cue["phase"] == "go":
                continue
            vals = self.visits[cue["visit"]-1][cue["phase"]]
            for tick in range(10*cue["start"], 10*cue["end"]):
                links = {n:dict(variation=a) for n,a in zip(NAMES, vals)}
                frames.append(dict(links=links, t_us=tick*100_000))
        stats = dict(ticks=len(frames), usable=len(frames))
        with patch("pfi.blind.align", return_value=(stats, frames)):
            expected = predict(self.p)
        write(self.p / "answer-key.json", self.key)
        result = score(self.p, expected)
        self.assertEqual([v["prediction"] for v in result["visits"]],list("ABBABAAB"))
        self.assertEqual(result["matches"],4)
        write(self.p / "score.json", result)
        (self.p / "operator.txt").write_text("<script>")
        self.assertEqual(render(self.p)[1],69)
        html = (self.p / "review.html").read_text(encoding="utf8")
        self.assertNotIn("<script>", html)
        self.assertIn(expected, html)
