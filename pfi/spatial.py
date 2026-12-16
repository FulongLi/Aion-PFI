"""Local two-zone CSI experiment with server-timed cues and offline alignment."""
import argparse
import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time

from websockets.exceptions import ConnectionClosed

from .detector import Config
from .network import NAMES, Network
from .server import service


def schedule():
    cues = []
    t = 0
    for pair, order in enumerate(("AB", "BA", "BA", "AB"), 1):
        for zone in order:
            visit = len(cues)//3 + 1
            for phase, seconds in (("go", 12 if visit == 1 else 8), ("still", 7), ("move", 8)):
                cues.append(dict(pair=pair, visit=visit, zone=zone, phase=phase,
                                 start=t, end=t+seconds))
                t += seconds
    return cues


CUES = schedule()
DURATION = CUES[-1]["end"]


def cue_at(elapsed, cues=CUES):
    for cue in cues:
        if cue["start"] <= elapsed < cue["end"]:
            return dict(**cue, remaining=math.ceil(cue["end"] - elapsed))
    return dict(phase="done")


class Session:
    cues = CUES
    version = "0.3.3"

    def __init__(self, network, folder):
        self.network, self.folder = network, folder
        self.origin = time.perf_counter()
        for radio in network.radios.values():
            radio.rx_origin = self.origin
        self.started = asyncio.Event()
        self.start = None

    def ready(self):
        return all(e.recent and time.monotonic() - e.recent[-1] < .5 and e.count >= 30
                   for e in self.network.engines.values()) and len(self.network.engines) == 4

    def save_plan(self, start_us):
        meta = dict(version=self.version, start_us=start_us, cues=self.cues, labels="prompts only")
        (self.folder / "protocol.json").write_text(json.dumps(meta, indent=2), encoding="utf8")

    def begin(self):
        if self.start is None and self.ready():
            self.start = time.perf_counter()
            self.save_plan(round((self.start-self.origin)*1e6))
            self.started.set()

    async def stream(self, ws):
        async def push():
            while True:
                snap = self.network.snapshot()
                cue = cue_at(time.perf_counter()-self.start, self.cues) if self.started.is_set() else dict(phase="wait")
                await ws.send(json.dumps(dict(cue=cue, version=self.version, ready=self.ready(), online=snap["online"],
                                              counts=[n["packets"] for n in snap["nodes"]])))
                await asyncio.sleep(.1)

        sender = asyncio.create_task(push())
        try:
            async for cmd in ws:
                if cmd == "start" and ws.request.headers.get("Origin") is not None:
                    self.begin()
        except ConnectionClosed:
            pass
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)


async def run(root, port, seconds, *, factory=Session, prefix="spatial"):
    folder = Path("captures") / datetime.now(timezone.utc).strftime(prefix+"-%Y%m%dT%H%M%S.%fZ")
    folder.mkdir(parents=True)
    print("Recording", folder, flush=True)
    with ExitStack() as stack:
        files = {n: stack.enter_context((folder / (n+".jsonl")).open("x", encoding="utf8")) for n in NAMES}
        network = Network(root, 15, Config(), files)
        if len(network.radios) != 4:
            raise ValueError("Pair all four nodes for this experiment")
        session = factory(network, folder)
        async with service(session, port, dashboard="spatial.html"):
            print(f"http://127.0.0.1:{port}/", flush=True)
            if seconds:
                await network.acquire(seconds)
                (folder / "timing.json").write_text(json.dumps(dict(seconds=seconds)))
            else:
                polling = asyncio.create_task(network.acquire(None))
                try:
                    await asyncio.wait_for(session.started.wait(), 600)
                    print("Trial started", flush=True)
                    await asyncio.wait_for(asyncio.shield(polling), DURATION+3)
                except TimeoutError:
                    if session.start is None:
                        print("Start timed out")
                        return
                finally:
                    polling.cancel()
                    await asyncio.gather(polling, return_exceptions=True)
                (folder / "finished.json").write_text(json.dumps(dict(duration=DURATION)))
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes", type=Path, required=True)
    parser.add_argument("--http", type=int, default=8767)
    parser.add_argument("--timing-only", type=int, metavar="SECONDS")
    args = parser.parse_args()
    if not 1 <= args.http <= 65535 or (args.timing_only is not None and args.timing_only < 5):
        parser.error("Check port and duration (at least 5 seconds)")
    try:
        folder = asyncio.run(run(args.nodes, args.http, args.timing_only))
        if folder:
            from .spatial_report import report
            print(json.dumps(report(folder), indent=2))
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
