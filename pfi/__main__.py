import argparse
import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
import re

from .detector import Config
from .presence import presence_home
from .server import Engine, service


async def run(args, config):
    with ExitStack() as stack:
        output = None
        if args.record:
            folder = Path("captures")
            folder.mkdir(exist_ok=True)
            name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ.jsonl")
            output = stack.enter_context((folder / name).open("x", encoding="utf8"))
            print("Recording", name, flush=True)
        radio = None
        if args.wireless:
            try:
                from .wireless import Receiver
            except ModuleNotFoundError as exc:
                if exc.name != "cryptography":
                    raise
                raise ValueError("Install requirements-v031.txt for wireless mode") from None
            radio = Receiver(args.wireless, args.poll_hz)
            if args.pair:
                radio.pair(args.port)
            radio.load_address()
        engine = Engine(args.node, config, output, presence_home() if args.presence else None)
        if radio:
            engine.info.update(transport="udp", firmware="0.3.1")
            engine.status("waiting")
        async with service(engine, args.http):
            print(f"PFI dashboard http://127.0.0.1:{args.http}/", flush=True)
            tasks = [radio.run(engine, args.port if args.compare else None) if radio
                     else engine.acquire(args.port, args.baud)]
            if args.presence:
                tasks.append(engine.presence())
            job = asyncio.gather(*tasks)
            try:
                await asyncio.wait_for(job, timeout=args.seconds)
            except TimeoutError:
                pass
            finally:
                print(f"Accepted {engine.count}, rejected {engine.rejected}, "
                      f"missing {engine.missing}, Presence acknowledgments {engine.pulses}")


def main():
    p = argparse.ArgumentParser(description="Aion PFI • ESP32-S3 LLTF monitor")
    p.add_argument("--port", default="COM3")
    p.add_argument("--wireless", type=Path, metavar="PRIVATE_DIR",
                   help="V0.3.1 encrypted UDP input, no serial connection required")
    p.add_argument("--pair", action="store_true", help="Learn node address once over USB")
    p.add_argument("--compare", action="store_true", help="Cross-check UDP samples with UART CRCs")
    p.add_argument("--poll-hz", type=int, choices=range(1, 31), default=15, metavar="1..30")
    p.add_argument("--baud", type=int, default=921600)
    p.add_argument("--http", type=int, default=8765)
    p.add_argument("--node", default="node-01", help="Anonymous link label")
    p.add_argument("--seconds", type=int, help="Stop after N seconds")
    p.add_argument("--record", action="store_true", help="Save sanitised local JSONL")
    p.add_argument("--presence", action="store_true", help="Signal an open Aion companion")
    for key in ("calibration", "enter", "leave", "attack", "release"):
        p.add_argument("--" + key, type=float, default=getattr(Config, key))
    args = p.parse_args()
    if (args.pair or args.compare) and not args.wireless:
        p.error("--pair and --compare require --wireless")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", args.node):
        p.error("Use a short anonymous node label")
    if not 1 <= args.http <= 65535 or args.baud <= 0 or (args.seconds is not None and args.seconds <= 0):
        p.error("Invalid HTTP port, baud or duration")
    try:
        cfg = Config(args.calibration, args.enter, args.leave, args.attack, args.release)
        asyncio.run(run(args, cfg))
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
