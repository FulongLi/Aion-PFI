"""Offline isolation checks for the four-receiver coordinator."""
import asyncio
import json
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect

from pfi.csi import Packet
from pfi.detector import Config
from pfi.server import service
from pfi.network_report import report, save_html
try:
    from pfi.network import Network, NAMES
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("Install requirements-v031.txt for network tests") from exc


class NetworkTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def prepare(self, n=4):
        for i, name in enumerate(NAMES[:n], 1):
            folder = self.root / name
            folder.mkdir(exist_ok=True)
            (folder / "node.key").write_bytes(bytes([i])*32)
            (folder / "node.addr").write_text(f"10.0.0.{i}")

    def network(self):
        return Network(self.root, 15, Config())

    def test_pairing_is_mandatory(self):
        with self.assertRaises(ValueError):
            self.network()

    def test_duplicate_identity(self):
        for filename in ("node.key", "node.addr"):
            self.prepare()
            (self.root / NAMES[-1] / filename).write_bytes((self.root / NAMES[0] / filename).read_bytes())
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.network()

    def test_partial_network(self):
        self.prepare(2)
        rows = self.network().snapshot()["nodes"]
        self.assertEqual([r["state"] for r in rows], ["offline", "offline", "unpaired", "unpaired"])

    def test_report_requires_overlap_for_all_four(self):
        for i, name in enumerate(NAMES):
            with (self.root / (name+".jsonl")).open("w", encoding="utf8") as f:
                for second in (1, 2, 3, 5) if i < 3 else (2, 3, 5):
                    row = dict(type="measurement", node=name, utc=f"2026-12-16T00:00:0{second}+00:00",
                               rtt_ms=3, polls=second, missing=0, rejected=0, reboots=0)
                    print(json.dumps(row), file=f)
            result = report(self.root)
            self.assertEqual(result["four_node_coverage"], i==3)
        self.assertEqual(result["longest_shared_utc_seconds"], 2)
        save_html(self.root, result)
        html = (self.root / "network-report.html").read_text(encoding="utf8")
        self.assertEqual(html.count("<svg "), 4)
        self.assertNotIn("2026-12-16", html)
        with self.assertRaises(FileExistsError):
            save_html(self.root, result)
        (self.root / (NAMES[3]+".jsonl")).write_text("")
        self.assertFalse(report(self.root)["four_node_coverage"])

    def test_independent_timeout(self):
        self.prepare()
        network = self.network()
        now = time.monotonic()
        for i, name in enumerate(NAMES):
            network.engines[name].accept(Packet(12, -45-i, False, (2.,)*51), now-4 if i==1 else now)
        snap = network.snapshot()
        self.assertEqual(snap["online"], 3)
        self.assertNotIn("amplitude", snap["nodes"][1])
        self.assertEqual(snap["nodes"][2]["rssi"], -47)
        self.assertEqual(len({id(e.detector) for e in network.engines.values()}), 4)

    async def test_receiver_failure_isolated_and_cancelled(self):
        self.prepare()
        network = self.network()
        stopped = set()

        async def worker(radio, engine):
            name = engine.info["node"]
            if name == NAMES[0]:
                raise OSError
            engine.accept(Packet(1, -53, False, (1.,)*51), time.monotonic())
            try:
                await asyncio.Event().wait()
            finally:
                stopped.add(name)

        with patch("pfi.network.Receiver.run", worker):
            await network.acquire(.3)
        self.assertEqual(network.snapshot()["online"], 3)
        self.assertEqual(stopped, set(NAMES[1:]))

    async def test_snapshot_does_not_expose_address(self):
        self.prepare()
        network = self.network()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        async with service(network, port, dashboard="network.html"):
            async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
                raw = await asyncio.wait_for(ws.recv(), 2)
                self.assertNotIn("10.0.0.", raw)
                self.assertEqual(json.loads(raw)["paired"], 4)
