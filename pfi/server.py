import asyncio
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import serial
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from .csi import BINS, parse
from .detector import Detector
from .presence import notify
from .trial import Trial


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def open_port(port, baud):
    device = serial.Serial(port=None, baudrate=baud, timeout=.25)
    device.dtr = device.rts = False
    device.port = port
    device.open()
    return device


def read_chunk(device):
    # Wait for one byte when idle and drain queued bytes in bulk during bursts.
    return device.read(min(8192, device.in_waiting or 1))


class Lines:
    """Keep partial rows across read timeouts and resynchronise at newlines."""
    def __init__(self):
        self.tail = b""

    def feed(self, chunk):
        *rows, tail = (self.tail + chunk).split(b"\n")
        # Retain an overlong prefix so the parser can reject the entire row.
        self.tail = tail[:2049]
        return (row + b"\n" for row in rows)


class Engine:
    def __init__(self, node, config, capture=None, home=None):
        self.info = dict(version=2, node=node, modality="wifi_csi")
        self.detector = Detector(config)
        self.capture = capture
        self.home = home
        self.bridge = "checking" if home else "off"
        self.pulses = 0
        self.trigger = asyncio.Event()
        self.clients = set()
        self.recent = deque(maxlen=1024)
        self.count = self.rejected = self.missing = 0
        self.sequence = self.trial = None
        self.latest = None
        self.status("waiting")

    def publish(self, **fields):
        message = dict(**self.info, utc=utc(), packets=self.count, rejected=self.rejected,
                       missing=self.missing, presence=self.bridge, accepted=self.pulses,
                       recording=self.capture is not None, **fields)
        data = json.dumps(message, separators=(",", ":"), allow_nan=False)
        if self.capture:
            self.capture.write(data + "\n")
            self.capture.flush()
        self.latest = data
        for queue in self.clients:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(data)

    def status(self, state):
        self.detector.reset()
        self.waiting_since = time.monotonic()
        self.recent.clear()
        self.sequence = self.trial = None
        self.trigger.clear()
        self.publish(type="status", state=state, config=asdict(self.detector.cfg),
                     bins=BINS, event="reset")

    def check_timeout(self, now):
        if self.recent and now - self.recent[-1] >= self.detector.cfg.gap:
            self.status("stale")
        elif not self.recent and now - self.waiting_since >= self.detector.cfg.gap:
            self.status("no_valid_csi")

    def ingest(self, line, now):
        self.check_timeout(now)
        try:
            packet = parse(line)
        except ValueError:
            self.rejected += 1
            return
        if packet is None:
            return
        self.accept(packet, now)

    def accept(self, packet, now, **metadata):
        """Process a validated sample from either transport."""
        if self.sequence is not None:
            if packet.sequence <= self.sequence:
                self.status("restarted")
            else:
                self.missing += packet.sequence - self.sequence - 1
        self.sequence = packet.sequence
        self.count += 1
        self.recent.append(now)
        while self.recent[0] < now - 6:
            self.recent.popleft()
        span = now - self.recent[0]
        hz = (len(self.recent)-1) / span if span >= 1 else None
        reading = self.detector.observe(now, packet.amplitude)
        if self.home and reading["event"] == "motion_start":
            self.trigger.set()
        trial = self.trial.update(now, reading) if self.trial else None
        self.publish(type="measurement", sequence=packet.sequence, rssi=packet.rssi,
                     first_invalid=packet.first_invalid, hz=hz, bins=BINS,
                     amplitude=packet.amplitude, trial=trial, config=asdict(self.detector.cfg),
                     **reading, **metadata)

    async def acquire(self, port, baud):
        while True:
            try:
                with open_port(port, baud) as device:
                    self.status("waiting")
                    lines = Lines()
                    while True:
                        chunk = await asyncio.to_thread(read_chunk, device)
                        now = time.monotonic()
                        self.check_timeout(now)
                        for line in lines.feed(chunk):
                            self.ingest(line, now)
            except serial.SerialException:
                self.status("port_unavailable")
                await asyncio.sleep(3)

    async def presence(self):
        while True:
            try:
                await asyncio.wait_for(self.trigger.wait(), timeout=4)
            except TimeoutError:
                pass
            pulse = self.trigger.is_set()
            self.trigger.clear()
            self.bridge = await asyncio.to_thread(notify, self.home, pulse)
            if self.bridge == "accepted":
                self.pulses += 1

    def command(self, command):
        if command in ("trial", "calibrate"):
            self.status("waiting")
            if command == "trial":
                self.trial = Trial()

    async def stream(self, ws):
        queue = asyncio.Queue(maxsize=64)
        self.clients.add(queue)

        async def send():
            await ws.send(self.latest)
            while True:
                await ws.send(await queue.get())

        sender = asyncio.create_task(send())
        try:
            async for command in ws:
                if ws.request.headers.get("Origin") is not None:
                    self.command(command)
        except ConnectionClosed:
            pass
        finally:
            self.clients.remove(queue)
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)


def service(engine, port, *, dashboard="dashboard.html"):
    host = "127.0.0.1"
    address = f"{host}:{port}"
    page = Path(__file__).with_name(dashboard).read_text(encoding="utf8")

    def route(connection, request):
        if request.headers.get_all("Host") != [address]:
            return connection.respond(403, "Local clients only")
        if request.path == "/ws":
            return None
        if request.path != "/":
            return connection.respond(404, "Unknown path")
        response = connection.respond(200, page)
        del response.headers["Content-Type"]
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            f"default-src 'none'; connect-src ws://{address}; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        return response

    return serve(engine.stream, host, port, process_request=route,
                 origins=[None, "http://" + address], max_size=128, compression=None)
