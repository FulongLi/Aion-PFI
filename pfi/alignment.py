"""Estimate link sample times on a common host axis. No oscillator sync."""
from collections import Counter, deque
import json
from statistics import median

import numpy as np

from .network import NAMES

STEP = 100_000  # microseconds
RADIUS = 45_000
WARMUP = 2_000_000
MAX_SPAN = 40_000


def quantiles(values):
    if not values:
        return None
    return dict(zip(("p50", "p95", "max"), np.round(np.percentile(values, [50, 95, 100]), 3).tolist()))


class Clock:
    """Per-boot rolling offset, trained on low RTT observations only."""
    def __init__(self):
        self.last = None
        self.offsets = deque(maxlen=400)
        self.counts = Counter()
        self.residual_ms = []

    def map(self, row):
        rx, stamp, boot = row["host_rx_us"], row["device_us"], row["reboots"]
        self.counts["received"] += 1
        if self.last:
            previous, raw, epoch, extended = self.last
            if rx <= previous:
                self.counts["out_of_order"] += 1
                return None
            if epoch != boot or rx - previous >= 3_000_000:
                self.counts["resets"] += 1
                self.offsets.clear()
            else:
                delta = (stamp - raw) % (1 << 32)
                if not 0 < delta < (1 << 31):
                    self.counts["stale"] += 1
                    return None
                if stamp < raw:
                    self.counts["wraps"] += 1
                stamp = extended + delta
        self.last = rx, row["device_us"], boot, stamp
        while self.offsets and self.offsets[0][0] < rx - 12_000_000:
            self.offsets.popleft()
        if not 0 <= row["rtt_ms"] <= 40:
            self.counts["slow"] += 1
            return None
        offset = rx - 500 * row["rtt_ms"] - stamp
        if len(self.offsets) < 12:
            self.offsets.append((rx, offset))
            self.counts["warmup"] += 1
            return None
        # Predict before including this packet. RTT midpoint is a proxy,
        # since the AP sample may precede the query and delays can differ.
        center = median(v for _, v in self.offsets)
        error = abs(offset - center)
        self.residual_ms.append(error / 1000)
        if error > 12_000:
            self.counts["outlier"] += 1
            return None
        self.offsets.append((rx, offset))
        self.counts["mapped"] += 1
        return min(rx, round(stamp + center))


def align(folder, end_us, output=None, start_us=WARMUP):
    """Replay independent logs. Missing slots remain missing, including outages."""
    slots, links = {}, {}
    first = (max(start_us, WARMUP) + STEP - 1) // STEP
    stop = max(first, (end_us - RADIUS) // STEP + 1)
    for name in NAMES:
        clock = Clock()
        with (folder / (name + ".jsonl")).open(encoding="utf8") as f:
            for row in map(json.loads, f):
                if row["type"] != "measurement":
                    continue
                t = clock.map(row)
                if t is None:
                    continue
                tick = (t + STEP // 2) // STEP
                dt = t - tick * STEP
                if not first <= tick < stop or abs(dt) > RADIUS:
                    continue
                slot = slots.setdefault(tick, {})
                if name not in slot or abs(dt) < abs(slot[name]["dt_us"]):
                    slot[name] = dict(dt_us=dt, seq=row["sequence"], boot=row["reboots"],
                                      variation=row["variation"])
        links[name] = dict(**clock.counts, midpoint_residual_ms=quantiles(clock.residual_ms))
    spans, frames = [], []
    for tick in range(first, stop):
        slot = slots.get(tick, {})
        frame = dict(t_us=tick * STEP, links=slot, complete=len(slot) == len(NAMES))
        frame["usable"] = False
        if frame["complete"]:
            times = [s["dt_us"] for s in slot.values()]
            spans.append((max(times) - min(times)) / 1000)
            frame["usable"] = max(times) - min(times) <= MAX_SPAN
            if frame["usable"]:
                frames.append(frame)
        if output:
            print(json.dumps(frame, allow_nan=False, separators=(",", ":")), file=output)
    return dict(ticks=stop-first, complete=len(spans), usable=len(frames),
                span_ms=quantiles(spans), links=links), frames
