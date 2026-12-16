"""Protocol unit tests only. Hardware evidence is recorded separately."""
import asyncio
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from pfi.detector import Config
from pfi.server import Engine
try:
    from pfi.wireless import Comparison, Receiver, SAMPLE, decode, local_address, request
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("Install requirements-v031.txt for wireless tests") from exc


class RadioTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.private = Path(directory.name)
        (self.private / "node.key").write_bytes(bytes(range(32)))
        self.rx = Receiver(self.private)
        self.query = request(self.rx.key)
        self.output = io.StringIO()
        self.engine = Engine("node-01", Config(), self.output)

    def packet(self, seq=1, boot=b"session1", rssi=-47, invalid=0, amp=3):
        header = b"PFR1" + self.query[4:16]
        nonce = boot + struct.pack("<I", seq)
        raw = SAMPLE.pack(seq, 123400, rssi, invalid, *([0, amp]*64))
        return header + nonce + self.rx.cipher.encrypt(nonce, raw, header)

    def deliver(self, data, now=1):
        self.rx.deliver(self.engine, self.query, data, .0035, now)

    def test_decoding_matches_serial_layout(self):
        data = self.packet(invalid=1)
        self.assertEqual((len(self.query), len(data)), (32, 310))
        self.deliver(data)
        row = json.loads(self.engine.latest)
        self.assertEqual(row["amplitude"], [3.0]*51)
        self.assertEqual(row["device_us"], 123400)
        self.assertEqual(row["rtt_ms"], 3.5)
        self.assertTrue(row["first_invalid"])
        self.assertNotIn("session1", self.output.getvalue())

    def test_bad_data(self):
        good = self.packet()
        for bad in [good[:-1], good+b"x", good[:45]+bytes([good[45]^1])+good[46:],
                    self.packet(rssi=1), self.packet(invalid=2), self.packet(amp=0)]:
            with self.assertRaises(ValueError):
                self.deliver(bad)
        self.assertEqual(self.engine.count, 0)

    def test_stale_challenge(self):
        with self.assertRaises(ValueError):
            decode(self.rx.cipher, request(self.rx.key), self.packet())

    def test_gap_duplicate_and_reboot(self):
        self.deliver(self.packet(seq=8))
        self.deliver(self.packet(seq=10), 1.2)
        with self.assertRaises(ValueError):
            self.deliver(self.packet(seq=10), 1.3)
        self.deliver(self.packet(seq=0, boot=b"session2"), 1.4)
        self.assertEqual((self.engine.missing, self.rx.reboots), (1, 1))
        self.assertEqual(len(self.engine.recent), 1)
        self.assertEqual(json.loads(self.engine.latest)["state"], "calibrating")

    def test_pair_encrypted_address(self):
        nonce = bytes(range(12))
        payload = nonce + self.rx.cipher.encrypt(nonce, bytes([10, 0, 0, 1]), b"PAIR")
        with patch("pfi.wireless.open_port") as uart:
            stream = uart.return_value.__enter__.return_value
            stream.read_until.side_effect = [b"discard\n", b"PFI_PAIR " + payload.hex().encode() + b"\r\n"]
            self.rx.pair("test")
        self.rx.load_address()
        self.assertEqual(self.rx.target[1], 49331)
        with self.assertRaises(ValueError):
            local_address("127.0.0.1")
        with self.assertRaises(ValueError):
            local_address("203.0.113.1")

    def test_uart_diagnostic(self):
        check = Comparison()
        check.add("udp", 1, 999)
        check.add("serial", 1, 999)
        check.add("serial", 2, 888)
        check.add("udp", 2, 999)
        self.assertEqual((check.counts["matched"], check.counts["mismatch"]), (1, 1))

    def test_wireless_does_not_open_uart(self):
        class Stop(Exception):
            pass

        async def exercise():
            self.rx.target = ("127.0.0.1", 49331)
            loop = asyncio.get_running_loop()
            with patch.object(loop, "sock_sendall", side_effect=Stop), \
                    patch("pfi.wireless.open_port") as uart:
                with self.assertRaises(Stop):
                    await self.rx.run(self.engine)
                uart.assert_not_called()

        asyncio.run(exercise())
