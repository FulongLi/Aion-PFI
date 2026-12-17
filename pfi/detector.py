"""Per-link streaming detector. All durations use monotonic seconds."""
from collections import deque
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class Config:
    calibration: float = 12
    enter: float = 5
    leave: float = 2
    attack: float = .25
    release: float = .8
    gap: float = 3

    def __post_init__(self):
        if not all(map(math.isfinite, vars(self).values())) or not (
            self.enter > self.leave > 0 and self.calibration >= 3
            and min(self.attack, self.release) >= 0 and self.gap >= 1
        ):
            raise ValueError("Require enter > leave > 0, calibration >= 3 s and nonnegative dwell")


class Detector:
    def __init__(self, config: Config):
        self.cfg = config
        self.reset()

    def reset(self):
        self.window = deque(maxlen=512)
        self.training = deque(maxlen=4096)
        self.last = self.since = self.pending = None
        self.center = self.scale = None
        self.spread = None
        self.unstable = False
        self.active = False

    def calibrate(self, now, variation):
        self.training.append((now, variation))
        while len(self.training) > 20 and self.training[0][0] < now - self.cfg.calibration:
            self.training.popleft()
        if now - self.since < self.cfg.calibration or len(self.training) < 20:
            return None
        values = np.array([v for _, v in self.training])
        center = float(np.median(values))
        sigma = float(1.4826 * np.median(np.abs(values - center)))
        # Don't lock in an inflated threshold when the room is changing at startup.
        # The absolute allowance also covers very low-variation links.
        q1, q3 = np.percentile(values, [25, 75])
        self.unstable = max(sigma, (q3-q1)/1.349) > max(.01, .18 * center)
        if self.unstable:
            return None
        self.center, self.scale = center, max(.005, sigma)
        return "calibrated"

    def observe(self, now, amplitude):
        if self.last is not None and now - self.last >= self.cfg.gap:
            self.reset()
        dt = 0 if self.last is None else now - self.last
        self.last = now
        if self.since is None:
            self.since = now
        a = np.asarray(amplitude, dtype=float)
        self.window.append((now, a / np.sqrt(np.mean(a*a))))
        # This router delivers ~10 packets in 60 ms, then a ~1 s gap.
        while self.window[0][0] < now - 2.4:
            self.window.popleft()

        variation = score = event = None
        self.spread = None
        if len(self.window) >= 5 and now - self.window[0][0] >= .55:
            # Trim isolated packet spikes before pooling across carriers.
            lo, hi = np.percentile([v for _, v in self.window], [20, 80], axis=0)
            self.spread = hi - lo
            variation = float(np.median(self.spread))
            if self.center is None:
                event = self.calibrate(now, variation)
            else:
                score = (variation - self.center) / self.scale
                crossing = score <= self.cfg.leave if self.active else score >= self.cfg.enter
                if crossing:
                    if self.pending is None:
                        self.pending = now
                    dwell = self.cfg.release if self.active else self.cfg.attack
                    if now - self.pending >= dwell:
                        self.active = not self.active
                        self.pending = None
                        event = "motion_start" if self.active else "motion_end"
                else:
                    self.pending = None
                    if not self.active and abs(score) < self.cfg.leave:
                        self.center += (variation - self.center) * (1 - math.exp(-dt / 60))
        else:
            self.pending = None

        if self.center is None:
            state = "unstable" if self.unstable else "calibrating"
        elif variation is None:
            state = "insufficient"
        else:
            state = "disturbed" if self.active else "quiet"
        return dict(variation=variation, baseline=self.center, scale=self.scale, score=score,
                    state=state, event=event, progress=min(1, (now-self.since)/self.cfg.calibration,
                                                          len(self.training)/20))
