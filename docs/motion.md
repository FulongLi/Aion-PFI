# Live CSI disturbance response

Start with the [wireless setup](network-032.md), stop other pollers and open Aion Presence as a sphere. The default selects all four paired CSI slots. For the original two-node setup or when N3 and N4 run FTM, append `--links 1 2`. Check the ready count before testing. Missing pairing files leave a slot out of the live view.

```powershell
python -m pfi.motion --nodes <private-root> --presence
```

Open [the local monitor](http://127.0.0.1:8769/) and allow about 12 s of quiet calibration per link. Use Ctrl+C to stop. Only select CSI boards. Use `--seconds 120` for a bounded run, `--record` to save approximately 10 snapshots/s under ignored `captures/`, or omit `--presence` for dashboard only. The loopback WebSocket at `/ws` is read-only. The chart freeze affects only the displayed history. Recording is independent of the chart. Treat captures as private.

## Measurements and inference

Each link uses the [existing detector](engine.md) with independent baselines. Set `--enter` and `--leave` to tune detection. Missing readings older than 600 ms are excluded. The aggregate starts when any calibrated link is disturbed, stays active while at least one remains disturbed and records an interruption if its last active source disappears. This rule favours sensitivity and can respond to interference or other people. A quiet indication applies only to ready links. Detection duration includes variation window and hysteresis effects.

The chart maps each standardised score z to 1 − exp(−max(0, z−1)/7). The custom particle view is a visual encoding. Radius follows the strongest active link. Latitude bands vary according to 51 subcarrier spreads, with smoothing for display. Rotation is decorative. Neither the bands nor their angles correspond to room positions. The channel magnitudes contain no pixel coordinates. The display cannot identify an object, infer its dimensions or recover its outline.

An optional local bridge reuses the existing Aion Presence expression command. Stronger sustained signals shorten intervals between acknowledgments from about 2.6 s toward 1.2 s. The installed sphere controls its own brief animation. The detailed sphere and history are rendered separately in the browser. The bridge does not send CSI or change microphone settings. Accepted commands are not a count of movements.

## Red disturbance indicator · 17 December 2026

With `--presence`, the original companion changes its base colour to bright red (#ff2020) while at least one fresh, calibrated link is in the disturbed state. Quiet, loss of the last active link, an intervening presentation, viewer disconnection and graceful shutdown request the saved base colour back. Accent is untouched. A manual change during an alert takes precedence. The dashboard independently colours its own particle view by detector state. WebSocket `red` and `red_count` reflect the last observed companion indicator and accepted changes to red. The detector's rolling window and release dwell can keep the colour visible briefly after physical motion stops.

Presence persists colours. The monitor keeps just the original colour name and hex in ignored `captures/motion-base.json` even when measurement recording is off. If forcibly stopped while red, reconnect Presence and restart the monitor from the same directory. It checks for its own named red before recovery. Run one monitor per companion. Use Ctrl+C for a normal stop.

With N1 and N2 and one connected viewer, an independent read of the local Presence state confirmed silver (#a8bed1), then red during an N2 disturbance, then the original silver after release. The participant separately confirmed the visible change while moving and the return to silver after stopping. This checks the display path. It does not establish which object caused any given change.

## Hardware observation · 16 December 2026

The initial 20 s check received 261 and 260 replies on N1 and N2. During a subsequent live run, an initial 4.38 s event occurred before both baselines were ready. Following the request for two movement and rest cycles there were two further detection intervals of 13.53 and 4.44 s. The participant reported doing both and seeing both rises and returns. Twelve cues were accepted during these two intervals. The participant did not supply exact movement timestamps. This is an end-to-end response check, with no false alarm rate, localisation or silhouette evaluation.

## What a shape experiment would require

Start with a known moving target at a fixed distance, such as two panels of different widths and the same material moved along the same guide. Vary speed and location independently. Hold out entire passes, including a new position, and compare with an empty guide. A successful classifier only indicates width-related information. For actual contour validation, independently measure the target boundary over time, predict a mask in a calibrated plane and report overlap and boundary error on unseen shapes. A template selected by movement alone cannot pass as a measured contour.

Relevant comparisons include [Person-in-WiFi](https://openaccess.thecvf.com/content_ICCV_2019/papers/Wang_Person-in-WiFi_Fine-Grained_Person_Perception_Using_WiFi_ICCV_2019_paper.pdf), which trained with image-based supervision, and [RF-Capture](https://people.csail.mit.edu/hongzi/content/publications/RFcapture-TOG.pdf), which used a dedicated antenna array and frequency sweeps for coarse human structure.
