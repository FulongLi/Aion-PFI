"""Inspect local V0.2 recordings without printing packets or identifiers."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path


def report(lines):
    first = last = None
    starts = ends = packets = 0
    states = Counter()
    trials = []
    complete = False
    for line in lines:
        if not line.endswith("\n"):
            break  # A recording can still be open.
        row = json.loads(line)
        if row["type"] != "measurement":
            complete = False
            continue
        packets += 1
        first = first or row
        last = row
        states[row["state"]] += 1
        starts += row["event"] == "motion_start"
        ends += row["event"] == "motion_end"
        trial = row.get("trial") or {}
        if trial.get("phase") == "complete" and not complete:
            complete = True
            trials.append(trial["summary"])
    if not packets:
        return {"measurements": 0}
    seconds = (datetime.fromisoformat(last["utc"]) - datetime.fromisoformat(first["utc"])).total_seconds()
    return dict(measurements=packets, elapsed_s=round(seconds, 3),
                rate_hz=round((packets-1)/seconds, 3) if seconds > 0 else None,
                rejected=last["rejected"], sequence_gaps=last["missing"],
                states=states, starts=starts, ends=ends, cues_accepted=last["accepted"],
                completed_prompt_sequences=trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    with parser.parse_args().capture.open(encoding="utf8") as stream:
        print(json.dumps(report(stream), indent=2))
