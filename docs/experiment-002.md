# Experiment 002 · Single-link channel disturbance

**16 December 2026 · ESP32-S3-WROOM-1-N16R8 · CH343 on COM3 · ESP-IDF v5.4.5**

## Firmware and packet checks

The local [csi_recv_router source at 8633d67](https://github.com/espressif/esp-csi/blob/8633d67152db2808f141cc1595970aa9cf406045/examples/get-started/csi_recv_router/main/app_main.c) matched the checked-out version. The generated build header targets ESP32-S3 and sets the UART console to **921600 baud**. The monitor configuration and the original local V0.1 script agree. The repository V0.1 script defaults to 115200 and needs the explicit override. No firmware was flashed during this run.

The receive callback enables LLTF, disables both additional HT fields and enables filtering and LTF merging. The S3 gain compensation path prints signed 16-bit scaled values. The configured ping request frequency is 100 Hz. The actual rate of received CSI must be measured separately.

A seven-second probe at 921600 8N1 yielded **70/70** parseable CSI records with 25 CSV fields, HT signal mode, 20 MHz bandwidth, no secondary channel, reported length 128, 128 signed values and first_word_invalid clear. The final field is a quoted array. Zero-based fields used by V0.2 are as follows.

| Index | Meaning |
| --- | --- |
| 0, 1 | CSI_DATA, sequence |
| 2 | MAC format checked then discarded |
| 3 | RSSI in dBm |
| 5, 7, 17, 21 | Signal mode, bandwidth flag, secondary channel, repeated signal mode |
| 22, 23, 24 | Length, first-word-invalid flag, samples |

Per the [ESP32-S3 IDF 5.4.5 CSI table](https://docs.espressif.com/projects/esp-idf/en/v5.4.5/esp32s3/api-guides/wifi.html#wi-fi-channel-state-information), pairs are imaginary then real. LLTF indices for this layout run 0…31 followed by −32…−1. The 52 occupied legacy bins are ±1…±26, including the training tones at pilot positions. The probe found zero median amplitude at raw indices 0 and 27…37 and positive median amplitude at all 52 occupied positions. This agrees with the legacy training field even though the packet's signal mode is HT.

The hardware invalid-word flag can invalidate both indices 0 and 1. For a stable feature vector V0.2 always omits +1, even when the flag is clear. The **51 selected bins** are raw 38…63 followed by 2…26, displayed as −26…−1 and +2…+26. V0.2 rejects other widths, secondary-channel layouts and lengths. Recheck this mapping before changing firmware or PHY.

## Timing and processing

A separate eight-second check yielded 82 records. Many successive device timestamps were roughly 5 ms apart, followed by gaps around 1,006 ms. The corresponding host timestamps showed the same burst structure. In an early 40-second run, 233 of 430 frames lacked sufficient time coverage with a one-second window. The [detector](engine.md) therefore uses 2.4 seconds. Response latency includes that history, burst timing and hysteresis.

## Controlled trial protocol

1. Record the board and router placement privately, keep both fixed and minimise other activity. Open Aion Presence, keep the particle body visible and leave optional audio off. Close any serial monitor.
2. Start `python -m pfi --record --presence` and open the [dashboard](http://127.0.0.1:8765/). Select **Start guided trial**. Stay still during the new baseline, at least 12 s.
3. Follow seven 8 s intervals, alternating still and move, starting and ending still. Walk the same short path near the link on each move prompt. Avoid touching either device. Note deviations, unrelated movement and whether each particle cue was visible.
4. The trial clock starts with calibration completion. Prompts advance on incoming measurements. The summary excludes the first two seconds of each interval to reduce transition effects. Residual overlap is possible. A gap of three seconds cancels the run. Repeat an interrupted run.
5. Review **disturbed packets / scored packets** for each interval and the median scores in `python -m pfi.report captures/<timestamp>.jsonl`. Check onset and return times in the private capture. Treat empty intervals as missing. Confirm the participant followed the prompts before assigning labels. These packet fractions are correlated observations and cannot establish accuracy.
6. Repeat in a new session and run a still-only control of equal duration. Hold thresholds fixed for comparison. For a repeatable demonstration, document a new visible response in each movement interval and recovery in each following still interval. Report extra triggers, misses and latency.

## Interpretation

The dashboard particle graphic encodes the detector state. The separate Presence sphere can briefly gather on a rising edge. Neither graphic depicts a measured object. A single wireless link cannot attribute a disturbance to a particular person or distinguish all environmental causes. No human localisation, silhouette, calibrated sensitivity or false-positive rate has been demonstrated.
