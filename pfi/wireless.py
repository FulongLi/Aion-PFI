"""Single-node, receiver-paced ESP32-S3 CSI over authenticated local UDP."""
import asyncio
from collections import Counter, deque
from contextlib import nullcontext
import hmac
import ipaddress
import math
import re
import secrets
import socket
import struct
import time
import zlib

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .csi import BINS, Packet
from .server import Lines, open_port


SAMPLE = struct.Struct("<IIbB128h")
PORT = 49331


def request(key):
    header = b"PFQ1" + secrets.token_bytes(12)
    return header + hmac.digest(key, header, "sha256")[:16]


def decode(cipher, query, data):
    if len(data) != SAMPLE.size + 44 or data[:16] != b"PFR1" + query[4:16]:
        raise ValueError("Unexpected reply")
    try:
        raw = cipher.decrypt(data[16:28], data[28:], data[:16])
    except InvalidTag:
        raise ValueError("Invalid authentication tag") from None
    seq, stamp, rssi, flag, *iq = SAMPLE.unpack(raw)
    if raw[:4] != data[24:28] or flag > 1 or rssi > 0:
        raise ValueError("Invalid sample header")
    amp = tuple(math.hypot(iq[2*k], iq[2*k+1]) for k in BINS)
    if not any(amp):
        raise ValueError("Empty signal")
    return Packet(seq, rssi, bool(flag), amp), stamp, data[16:24], zlib.crc32(raw)


def local_address(value):
    addr = ipaddress.IPv4Address(value)
    if not any(addr in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Only private LAN addresses supported")
    return str(addr)


class Comparison:
    """Bounded serial checksum comparison. UART never feeds the detector."""
    def __init__(self):
        self.lines = Lines()
        self.pending = {}
        self.counts = Counter()

    def add(self, source, seq, crc):
        self.counts[source] += 1
        if seq in self.pending:
            other, digest = self.pending.pop(seq)
            if other != source:
                self.counts["matched" if digest == crc else "mismatch"] += 1
                return
        self.pending[seq] = (source, crc)
        if len(self.pending) > 256:
            self.pending.pop(next(iter(self.pending)))

    def drain(self, device):
        if device.in_waiting:
            for row in self.lines.feed(device.read(min(device.in_waiting, 8192))):
                match = re.fullmatch(rb"PFI_TX (\d+) ([0-9a-f]{8})\r?\n", row)
                if match:
                    self.add("serial", int(match[1]), int(match[2], 16))


class Receiver:
    def __init__(self, private, hz=15):
        self.key = (private / "node.key").read_bytes()
        if len(self.key) != 32 or not 1 <= hz <= 30:
            raise ValueError("Invalid node key or poll frequency")
        self.cipher = AESGCM(self.key)
        self.address_file = private / "node.addr"
        self.period = 1/hz
        self.boot = self.sequence = None
        self.polls = self.replies = self.reboots = 0
        self.latencies = deque(maxlen=2048)
        self.rx_origin = None

    def pair(self, port):
        with open_port(port, 921600) as device:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                line = device.read_until(b"\n", 256)
                match = re.fullmatch(rb"PFI_PAIR ([0-9a-f]{64})\r?\n", line)
                if match:
                    data = bytes.fromhex(match[1].decode("ascii"))
                    try:
                        address = self.cipher.decrypt(data[:12], data[12:], b"PAIR")
                    except InvalidTag:
                        raise ValueError("Wrong node key") from None
                    self.address_file.write_text(local_address(address), encoding="ascii")
                    print("Local pairing successful", flush=True)
                    return
        raise ValueError("No pairing frame. Check Wi-Fi association and serial port.")

    def load_address(self):
        if not self.address_file.is_file():
            raise ValueError("No paired node. Connect USB and use --pair once.")
        self.target = (local_address(self.address_file.read_text(encoding="ascii").strip()), PORT)

    def deliver(self, engine, q, data, elapsed, now, compare=None, received=None):
        packet, stamp, boot, crc = decode(self.cipher, q, data)
        if self.boot != boot:
            if self.boot is not None:
                self.reboots += 1
                engine.status("restarted")
            self.boot, self.sequence = boot, None
        if self.sequence is not None and packet.sequence <= self.sequence:
            raise ValueError("Duplicate or out-of-order reply")
        self.sequence = packet.sequence
        self.replies += 1
        rtt = round(elapsed*1000, 2)
        self.latencies.append(rtt)
        if compare:
            compare.add("udp", packet.sequence, crc)
        timing = {}
        if self.rx_origin is not None and received is not None:
            timing["host_rx_us"] = round((received - self.rx_origin) * 1e6)
        engine.accept(packet, now, device_us=stamp, rtt_ms=rtt, polls=self.polls,
                      reboots=self.reboots, **timing)

    async def run(self, engine, compare_port=None):
        loop = asyncio.get_running_loop()
        compare = Comparison() if compare_port else None
        serial = open_port(compare_port, 921600) if compare else nullcontext()
        with serial as device, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.connect(self.target)
            try:
                while True:
                    if compare:
                        compare.drain(device)
                    q = request(self.key)
                    engine.check_timeout(time.monotonic())
                    sent = time.perf_counter()
                    self.polls += 1
                    try:
                        await loop.sock_sendall(sock, q)
                        async with asyncio.timeout(.2):
                            while True:
                                data = await loop.sock_recv(sock, 512)
                                received = time.perf_counter()
                                # Discard late replies without consuming the current poll.
                                if data[4:16] != q[4:16]:
                                    engine.rejected += 1
                                    continue
                                self.deliver(engine, q, data, received-sent,
                                             time.monotonic(), compare, received)
                                break
                    except ValueError:
                        engine.rejected += 1
                    except OSError:
                        # Timeout, unplug or temporary network outage.
                        pass
                    await asyncio.sleep(max(0, self.period - (time.perf_counter()-sent)))
            finally:
                print(f"UDP polls {self.polls}, replies {self.replies}, restarts {self.reboots}")
                if self.latencies:
                    ordered = sorted(self.latencies)
                    print(f"RTT ms median {ordered[len(ordered)//2]}, p95 {ordered[int(.95*len(ordered))]}")
                if compare:
                    compare.drain(device)
                    print("UART checksum comparison", dict(compare.counts))
