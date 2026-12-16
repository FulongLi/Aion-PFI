"""Two-board FTM measurements. Never record unrelated UART traffic."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
import time

import serial


def parse(line):
    if not line.endswith(b"\n"):
        return None
    fields = line.strip().split()
    if fields[:1] != [b"FTM35"] or len(fields) < 2:
        return None
    kind = fields[1]
    lengths = {b"WAIT":2, b"RESPONDER":2, b"TIMEOUT":3, b"FAIL":4, b"OK":9}
    if len(fields) != lengths.get(kind) or not all(re.fullmatch(rb"-?\d{1,10}", f) for f in fields[2:]):
        return None
    row = dict(status=kind.decode("ascii"))
    if len(fields) == 2:
        return row
    seq, *values = map(int, fields[2:])
    if not 0 < seq < 2**32:
        return None
    row["sequence"] = seq
    if kind == b"FAIL":
        row["code"] = values[0]
    if kind == b"OK":
        cm, ns, raw_ns, valid, entries, rssi = values
        if not (0 <= min(cm, ns, raw_ns) and max(cm, ns, raw_ns) < 2**32
                and 0 < valid <= entries <= 32 and -128 <= rssi <= 0):
            return None
        row.update(cm=cm, rtt_ns=ns, raw_ns=raw_ns, valid=valid, entries=entries, rssi=rssi)
    return row


def summary(rows, reference=None):
    cm = sorted(r["cm"] for r in rows if r["status"] == "OK")
    counts = Counter(r["status"] for r in rows)
    out = dict(reference_cm=reference, events=dict(counts), sessions=len(cm),
               attempts=sum(counts[k] for k in ("OK","FAIL","TIMEOUT")))
    if not cm:
        return out
    center = statistics.median(cm)
    out.update(median_cm=center, min_cm=cm[0], max_cm=cm[-1], zero=cm.count(0),
               mad_cm=statistics.median(abs(v-center) for v in cm),
               p10_cm=cm[math.ceil(.1*len(cm))-1], p90_cm=cm[math.ceil(.9*len(cm))-1],
               median_valid=statistics.median(r["valid"] for r in rows if r["status"]=="OK"))
    if reference is not None:
        out.update(bias_cm=center-reference,
                   mae_cm=round(statistics.mean(abs(v-reference) for v in cm),2))
    return out


def capture(port, seconds, reference):
    folder = Path("captures") / datetime.now(timezone.utc).strftime("ftm-%Y%m%dT%H%M%S.%fZ")
    rows = []
    with serial.Serial(port=None, baudrate=115200, timeout=.25) as device:
        device.dtr = device.rts = False
        device.port = port
        device.open()
        device.reset_input_buffer()
        folder.mkdir(parents=True)
        print(folder, flush=True)
        with (folder/"sessions.jsonl").open("x", encoding="utf8") as f:
            stop = time.perf_counter()+seconds
            while time.perf_counter() < stop:
                row = parse(device.read_until(b"\n", 256))
                if row is None:
                    continue
                row.update(utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                           reference_cm=reference)
                rows.append(row)
                print(json.dumps(row), file=f, flush=True)
    result = summary(rows, reference)
    (folder/"summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--reference-cm", type=int, help="Operator-measured antenna separation")
    args = parser.parse_args()
    if args.seconds < 1 or (args.reference_cm is not None and args.reference_cm <= 0):
        parser.error("Duration and reference distance must be positive")
    capture(args.port, args.seconds, args.reference_cm)
