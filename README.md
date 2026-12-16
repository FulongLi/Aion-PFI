# Aion Physical Field Intelligence (PFI)

**Beyond Human Senses.**

Open-source experiments in physical-field sensing for digital intelligence. Our first experiment uses ESP32-S3 Wi-Fi channel-state information (CSI) to visualise changes in the wireless environment.

## Experiment 001 — Wi-Fi CSI motion prototype

**Observed on 16 December 2026:** ESP32-S3-WROOM-1-N16R8, CH343 USB serial (COM3), ESP-IDF v5.4.5 and Espressif `esp-csi/examples/get-started/csi_recv_router`. The initial Python dashboard received real CSI data, displayed a 64-complex-sample magnitude waterfall, RSSI (~-53 dBm in a screenshot), average packet rate (~10.5 Hz in one screenshot) and a rolling motion-variation metric. During informal testing, the metric increased when the experimenter moved and decreased during stillness. **This is preliminary, not calibrated person detection or imaging.**

## Reproduce

1. Flash the upstream [Espressif ESP-CSI](https://github.com/espressif/esp-csi) `csi_recv_router` example with `idf.py set-target esp32s3`, after configuring a 2.4 GHz Wi-Fi network using local `idf.py menuconfig`.
2. Confirm `CSI_DATA,` output using `idf.py -p COM3 flash monitor`; exit monitor with `Ctrl+]` before opening the serial port from Python.
3. Install a GUI-capable Python environment and `pip install -r requirements.txt`.
4. Run `python experiments/exp001_wifi_csi_motion/aion_csi.py --port COM3 --baud 115200`. Adjust baud if the firmware uses a different console setting.

**Privacy:** Never commit `sdkconfig`, Wi-Fi passwords, MAC-address-bearing raw logs, or local CSI captures. The .gitignore excludes common sensitive paths.

## Limitations and roadmap

CSI is a complex channel response rather than an image of the room. A rising variability metric can be caused by many sources; it is not proof of human presence. The next steps are labelled trials, adaptive baseline calibration, robust subcarrier selection, multi-link sensing and an Aion Presence data interface. Spatial reconstruction is a research objective, not a current capability.

Initial implementation reconstructed from the code shared during the development discussion; local edits on the user's Windows computer have not been directly accessed. Upstream ESP-CSI firmware is referenced, not vendored. Licence selection remains open.
