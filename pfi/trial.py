"""Server-timed instructions. These are cues, never ground truth."""
from statistics import median


class Trial:
    phases = ("still", "move", "still", "move", "still", "move", "still")
    duration = 8

    def __init__(self):
        self.start = None
        self.samples = [[] for _ in self.phases]
        self.summary = None

    def update(self, now, reading):
        if self.summary is not None:
            return {"phase": "complete", "summary": self.summary}
        if self.start is None:
            if reading["event"] != "calibrated":
                return {"phase": "calibrating"}
            self.start = now
        elapsed = now - self.start
        index = int(elapsed // self.duration)
        if index >= len(self.phases):
            self.summary = []
            for phase, samples in zip(self.phases, self.samples):
                scores = [v for v, _ in samples]
                self.summary.append(dict(phase=phase, count=len(scores),
                                         median=median(scores) if scores else None,
                                         disturbed=sum(active for _, active in samples)))
            return {"phase": "complete", "summary": self.summary}
        offset = elapsed % self.duration
        if offset >= 2 and reading["score"] is not None:
            self.samples[index].append((reading["score"], reading["state"] == "disturbed"))
        return dict(phase=self.phases[index], step=index+1, remaining=self.duration-offset)
