"""V0.3.4 • independent session with a frozen model and separate scoring."""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import secrets

import numpy as np

from .alignment import align
from .spatial import CUES, DURATION, Session, run
from .spatial_report import fingerprint, summarize


def raw(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(obj):
    return sha256(raw(obj)).hexdigest()


def write(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, indent=2, allow_nan=False)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def freeze(source):
    pilot = read(source / "summary.json")
    protocol = read(source / "protocol.json")
    visits = pilot["visits"]
    if (protocol["version"] != "0.3.3" or protocol["cues"] != CUES or
            [v["visit"] for v in visits] != list(range(1,9)) or
            not all(v["valid"] for v in visits) or
            [v["zone"] for v in visits] != [c["zone"] for c in CUES[::3]]):
        raise ValueError("Need all eight covered V0.3.3 visits in protocol order")
    centers = {z: np.mean([fingerprint(v) for v in visits if v["zone"] == z], axis=0).tolist()
               for z in "AB"}
    return dict(version="0.3.4", pilot_sha256=digest(pilot), centers=centers,
                training_visits=8, method="V033 centered log ratios, Euclidean nearest centroid")


def shuffle():
    zones = list("AAAABBBB")
    rng = secrets.SystemRandom()
    while True:
        rng.shuffle(zones)
        if zones != [c["zone"] for c in CUES[::3]]:
            return zones


class BlindSession(Session):
    version = "0.3.4"

    def __init__(self, network, folder, model):
        super().__init__(network, folder)
        self.model_hash = digest(model)
        write(folder / "model.json", model)
        key = dict(nonce=secrets.token_hex(32), zones=shuffle())
        self.cues = [dict(c, zone=key["zones"][c["visit"]-1]) for c in CUES]
        self.key_hash = digest(key)
        write(folder / "answer-key.json", key)
        write(folder / "lock.json", dict(model=self.model_hash, key=self.key_hash))
        print("Model", self.model_hash, "schedule commitment", self.key_hash, flush=True)

    def save_plan(self, start_us):
        write(self.folder / "timing-blind.json", dict(start_us=start_us, duration=DURATION))


def classify(model, visit):
    if not visit["valid"]:
        return None
    x = fingerprint(visit)
    d = [float(np.linalg.norm(x-np.array(model["centers"][z]))) for z in "AB"]
    return None if np.isclose(*d) else "AB"[int(d[1] < d[0])]


def predict(folder):
    # No access to the randomized target order in this stage.
    model = read(folder / "model.json")
    lock = read(folder / "lock.json")
    if digest(model) != lock["model"]:
        raise ValueError("Frozen model changed")
    timing = read(folder / "timing-blind.json")
    if read(folder / "finished.json")["duration"] != DURATION or timing["duration"] != DURATION:
        raise ValueError("Incomplete trial")
    start = timing["start_us"]
    with (folder / "aligned.jsonl").open("w", encoding="utf8") as f:
        stats, frames = align(folder, start+DURATION*1_000_000, f, start)
    windows = [dict(c, zone=None) for c in CUES]
    visits = summarize(frames, dict(start_us=start, cues=windows))
    for v in visits:
        del v["zone"], v["pair"]
        v["prediction"] = classify(model, v)
    result = dict(lock=lock, alignment=stats, visits=visits)
    write(folder / "predictions.json", result)
    return digest(result)


def score(folder, expected):
    pred = read(folder / "predictions.json")
    if digest(pred) != expected:
        raise ValueError("Prediction digest mismatch")
    key = read(folder / "answer-key.json")
    if digest(key) != pred["lock"]["key"] or digest(read(folder / "model.json")) != pred["lock"]["model"]:
        raise ValueError("Model or schedule mismatch")
    visits = pred["visits"]
    if sorted(key["zones"]) != list("AAAABBBB") or [v["visit"] for v in visits] != list(range(1,9)):
        raise ValueError("Incomplete order")
    for v, z in zip(visits, key["zones"]):
        v["cue"] = z
        v["match"] = v["prediction"] == z
    return dict(**pred, predictions_sha256=expected, total=len(visits),
                matches=sum(v["match"] for v in visits),
                abstentions=sum(v["prediction"] is None for v in visits))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest="action")
    collect = actions.add_parser("collect")
    collect.add_argument("--nodes", type=Path, required=True)
    collect.add_argument("--pilot", type=Path, required=True)
    collect.add_argument("--http", type=int, default=8768)
    actions.add_parser("predict").add_argument("folder", type=Path)
    reveal = actions.add_parser("score")
    reveal.add_argument("folder", type=Path)
    reveal.add_argument("--digest", required=True)
    args = parser.parse_args()
    if args.action == "collect":
        model = freeze(args.pilot)
        asyncio.run(run(args.nodes, args.http, None, prefix="blind",
                        factory=lambda n, p: BlindSession(n, p, model)))
    elif args.action == "predict":
        print(predict(args.folder))
    else:
        result = score(args.folder, args.digest)
        write(args.folder / "score.json", result)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
