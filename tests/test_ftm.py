"""UART format fixtures only. These values do not validate ranging."""
import unittest

from pfi.ftm import parse, summary


class FtmTest(unittest.TestCase):
    def test_frames_and_units(self):
        row = parse(b"FTM35 OK 3 124 8 22 27 31 -48\r\n")
        self.assertEqual(row["cm"], 124)
        self.assertEqual(row["rtt_ns"], 8)
        self.assertEqual(row["raw_ns"], 22)
        self.assertEqual(row["valid"], 27)
        self.assertEqual(row["entries"], 31)
        self.assertEqual(row["rssi"], -48)

    def test_unrelated_incomplete_and_invalid_lines(self):
        for line in [b"unknown\n", b"FTM35 WRONG\n", b"FTM35 OK 3 1 2 3 4 5 -42",
                     b"FTM35 OK 3 1 2 3 7 5 -42\n", b"FTM35 OK 3 1 2 3 0 5 -42\n",
                     b"FTM35 OK 3 1 2 3 4 5 1\n", b"FTM35 WAIT extra\n", b"FTM35 \xff\n"]:
            self.assertIsNone(parse(line))

    def test_reference_is_optional(self):
        row = parse(b"FTM35 OK 1 0 0 4 31 31 -50\n")
        result = summary([row, parse(b"FTM35 TIMEOUT 2\n"), parse(b"FTM35 FAIL 3 2\n")])
        self.assertNotIn("mae_cm", result)
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(result["sessions"], 1)
        self.assertEqual(result["zero"], 1)
        self.assertNotIn("median_cm", summary([parse(b"FTM35 WAIT\n")]))

    def test_error_and_spread(self):
        rows = [dict(status="OK", cm=x, valid=24) for x in [99, 80, 115, 98, 123]]
        result = summary(rows, 100)
        self.assertEqual(result["bias_cm"], -1)
        self.assertEqual(result["mad_cm"], 16)
        self.assertEqual(result["mae_cm"], 12.2)
        self.assertEqual(result["p10_cm"], 80)
        self.assertEqual(result["p90_cm"], 123)
