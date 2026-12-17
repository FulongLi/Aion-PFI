"""V0.3.2: four independent encrypted links and one loopback monitor."""
import argparse
import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from websockets.exceptions import ConnectionClosed

from .detector import Config
from .server import Engine, service, utc
from .wireless import Receiver

NAMES = tuple(f"node-{n:02d}" for n in range(1, 5))


class Network:
    def __init__(self, root, hz, config, files=None, *, selected=NAMES):
        self.engines = {}
        self.radios = {}
        self.errors = set()
        keys, addresses = set(), set()
        for name in NAMES:
            if name not in selected:
                continue
            home = root / name
            if not (home / "node.addr").exists():
                continue
            try:
                radio = Receiver(home, hz)
                radio.load_address()
            except (OSError, ValueError):
                raise ValueError(f"{name}: invalid private pairing files") from None
            if radio.key in keys or radio.target in addresses:
                raise ValueError(f"{name}: duplicate key or address, check pairing")
            keys.add(radio.key)
            addresses.add(radio.target)
            self.radios[name] = radio
            engine = Engine(name, config, (files or {}).get(name))
            engine.info.update(transport="udp", firmware="0.3.1", network="0.3.2")
            engine.status("waiting")
            self.engines[name] = engine
        if not self.radios:
            raise ValueError("No paired nodes. Expected node-01/node.addr and node.key.")
        self.hz = hz
        self.recording = bool(files)

    def node(self, name, now):
        if name not in self.radios:
            return dict(node=name, state="unpaired", online=False)
        engine, radio = self.engines[name], self.radios[name]
        row = json.loads(engine.latest)
        age = now-engine.recent[-1] if engine.recent else None
        online = age is not None and age < engine.detector.cfg.gap and name not in self.errors
        state = row["state"] if online else "offline"
        if name in self.errors:
            state = "retrying"
        result = dict(node=name, state=state, online=online, packets=engine.count,
                      missing=engine.missing, rejected=engine.rejected, polls=radio.polls,
                      reboots=radio.reboots, age_ms=None if age is None else round(age*1000))
        if online:
            for key in ("utc", "sequence", "device_us", "rssi", "hz", "rtt_ms", "score",
                        "variation", "baseline", "scale", "amplitude", "progress"):
                result[key] = row.get(key)
        return result

    def snapshot(self):
        now = time.monotonic()
        nodes = [self.node(n, now) for n in NAMES]
        return dict(type="network", version="0.3.2", utc=utc(), nodes=nodes,
                    online=sum(n["online"] for n in nodes), paired=len(self.radios),
                    poll_hz=self.hz, recording=self.recording)

    async def stream(self, ws):
        try:
            while True:
                await ws.send(json.dumps(self.snapshot(), allow_nan=False, separators=(",", ":")))
                await asyncio.sleep(.2)
        except ConnectionClosed:
            pass

    async def receive(self, name, offset):
        await asyncio.sleep(offset)
        engine, radio = self.engines[name], self.radios[name]
        while True:
            self.errors.discard(name)
            try:
                await radio.run(engine)
            except OSError:
                self.errors.add(name)
                engine.status("retrying")
                await asyncio.sleep(2)

    async def acquire(self, seconds):
        # Stagger the initial polls, with no cross-node barrier or shared timeout.
        jobs = [asyncio.create_task(self.receive(n, i/(4*self.hz)), name=n)
                for i, n in enumerate(self.radios)]
        try:
            async with asyncio.timeout(seconds):
                await asyncio.gather(*jobs)
        except TimeoutError:
            pass
        finally:
            for task in jobs:
                task.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


async def run(args):
    with ExitStack() as stack:
        files = {}
        if args.record:
            folder = Path("captures") / datetime.now(timezone.utc).strftime("network-%Y%m%dT%H%M%S.%fZ")
            folder.mkdir(parents=True, exist_ok=False)
            for name in NAMES:
                if (args.nodes / name / "node.addr").is_file():
                    files[name] = stack.enter_context((folder / (name + ".jsonl")).open("x", encoding="utf8"))
            print("Recording", folder, flush=True)
        network = Network(args.nodes, args.poll_hz, Config(), files)
        async with service(network, args.http, dashboard="network.html"):
            print(f"{len(network.radios)}/4 paired - http://127.0.0.1:{args.http}/", flush=True)
            try:
                await network.acquire(args.seconds)
            finally:
                for name, radio in network.radios.items():
                    engine = network.engines[name]
                    print(name, "polls", radio.polls, "accepted", engine.count,
                          "missing", engine.missing, "rejected", engine.rejected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes", type=Path, required=True, help="Private pairing root")
    parser.add_argument("--http", type=int, default=8765)
    parser.add_argument("--poll-hz", type=int, default=15, choices=range(1,31), metavar="1..30")
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--seconds", type=int)
    args = parser.parse_args()
    if not 1 <= args.http <= 65535 or (args.seconds is not None and args.seconds <= 0):
        parser.error("Invalid port or duration")
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
