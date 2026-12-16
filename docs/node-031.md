# V0.3.1 · One ESP32-S3 on external USB power

This is a single-node experiment. The PC requests fresh CSI over a private Wi-Fi LAN. Once paired, neither serial data nor a USB connection to the PC is required. Keep the board on a stable USB supply. No cloud, Internet port forwarding or firewall changes are part of this setup.

## Build and pair

Use the tested V0.2 router project with ESP-IDF 5.4.5, ESP32-S3, UART0 at 921600, 20 MHz LLTF and the installed esp_csi_gain_ctrl 0.1.5. Use an activated IDF PowerShell and Python 3.11+. Keep the build directory outside the checkout. Its generated header, ELF, app image, pairing key and address are private. The original firmware image can also contain Wi-Fi credentials.

Before flashing, verify the actual device target and partition table. Save and check an app-partition backup. The commands below assume the tested single factory app at 0x10000 of size 0x100000. **Do not use these offsets for a different layout.** Never overwrite the V0.2 backup with a later firmware read.

```powershell
# Set $router to the working csi_recv_router example and $work to a new private directory.
python -m pip install -r requirements-v031.txt
$env:PFI_GAIN_COMPONENT = "$router/managed_components/espressif__esp_csi_gain_ctrl"
$env:IDF_COMPONENT_MANAGER = "0"
$env:IDF_TARGET = "esp32s3"
$build = "$work/build"
python firmware/node031/prepare.py $router $build
idf.py -C firmware/node031 -B $build -D "SDKCONFIG=$build/sdkconfig" build
# Only on the verified S3 with a compatible V0.2 bootloader and partition table.
python -m esptool --chip esp32s3 --port COM3 --baud 921600 write_flash 0x10000 "$build/aion_node031.bin"
python -m pfi --wireless "$build/private" --pair --compare --seconds 35
```

The pairing step reads an encrypted address over UART and writes node.addr alongside node.key. Back up both files privately before cleaning a build. A fresh key requires matching firmware. Use a separate key for each board. The PC and node must be able to reach each other on the LAN. If DHCP changes the node address, connect USB temporarily and repeat pairing with the same key. A router-side address reservation can avoid this step.

## Wireless operation

Disconnect the board from the PC, supply external USB power and run from the checkout.

```powershell
python -m pfi --wireless "$build/private" --record
```

Open [the local dashboard](http://127.0.0.1:8765/). The header shows UDP and 0.3.1. Keep the board still during calibration. The existing optional `--presence`, `--seconds`, `--node`, detector settings, capture format and [loopback WebSocket](engine.md) remain available. Stop with Ctrl+C. Only `--pair` and `--compare` use serial in wireless mode. Omit `--record` for live-only operation.

## Transport

- The PC sends a 32-byte authenticated poll to UDP port 49331 at a target of 15 Hz, adjustable with `--poll-hz 1..30`. Only one request is outstanding. A 200 ms timeout, host scheduling and Wi-Fi latency can reduce the effective rate. No polls means no CSI uplink.
- Each poll carries PFQ1, a fresh 12-byte challenge and a 16-byte truncated HMAC-SHA256 over the header. The board uses a single-slot queue for the latest supported AP sample. It discards older queued observations and samples older than 150 ms. An observation may come from another packet from the same AP. The protocol makes no claim of a one-to-one association between the received poll frame and its CSI.
- The Wi-Fi callback copies a bounded sample. A separate task applies the V0.2 gain correction and returns 310 bytes. The first 16 bytes (PFR1 plus the echoed challenge) are authenticated as additional data. The next 12 bytes contain a random 8-byte boot value and a little-endian response sequence. AES-256-GCM protects the 266-byte payload with a 16-byte tag. Payload layout is little-endian `<IIbB128h` for response sequence, device receive timestamp in microseconds, RSSI, invalid-word flag and 128 gain-adjusted signed components. Device time wraps at 32 bits. The PC uses the same 51 LLTF bins as V0.2.
- The paired receiver checks each challenge, tag, sequence and sample. It resets the detector when a new boot value appears. Replayed requests could elicit encrypted replies, so use a trusted LAN. Device and local key storage must remain private. There is no remote configuration interface.
- UART diagnostics carry sequence and CRC32 of the same plaintext sample. `--compare` cross-checks them against decrypted UDP bytes. The detector always uses UDP in this mode. A match verifies transport integrity against the local diagnostic, not an independent CSI measurement.
- WebSocket and JSONL rows add transport, firmware, device_us, polls, reboots and rtt_ms. Counts of missing response sequence IDs do not include polls with no response or CSI dropped before transmission. Keep captures local.

## Return to V0.2

The board has one factory app slot. To revert, reconnect USB, stop the receiver, verify the saved image against its original SHA-256 and flash the saved app partition at its original offset. Do not erase flash. Use `python -m pfi --port COM3 --baud 921600` with the original firmware. The serial path remains the default and does not require the wireless dependencies.

## Experiment 003A · hardware results, 16 December 2026

One ESP32-S3, ESP-IDF 5.4.5, 20 MHz LLTF, one Windows receiver. V0.2 was verified live before the change. Its factory app partition was read back and the active image matched the local build byte for byte. Only the app slot was written. The 748,016-byte V0.3.1 image passed flash verification. The saved V0.2 backup was hash-checked, without reflashing it.

1. USB attached, 35 seconds. The node returned 483 measurements over Wi-Fi across 484 polls. All 483 decrypted samples matched the corresponding serial CRC and sequence. Each device receive timestamp was distinct.
2. Wireless-only receiver, 240 seconds including the power change. Before disconnecting USB there were 1,139 replies. The PC observed COM3 disappear, a gap in data and a new boot with sequence zero. The operator confirmed moving the board to independent USB power. The receiver did not open serial and recovered automatically. COM3 remained absent.
3. During the independent-power segment, 1,746 unique device timestamps and continuous sequences 0 through 1,745 arrived over 135.623 seconds, or 12.87 Hz. There were 1,747 polls between the first and last accepted samples, one unanswered. No malformed samples or missing response IDs were observed. Median host poll-to-reply time was 3.32 ms and the 95th percentile was 6.98 ms. A WebSocket client received 30 distinct wireless measurements with 51 bins each.
4. The entire 240-second run had 2,962 polls and 2,885 accepted responses. Of the 77 unanswered polls, 76 occurred across the power transition and one during external power. The detector waited for stable calibration, then registered two disturbances followed by returns to quiet during external power. There were no controlled movement labels or Presence cues in this test.
5. Restarting only the PC receiver with the board still on external power produced 129 replies from 129 polls in 10 seconds. The receiver was stopped after testing.

This verifies single-node transport on this LAN. The active probes, disabled Wi-Fi power saving and latest-sample selection differ from the original router-ping firmware. The tests do not establish equivalent sensing sensitivity, a multi-node rate or long-term reliability. No raw captures, keys, addresses or credentials are included here.
