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

## Live runs and revisions

All counts below came from the physical COM3 link. No test fixtures entered the acquisition path. Acknowledgments refer to the installed 0.29.0 companion with a connected viewer. The participant reported moving and seeing the sphere respond during informal testing. No claim is made about the cause or visibility of each individual event.

| Run | Accepted | Rejected | Missing sequence IDs | Starts / ends | Presence acknowledgments |
| --- | ---: | ---: | ---: | ---: | ---: |
| A · initial reader, 420 s | 4,435 | 8 | 28 | 6 / 6 | 6 |
| B · buffered reader, 135 s | 1,429 | 0 | 0 | 0 / 0 | 0 |
| C · stability check, 160 s | 1,699 | 0 | 0 | 5 / 5 | 5 |
| D · repeat, 120 s | 1,273 | 0 | 0 | 6 / 5 | 6 |

Run A averaged 10.58 Hz over the first-to-last accepted packet interval. Six rising edges and six recoveries were recorded during unlabelled activity. The first baseline was 0.1063 with a scale of 0.0077. The dashboard showed real traces and a connected companion. An attempted guided trial in A was cancelled immediately by a stale timer. That led to a reset of the timeout clock at trial start and a regression test.

Run B used bulk serial reads with partial-line buffering. Its loss counters were lower, but the runs were different durations and the cause of the earlier gaps is unknown. The seven prompts completed. All scored packets were classified quiet, including 68, 67 and 68 packets under the three move prompts. The trial calibration centre was 0.1600 and scale 0.0451, giving an initial entry threshold of about 0.3855. The first still prompt then showed much lower variation. This suggested a changing calibration environment. The revised detector waits for a stable spread before accepting a baseline. The stability limit was chosen after reviewing these data and needs independent evaluation.

### Run C · revised calibration

This guided sequence began with a baseline of 0.09864 and a scale of 0.00574. Each row below excludes the first two seconds after a prompt. Variation is dimensionless. The final column counts packets in the inferred disturbed state over packets with a score.

| Interval | Prompt | Median variation | Median score | Disturbed / scored |
| ---: | --- | ---: | ---: | ---: |
| 1 | Still | 0.0945 | −0.71 | 0 / 68 |
| 2 | Move | 0.1556 | 9.98 | 56 / 69 |
| 3 | Still | 0.1923 | 16.37 | 68 / 68 |
| 4 | Move | 0.1748 | 13.33 | 67 / 67 |
| 5 | Still | 0.0835 | −2.58 | 25 / 58 |
| 6 | Move | 0.1554 | 9.94 | 57 / 68 |
| 7 | Still | 0.0820 | −2.84 | 24 / 59 |

The live classifier was disturbed on 180/204 scored packets during move prompts (88.2%) and 117/253 during still prompts (46.2%). Only intervals 2 and 6 produced new rising edges. The first event continued through intervals 3 and 4 and ended in interval 5. The second ended in interval 7. The companion acknowledged both onsets. Additional activity after the trial is excluded from the interval table. The target of three distinct responses separated by recovery was **not met**.

The participant reported movement during some still prompts. The timing of these deviations was not logged. The prompt schedule alone does not verify physical behaviour. These fractions cannot be converted into sensitivity, specificity or false-positive rates. The session table includes all 160 seconds, including three additional events outside the prompted intervals.

### Run D · repeat with unchanged thresholds

The participant confirmed following all seven prompts and seeing three separate responses from the sphere. The sensor recorded a new onset during each move prompt, followed by a return to quiet during each subsequent still prompt. The companion acknowledged all three commands. This meets the visual demonstration criterion for this run on this link.

Run D averaged 10.64 Hz. The full session also included three additional onsets outside the seven prompts, one before recalibration and two after the trial. The session-level counts therefore differ from the controlled sequence. No physical labels were assigned to these extra events.

The trial used a fresh baseline of 0.09552 and a scale of 0.00538 with the same 5/2 hysteresis and 0.25/0.8 s dwell as C. The initial still interval had 0/59 scored packets disturbed. The remaining six intervals are paired below. Times are approximate offsets from scheduled prompt boundaries using host receipt timestamps. They include burst timing, human reaction time and detector history. They do not measure the delay from actual physical movement or the delay to a rendered frame.

| Cycle | Move, disturbed / scored | Onset after move cue | Still, disturbed / scored | Quiet after stop cue |
| --- | ---: | ---: | ---: | ---: |
| 1 | 68 / 68 | 2.33 s | 31 / 63 | 5.19 s |
| 2 | 68 / 68 | 2.50 s | 12 / 57 | 3.93 s |
| 3 | 67 / 67 | 2.46 s | 14 / 60 | 4.08 s |

The first two seconds of each prompt were excluded from packet fractions, as in C. The detector was still active for part of every recovery, leaving 57/239 scored packets disturbed across still intervals and 203/203 across move intervals. The three distinct cycles provide more useful evidence than treating these correlated packets as independent trials. The repeat also verified a concurrent native WebSocket subscriber receiving 20 distinct CSI sequence numbers.

## Interpretation

The dashboard particle graphic encodes the detector state. The separate Presence sphere can briefly gather on a rising edge. Neither graphic depicts a measured object. A single wireless link cannot attribute a disturbance to a particular person or distinguish all environmental causes. No human localisation, silhouette, calibrated sensitivity or false-positive rate has been demonstrated.
