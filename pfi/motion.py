"""Live CSI disturbance monitor with a read-only signal stream and optional Aion cues."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time

from websockets.exceptions import ConnectionClosed

from .detector import Config
from .network import Network, NAMES
from .presence import MotionLight, notify, presence_home
from .server import service, utc


def link(row, spread):
    fresh = row["online"] and row["age_ms"] <= 600
    state = row["state"] if fresh else "offline"
    ready = state in ("disturbed", "quiet") and row.get("score") is not None
    score = row["score"] if ready else None
    # Compress large standardized spreads without interpreting them as probabilities.
    level = 1-math.exp(-max(0,score-1)/7) if ready else None
    return dict(node=row["node"], state=state, score=score, level=level,
                progress=row.get("progress") if fresh else None,
                hz=row.get("hz") if fresh else None, packets=row.get("packets",0),
                variation=row.get("variation") if fresh else None,
                baseline=row.get("baseline") if fresh else None,
                spread=spread.tolist() if fresh and spread is not None else None)


class Motion:
    def __init__(self):
        self.active = set()
        self.start = None
        self.peak = 0.
        self.count = 0
        self.last = None

    def update(self, now, links):
        ready = {r["node"] for r in links if r["level"] is not None}
        active = {r["node"] for r in links if r["state"] == "disturbed" and r["node"] in ready}
        level = max((r["level"] for r in links if r["node"] in active), default=0.)
        state = "active" if active else "quiet" if ready else "calibrating" if any(
            r["state"] != "offline" for r in links) else "offline"
        event = None
        if active and not self.active:
            self.start = now
            self.peak = 0.
            self.count += 1
            event = "start"
        if active:
            self.peak = max(level,self.peak)
        elif self.active:
            event = "end" if self.active <= ready else "lost"
            self.last = dict(duration=round(now-self.start,2), peak=self.peak, end=event)
            self.start = None
        self.active = active
        return dict(state=state, event=event, level=level, count=self.count, ready=len(ready),
                    duration=round(now-self.start,2) if active else None, last=self.last)


class Monitor:
    def __init__(self, net, home=None):
        self.net, self.home = net, home
        self.motion = Motion()
        self.latest = None
        self.changed = asyncio.Event()
        self.status = "checking" if home else "off"
        self.accepted = 0
        self.light = MotionLight(Path("captures")/"motion-base.json")
        self.next_cue = self.next_check = 0.

    def tick(self, now):
        links = [link(self.net.node(n,now),engine.detector.spread)
                 for n,engine in self.net.engines.items()]
        self.latest = dict(type="motion", utc=utc(), links=links,
                           bridge=self.status, accepted=self.accepted,
                           red=self.light.showing, red_count=self.light.transitions,
                           **self.motion.update(now,links))
        self.changed.set()
        return self.latest

    async def bridge(self):
        previous = pending = None
        try:
            while True:
                await self.changed.wait()
                self.changed.clear()
                row, now = self.latest, time.monotonic()
                active = row["state"] == "active"
                trigger = active and now >= self.next_cue
                if active != previous or trigger or now >= self.next_check:
                    previous = active
                    if trigger:
                        self.next_cue = now + 2.6 - 1.4*row["level"]
                    pending = asyncio.create_task(asyncio.to_thread(
                        notify, self.home, trigger, light=self.light, active=active))
                    self.status = await asyncio.shield(pending)
                    self.accepted += int(self.status == "accepted")
                    self.next_check = now + (.6 if active or self.light.original else 4)
        finally:
            # An in-flight red command must finish before the final restore.
            if pending:
                await pending
            for _ in range(3):
                if self.light.original is None:
                    break
                await asyncio.to_thread(notify,self.home,light=self.light,active=False)
                if self.light.original is not None:
                    await asyncio.sleep(.25)
            if self.light.original is not None:
                print("Colour restore pending. Reconnect Presence and restart the monitor.",flush=True)

    async def stream(self, ws):
        try:
            while True:
                if self.latest:
                    await ws.send(json.dumps(self.latest, allow_nan=False,separators=(",",":")))
                await asyncio.sleep(.1)
        except ConnectionClosed:
            pass

    async def watch(self, file):
        while True:
            row = self.tick(time.monotonic())
            if file:
                print(json.dumps(row,separators=(",",":"),allow_nan=False),file=file,flush=True)
            if row["event"]:
                print(row["utc"],row["event"],row["count"],"bridge",row["accepted"],flush=True)
            await asyncio.sleep(.1)


async def run(args, file):
    net = Network(args.nodes,15,Config(enter=args.enter,leave=args.leave),
                  selected=[NAMES[i-1] for i in args.links])
    monitor = Monitor(net, presence_home() if args.presence else None)
    async with service(monitor,args.http,dashboard="motion.html"):
        print(f"http://127.0.0.1:{args.http}/",flush=True)
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(monitor.watch(file))]
            if monitor.home:
                tasks.append(group.create_task(monitor.bridge()))
            try:
                await net.acquire(args.seconds)
            finally:
                for task in tasks:
                    task.cancel()
                print("Episodes",monitor.motion.count,"acknowledgments",monitor.accepted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nodes",required=True,type=Path)
    parser.add_argument("--links",nargs="+",type=int,choices=range(1,5),default=[1,2,3,4])
    parser.add_argument("--http",type=int,default=8769)
    parser.add_argument("--seconds",type=int)
    parser.add_argument("--enter",type=float,default=5)
    parser.add_argument("--leave",type=float,default=2)
    parser.add_argument("--presence",action="store_true")
    parser.add_argument("--record",action="store_true")
    args = parser.parse_args()
    if not 1 <= args.http <= 65535 or (args.seconds is not None and args.seconds < 1):
        parser.error("Check port and duration")
    file = None
    try:
        if args.record:
            folder = Path("captures")
            folder.mkdir(exist_ok=True)
            path = folder/datetime.now(timezone.utc).strftime("motion-%Y%m%dT%H%M%S.%fZ.jsonl")
            file = path.open("x",encoding="utf8")
            print("Recording",path,flush=True)
        asyncio.run(run(args,file))
    except KeyboardInterrupt:
        pass
    finally:
        if file:
            file.close()


if __name__ == "__main__":
    main()
