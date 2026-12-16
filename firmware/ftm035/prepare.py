"""Generate one local-only test network, reuse for both application builds."""
from pathlib import Path
import secrets
import sys

folder = Path(sys.argv[1]) / "private"
role = sys.argv[2]
if role not in ("responder", "initiator"):
    raise SystemExit("Choose responder or initiator")
folder.mkdir(parents=True, exist_ok=True)
pair = folder / "pair.key"
if not pair.exists():
    with pair.open("x", encoding="ascii") as f:
        f.write(secrets.token_hex(8)+" "+secrets.token_hex(24))
ssid, psk = pair.read_text(encoding="ascii").split()
(folder / "local.h").write_text(f'#define TEST_SSID "{ssid}"\n#define TEST_PSK "{psk}"\n'
                               f'#define RESPONDER {int(role=="responder")}\n',encoding="ascii")
