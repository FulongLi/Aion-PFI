"""Generate private build inputs from an existing ESP-IDF router project."""
import argparse
import json
from pathlib import Path
import re
import secrets


def c_bytes(data):
    return "{" + ",".join(str(x) for x in data) + "}"


def prepare(router, output):
    config = (router / "sdkconfig").read_text(encoding="utf8")
    if not all(line in config.splitlines() for line in [
        'CONFIG_IDF_TARGET="esp32s3"', 'CONFIG_ESP_WIFI_CSI_ENABLED=y',
        'CONFIG_ESP_CONSOLE_UART_BAUDRATE=921600', 'CONFIG_MBEDTLS_GCM_C=y'
    ]):
        raise SystemExit("Expected the validated ESP32-S3 CSI configuration")

    def credential(name, limit):
        match = re.search(r"^CONFIG_EXAMPLE_WIFI_" + name + r'=(".*")$', config, re.M)
        if not match:
            raise SystemExit("Missing Wi-Fi configuration")
        value = json.loads(match[1]).encode("utf8")
        if not 1 <= len(value) <= limit:
            raise SystemExit("Invalid Wi-Fi configuration")
        return value

    private = output / "private"
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    keyfile = private / "node.key"
    if not keyfile.exists():
        with keyfile.open("xb") as stream:
            stream.write(secrets.token_bytes(32))
    key = keyfile.read_bytes()
    if len(key) != 32:
        raise SystemExit("Invalid node key")
    header = ("#define PFI_SSID " + c_bytes(credential("SSID", 32)) +
              "\n#define PFI_PASSWORD " + c_bytes(credential("PASSWORD", 64)) +
              "\n#define PFI_KEY " + c_bytes(key) + "\n")
    (private / "local.h").write_text(header, encoding="ascii")
    # No example credentials are needed in sdkconfig for this project.
    config = re.sub(r"^CONFIG_EXAMPLE_.*\n", "", config, flags=re.M)
    (output / "sdkconfig").write_text(config, encoding="utf8")
    print("Local build inputs ready. Keep the whole output directory private.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("router", type=Path)
    parser.add_argument("output", type=Path)
    opts = parser.parse_args()
    prepare(opts.router, opts.output)
