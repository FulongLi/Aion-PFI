# Experiment 001 — Single-link Wi-Fi CSI movement sensing

**Date:** 16 December 2026. **Status:** observational proof of concept, not a calibrated detector.

## Hardware and software

- ESP32-S3-WROOM-1-N16R8 with onboard 2.4 GHz antenna and USB-C.
- CH343 USB serial device at COM3 on Windows.
- Household Wi-Fi router, 2.4 GHz.
- ESP-IDF v5.4.5; upstream `esp-csi/examples/get-started/csi_recv_router`.
- Python 3.11, NumPy, Matplotlib and pyserial.

## Initial observations

- Serial output began with `CSI_DATA,` and contained a bracketed array of 128 signed values.
- The dashboard treated this as 64 interleaved real/imaginary sample pairs.
- One screenshot displayed RSSI around -53 dBm and 10.5 received packets/s.
- During informal hand/body movement tests the rolling magnitude variability rose, then settled during stillness.

These observations do **not** yet establish false-positive rate, detection accuracy, human-specific sensing or spatial localisation. No reproducible labelled dataset has been collected.

## Reproduction

1. Use [Espressif ESP-CSI](https://github.com/espressif/esp-csi) `csi_recv_router` with target `esp32s3`.
2. Set SSID and password only in your local `idf.py menuconfig`; do not publish the resulting `sdkconfig`.
3. Flash and check output using `idf.py -p COM3 flash monitor`; exit with Ctrl+].
4. Install dependencies from `requirements.txt` using GUI-capable Python. Run `python experiments/exp001_wifi_csi_motion/aion_csi.py --port COM3 --baud 921600` for the [build verified in Experiment 002](experiment-002.md).
5. Keep transmitter and receiver fixed; perform repeated, labelled still/move/still intervals.

## Processing details

For each usable CSI line the Python prototype takes 128 signed I/Q values, computes `hypot(I,Q)`, and displays amplitude by complex sample index and time (recent packets). It computes the mean standard deviation across sample magnitudes over the most recent 20 received packets. This is an **uncalibrated wireless-channel variability indicator**, not a probability of human motion.

Some sample indices correspond to null/guard/DC subcarriers and are not removed in V0.1. The ESP-CSI CSV field layout should be revalidated against the exact upstream firmware revision.

## Known limitations

- Sample rate shown is a running average, not instantaneous.
- No subcarrier validity mask, RSSI normalisation or environmental calibration.
- Other sources of RF and environmental motion can influence the metric.
- One Wi-Fi link cannot uniquely determine a person's location or silhouette.
- Raw packets/captures may contain sensitive metadata; do not publish without review.

## Next research steps

Labelled baseline and movement trials, instrumented recording, validated filtering, multi-node experimental geometry, live data interface to Aion Presence, inverse-model observability analysis.
