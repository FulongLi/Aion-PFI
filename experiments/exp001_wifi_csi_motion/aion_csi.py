"""Aion PFI Experiment 001: live ESP-CSI visualisation.

This measures wireless channel variability, NOT human identity, presence or
spatial imaging. Based on the early prototype discussed 16 December 2026.
"""
from __future__ import annotations

import argparse
import csv
import re
import threading
import time
from collections import deque

import matplotlib.pyplot as plt
import numpy as np
import serial
from matplotlib.animation import FuncAnimation


def parse_csi_line(line: str):
    """Decode 64 interleaved I/Q pairs from the observed CSI_DATA format."""
    if not line.startswith("CSI_DATA,"):
        return None
    match = re.search(r"\[([^\]]+)\]", line)
    if not match:
        return None
    try:
        raw = [int(v) for v in match.group(1).split(",")]
        if len(raw) != 128:
            return None
        fields = next(csv.reader([line]))
        rssi = int(fields[3])  # Layout observed in Experiment 001
        array = np.asarray(raw, dtype=np.float64)
        amp = np.hypot(array[::2], array[1::2])
        return amp, rssi
    except (ValueError, IndexError):
        return None


def main():
    p = argparse.ArgumentParser(description="Aion CSI V0.1 visualisation")
    p.add_argument("--port", default="COM3")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--history", type=int, default=200)
    args = p.parse_args()

    if "agg" in plt.get_backend().lower():
        raise SystemExit(
            "Matplotlib is using a non-interactive backend. "
            "Use a GUI-capable Python/Tk installation or install PyQt6 "
            "and set MPLBACKEND=qtagg."
        )

    try:
        device = serial.Serial(args.port, args.baud, timeout=0.4)
    except serial.SerialException as exc:
        raise SystemExit(f"Could not open {args.port}: {exc}; close idf.py monitor.") from exc

    hist = deque(maxlen=args.history)
    changes = deque(maxlen=args.history)
    lock = threading.Lock()
    stop = threading.Event()
    state = {"count": 0, "rssi": None, "last_seen": 0.0}

    def read_loop():
        while not stop.is_set():
            try:
                line = device.readline().decode("utf-8", errors="ignore").strip()
            except serial.SerialException:
                break
            parsed = parse_csi_line(line)
            if parsed is None:
                continue
            amplitude, rssi = parsed
            with lock:
                hist.append(amplitude)
                if len(hist) >= 20:
                    window = np.asarray(list(hist)[-20:])
                    metric = float(np.std(window, axis=0).mean())
                else:
                    metric = 0.0
                changes.append(metric)
                state.update(count=state["count"] + 1,
                             rssi=rssi, last_seen=time.monotonic())

    threading.Thread(target=read_loop, daemon=True).start()
    plt.style.use("dark_background")
    fig, axes = plt.subplots(2, 2, figsize=(14, 8))
    fig.canvas.manager.set_window_title("Aion Sensory Engine V0.1")
    fig.suptitle("AION | Electromagnetic Perception", fontsize=19, color="cyan")
    a1, a2, a3, a4 = axes.flat

    (amplitude_line,) = a1.plot(np.arange(64), np.zeros(64), color="cyan")
    a1.set(title="CSI Amplitude", xlabel="Complex sample index", ylabel="Magnitude")
    a1.set_ylim(0, 30)

    waterfall = a2.imshow(np.zeros((args.history, 64)), aspect="auto",
                          cmap="inferno", vmin=0, vmax=20)
    a2.set(title="Electromagnetic Waterfall",
           xlabel="Complex sample index", ylabel="Recent packets")

    (motion_line,) = a3.plot(np.arange(args.history), np.zeros(args.history), color="lime")
    a3.set(title="Motion Intensity (uncalibrated)",
           xlabel="Recent packets", ylabel="Magnitude variation")
    a3.set_ylim(0, 2)

    a4.axis("off")
    status = a4.text(0.05, 0.92, "", fontsize=12, color="cyan",
                     va="top", family="monospace")
    start = time.monotonic()

    def update(_frame):
        with lock:
            samples = np.asarray(hist)
            motion = np.asarray(changes)
            count = state["count"]
            rssi = state["rssi"]
            last = state["last_seen"]

        if len(samples):
            amplitude_line.set_ydata(samples[-1])
            a1.set_ylim(0, max(30, float(samples[-1].max()) * 1.2))
            padded = np.zeros((args.history, 64))
            padded[-len(samples):] = samples
            waterfall.set_data(padded)
            waterfall.set_clim(0, max(10, float(np.percentile(samples, 98))))
        if len(motion):
            padded_motion = np.zeros(args.history)
            padded_motion[-len(motion):] = motion
            motion_line.set_ydata(padded_motion)
            a3.set_ylim(0, max(2, float(motion.max()) * 1.2))

        age = time.monotonic() - last if last else float("inf")
        status.set_text(
            "AION SENSORY ENGINE\n---------------------\n"
            f"Sensor: ESP32-S3\nPort: {args.port}\n"
            f"Status: {'Receiving' if age < 3 else 'Waiting'}\n"
            f"RSSI: {rssi if rssi is not None else '--'} dBm\n"
            f"Packets: {count}\n"
            f"Average rate: {count / max(time.monotonic() - start, 0.1):.1f} Hz\n"
            "Complex sample pairs: 64\n\nExperiment 001"
        )
        return amplitude_line, waterfall, motion_line, status

    animation = FuncAnimation(fig, update, interval=100, cache_frame_data=False)
    _ = animation
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    try:
        plt.show()
    finally:
        stop.set()
        device.close()


if __name__ == "__main__":
    main()
