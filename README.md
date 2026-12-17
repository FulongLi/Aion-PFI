# Aion Physical Field Intelligence (PFI)

**Beyond Human Senses.**

Open-source experiments in physical-field sensing for digital intelligence. Our first experiment uses ESP32-S3 Wi-Fi channel-state information (CSI) to visualise changes in the wireless environment.

## Live CSI motion and red particle alerts

Run `python -m pfi.motion --nodes <private-root> --presence` with paired CSI nodes and an open Aion Presence companion. A disturbance on any ready link turns the sphere red. See the [setup, recovery and two-node hardware observations](docs/motion.md).

## V0.3.5 · Two-node Wi-Fi FTM bench experiment

See [firmware roles, recovery and ranging observations](docs/ftm-035.md). This mode temporarily replaces the CSI application on two ESP32-S3 boards. The measured SDK distance estimates are uncalibrated.

## V0.3.4 · Independent A/B follow-up

Use a completed pilot to freeze the classifier before collecting a separate randomized session. See the [blind prediction protocol](docs/blind-034.md) for collection, prediction and scoring.

## V0.3.3 · Multi-node timing and two-zone experiment

Use `python -m pfi.spatial --nodes <private-root>` with four paired receivers. See the [timing model, local recording and guided experiment](docs/spatial-033.md). The screen displays experimental prompts. The offline analysis compares link responses across visits.

## V0.3.2 · Local four-node monitor

Use `python -m pfi.network --nodes <private-root>` with up to four separately paired wireless nodes. See the [network setup and measurements](docs/network-032.md). Each link is processed independently.

## V0.3.1 · Wireless node experiment

One ESP32-S3 can run on external USB power and return CSI over encrypted Wi-Fi UDP. See [firmware, pairing and hardware results](docs/node-031.md). Use `requirements-v031.txt` for the wireless receiver. The default serial workflow remains available for V0.2 boards.

## V0.2 · Live field monitor

The single-link engine reads real CSI, calibrates against a quiet interval, estimates channel disturbance and optionally signals an open Aion Presence companion. It runs without a camera, microphone, wearable or cloud service. The dashboard separates measured amplitudes from inferred disturbance. No identity, location or body shape is inferred.

Use Python 3.11+ from the repository root. Close any serial monitor or V0.1 plot using the same port. With the tested ESP32-S3 firmware already running, run the following commands.

```powershell
python -m pip install -r requirements-v02.txt
python -m pfi --port COM3 --baud 921600 --record --presence
```

Open the [local dashboard](http://127.0.0.1:8765/). Stay still for at least 12 seconds, then select **Start guided trial** for a fresh calibration and three movement intervals. Use Ctrl+C to stop. Both flags are optional. Omit `--record` to avoid creating a capture. Open Aion Presence before launching with `--presence` to enable the separate particle response. The dashboard works on its own.

- [Experiment 002, firmware validation and results](docs/experiment-002.md)
- [Processing, WebSocket contract and integration](docs/engine.md)
- [Original V0.1 experiment](docs/experiment-001.md)

Run the offline tests with `python -m unittest discover -s tests -v`. Inspect a local recording with `python -m pfi.report captures/<timestamp>.jsonl`.

## Experiment 001 — Wi-Fi CSI motion prototype

**Observed on 16 December 2026:** ESP32-S3-WROOM-1-N16R8, CH343 USB serial (COM3), ESP-IDF v5.4.5 and Espressif `esp-csi/examples/get-started/csi_recv_router`. The initial Python dashboard received real CSI data, displayed a 64-complex-sample magnitude waterfall, RSSI (~-53 dBm in a screenshot), average packet rate (~10.5 Hz in one screenshot) and a rolling motion-variation metric. During informal testing, the metric increased when the experimenter moved and decreased during stillness. **This is preliminary, not calibrated person detection or imaging.**

### Reproduce V0.1

1. Flash the upstream [Espressif ESP-CSI](https://github.com/espressif/esp-csi) `csi_recv_router` example with `idf.py set-target esp32s3`, after configuring a 2.4 GHz Wi-Fi network using local `idf.py menuconfig`.
2. Confirm `CSI_DATA,` output using `idf.py -p COM3 flash monitor`; exit monitor with `Ctrl+]` before opening the serial port from Python.
3. Install a GUI-capable Python environment and `pip install -r requirements.txt`.
4. Run `python experiments/exp001_wifi_csi_motion/aion_csi.py --port COM3 --baud 921600`. This overrides the archived script's default for the tested build.

**Privacy:** Never commit `sdkconfig`, Wi-Fi passwords, MAC-address-bearing raw logs, or local CSI captures. The .gitignore excludes common sensitive paths.

## Limitations and roadmap

Interference, objects, link changes and movement can all affect CSI. The next steps are replicated labelled trials, cross-room evaluation and time-aligned multi-link sensing. Spatial reconstruction remains a research objective.

The archived Experiment 001 Python file is the original repository version. The separately developed V0.1 plot and the upstream firmware remain outside this repository. Licence selection remains open.
