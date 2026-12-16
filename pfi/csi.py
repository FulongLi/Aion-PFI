"""Only the ESP32-S3 csi_recv_router LLTF, 20 MHz, no secondary channel."""
import csv
import math
import re
from dataclasses import dataclass

# Fixed dimensions even when first_word_invalid changes (drop +1 in both cases).
BINS = (*range(-26, 0), *range(2, 27))


@dataclass(frozen=True)
class Packet:
    sequence: int
    rssi: int
    first_invalid: bool
    amplitude: tuple[float, ...]


def parse(line: bytes) -> Packet | None:
    """Discard unrelated serial output. Reject bad CSI without echoing the line."""
    if not line.startswith(b"CSI_DATA,"):
        return None
    try:
        if len(line) > 2048 or not line.endswith((b'"\n', b'"\r\n')):
            raise ValueError
        f = next(csv.reader([line.decode("ascii")], strict=True))
        if len(f) != 25 or not re.fullmatch(r"(?:[\da-fA-F]{2}:){5}[\da-fA-F]{2}", f[2]):
            raise ValueError
        if not all(re.fullmatch(r"-?\d+", x) for x in f[1:2] + f[3:24]):
            raise ValueError
        seq, rssi = int(f[1]), int(f[3])
        if seq < 0 or not -128 <= rssi <= 0 or f[5] not in ("0", "1") or f[21] != f[5]:
            raise ValueError
        if f[7] != "0" or f[17] != "0" or f[22] != "128" or f[23] not in ("0", "1"):
            raise ValueError
        if not re.fullmatch(r"\[-?\d+(?:,-?\d+){127}\]", f[24]):
            raise ValueError
        values = list(map(int, f[24][1:-1].split(",")))
        # The firmware scales signed bytes and prints int16_t.
        if min(values) < -32768 or max(values) > 32767:
            raise ValueError
        amp = tuple(math.hypot(values[2*k], values[2*k+1]) for k in BINS)
        if not any(amp):
            raise ValueError
        return Packet(seq, rssi, bool(int(f[23])), amp)
    except (ValueError, csv.Error, StopIteration):
        raise ValueError("Invalid or unsupported CSI frame") from None
