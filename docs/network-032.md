# V0.3.2 · Four wireless receivers

This local coordinator talks to up to four individually paired [V0.3.1 nodes](node-031.md). The nodes use separate keys and the same wire protocol. Each link gets its own UDP socket, sequence tracking, reboot handling, calibration, detector and optional JSONL recording. One unresponsive board does not block polling on the other links.

## Preparation

1. Label physical boards N1–N4. Use independent private build directories and keys. Never flash a copy of a paired board's image to its neighbours. Inspect and back up each board before writing any firmware. Follow the [single-node instructions](node-031.md) for the actual partition layout.
2. Put the two private runtime files for each board under a local root outside Git, for example `nodes/node-01/node.key` and `nodes/node-01/node.addr`. Continue with node-02 through node-04. Use the matching key and `python -m pfi --wireless <node-directory> --pair --port <port> --compare --seconds 10` over USB to learn or refresh an address. Keep the other boards on their own supplies.
3. Stop separate receivers polling the same devices. Run the following in the checkout with Python 3.11+.

```powershell
python -m pip install -r requirements-v031.txt
python -m pfi.network --nodes <private-root> --poll-hz 15 --record
```

Open the [network dashboard](http://127.0.0.1:8765/). Stop with Ctrl+C. Omit `--record` for monitoring only or use `--seconds 120` for a timed test. Restart the coordinator after changing pairing files. The receiver refuses duplicate keys and duplicate addresses. Previously paired nodes automatically resume after a power cycle if the LAN address is unchanged.

## How to read a run

- The dashboard shows four fixed slots. Unpaired means the address file is absent. Offline means a paired board has no fresh authenticated measurement. After three seconds of silence its old score is removed. A connected board can still be waiting for quiet calibration.
- Each UDP poll rate is a target. Only the initial requests are staggered. The network uses concurrent tasks and does not synchronise device clocks. Timestamps from different devices cannot be subtracted directly.
- The loopback WebSocket at `ws://127.0.0.1:8765/ws` sends read-only snapshots about five times a second. Each includes paired and online totals, recording status, and four named entries with freshness, transport counters and the latest 51-bin amplitudes and detector measurements where available. Read individual JSONL files for full-rate analysis.
- With recording enabled each run creates `captures/network-<UTC>/node-0N.jsonl` per paired slot. Use `python -m pfi.network_report <run-directory>` to review counts and RTT. Total polls from the console include unanswered final requests. The file report counts polls through each link's last measurement. The longest shared run counts consecutive UTC second buckets containing at least one valid frame from each recorded link. It does not measure clock alignment.
- The coordinator does not combine motion decisions, issue particle cues, localise people or estimate direction. Separate short link tests from room-scale experiments. Record placement and actual activity privately before interpreting variation.

For a local chart, add `--html` to the report command after stopping the run. It creates `network-report.html` in the recording directory without embedding packet payloads. It will not overwrite an existing report.

## Experiment 003B · bench setup, 16 December 2026

N1 retained its V0.3.1 firmware. For each additional board the chip identity was checked, the first 0x110000 bytes backed up locally and a build with its own key verified. These boards had MicroPython in a single factory application starting at 0x10000 with the file system at 0x200000. Only application bytes at 0x10000 were flashed. No bootloader, partition-table or file-system image was written. The backups cover the modified region. No restoration was attempted.

During provisioning the decrypted wireless samples matched serial checksums for 129/129 on N2, 129/129 on N3 and 126/126 on N4. Each short run had one additional poll without a response. A two-node run saw N2 come back online after moving to separate power while N1 continued receiving. In a 55 s three-node run N1/N2/N3 returned 758/756/758 valid samples respectively.

The four-link run used one Windows receiver and the same LAN, with a nominal 15 polls/s per node. The operator confirmed independent supplies for N1–N3. N4 received power from the computer USB port. The network process used no serial connection. A separate verification process held COM6 exclusively without reading serial data while 15 consecutive WebSocket snapshots each showed four online nodes, each with an advancing sequence and 51 amplitude values. This tests Wi-Fi transport with mixed power sources.

### Four-node measurements

The timed 180-second run produced 10,064 valid responses to 10,064 polls. All four receivers calibrated. There were zero observed response sequence gaps, rejected samples or detected reboots. Device timestamps were distinct within each link. Round-trip statistics below use the full recording, not the receiver's rolling buffer.

| Link | Accepted / polls | Mean Hz | Median RTT (ms) | P95 RTT (ms) | Longest receipt gap (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| N1 | 2520 / 2520 | 14.00 | 4.62 | 8.72 | 111 |
| N2 | 2517 / 2517 | 13.98 | 4.98 | 9.20 | 109 |
| N3 | 2511 / 2511 | 13.95 | 7.27 | 11.54 | 110 |
| N4 | 2516 / 2516 | 13.98 | 4.95 | 8.99 | 112 |

The overlap from the latest first frame to the earliest last frame was 179.884 s by host UTC. All four links supplied frames in 181 consecutive UTC second buckets including the two partial boundary seconds. No inference about lost raw Wi-Fi frames follows from the UDP response rate. The board selects the latest sample per poll. This was a short networking test with no labelled movements, clock synchronisation, fusion or spatial accuracy evaluation.
