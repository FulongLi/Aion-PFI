# V0.2 engine and interfaces

## Signal path

`pfi.csi` validates one firmware layout. It emits an anonymous packet with a sequence number, RSSI, the invalid-word flag and 51 magnitudes. The selected LLTF bins are listed in [Experiment 002](experiment-002.md). Raw serial lines, MAC addresses, Wi-Fi configuration, network channel and IP information are excluded from the output. Invalid CSI rows count as rejected. Non-CSI console output is ignored. Sequence gaps count missing IDs between accepted packets, so a rejected packet can also contribute to a gap.

`pfi.detector` keeps independent state per link. For each accepted packet it divides the magnitude vector by its RMS to attenuate common gain changes. This can also suppress real changes affecting all bins equally. The dashboard bars and waterfall retain the original selected magnitudes in device units.

1. In the most recent 2.4 seconds (at most 512 packets), compute the 80th minus 20th percentile for each normalised bin. The median of these 51 spreads is **variation**. Require five packets spanning at least 0.55 seconds. Short windows report no score.
2. Collect at least 20 valid spreads over the initial calibration period. Estimate the centre by the median and dispersion by 1.4826 times the median absolute deviation. If either this dispersion or the interquartile range divided by 1.349 exceeds the larger of 0.01 and 18% of the centre, wait for quieter data. Recheck a rolling calibration period, retaining at least 20 values. These stability limits are provisional. A consistently disturbed link can still pass. Once stable, set the scale to the larger of 0.005 and the median-based dispersion.
3. Score each subsequent spread as (variation − centre) / scale. **Score is dimensionless** and can be negative. It has no probability interpretation.
4. Enter disturbed after a score at or above 5 for 0.25 s. Exit only after a score at or below 2 for 0.8 s. Dwell is evaluated at sample times. The thresholds are engineering defaults. Correlated packets within a burst provide limited independent evidence.
5. Drift the centre toward in-band quiet observations with a 60 s time constant. Freeze it during disturbance and keep the scale fixed until recalibration. Missing data for 3 seconds, a sequence rollback, disconnect or manual reset invalidates calibration and aborts any trial. Silence never generates a motion-end observation.

Run `python -m pfi --help` for options. Use `--enter`, `--leave`, `--attack`, `--release` and `--calibration` to adjust the above values. Durations are seconds. Use `--seconds 90` for a bounded run. The dashboard can recalibrate without restarting the process. If the port is busy the monitor retries every three seconds. For no valid CSI, check the selected console baud, target, LLTF flags and bandwidth.

## Stream and storage

`pfi.server` binds HTTP and WebSocket on 127.0.0.1 only. The page is self-contained. The host must match the numeric loopback address and configured port. WebSocket clients can use the same HTTP origin or omit Origin for read-only native consumption. Local programs can access measurements. Loopback is not authentication. Do not forward this endpoint.

Connect to `ws://127.0.0.1:8765/ws`. Each text frame contains a JSON object. Clients receive the latest snapshot immediately, then new frames. A bounded queue drops older frames for slow consumers. Check the sequence and state as well as events. A reconnect may redeliver an event. Use the local capture for full analysis.

| Fields | Meaning |
| --- | --- |
| version, node, modality, utc | Schema 2, anonymous label, wifi_csi, host UTC ISO 8601 time |
| type, state, event | status with reset, or measurement with null, calibrated, motion_start or motion_end |
| packets, rejected, missing, hz | Session counters and recent receipt rate over up to six seconds |
| sequence, rssi, first_invalid | Firmware sequence, dBm, invalid first word flag |
| bins, amplitude | Parallel signed LLTF indices and measured magnitudes |
| variation, baseline, scale, score, progress | Processing outputs and calibration fraction. Unavailable values are null |
| config, trial | Detector parameters and optional guided prompts or results |
| presence, accepted, recording | Companion status, cumulative acknowledged cues and local recording flag |

Measurement states are calibrating, unstable, insufficient, quiet and disturbed. During unstable calibration the trial waits for a stable baseline. Status states include waiting, no_valid_csi, port_unavailable, stale and restarted. A same-origin client may send the literal text `trial` or `calibrate`. Both restart calibration for all clients. Only the first starts prompts. Commands are ignored from clients without an Origin header.

```python
import json
from websockets.sync.client import connect

with connect("ws://127.0.0.1:8765/ws") as stream:
    for message in stream:
        row = json.loads(message)
        print(row["utc"], row["state"], row.get("score"), row["event"])
```

`--record` creates an exclusive UTC-named JSONL file under `captures/` relative to the working directory. Each line follows the same schema as the stream. Host monotonic time drives the detector and trial timer. Host UTC is for analysis and is not synchronised across devices. Keep captures private because even sanitised CSI can reveal activity patterns. Use an anonymous `--node` value.

## Aion Presence

The installed 0.29.0 plugin launches a Node MCP server. Its local hub owns a shared snapshot, streams changes to the companion over server-sent events and routes expressions to the existing particle body. The sphere triggers its acknowledging motion, eyes receive an attentive expression and the figure receives a surprise gesture.

With `--presence`, `pfi.presence` uses the companion's version-specific loopback HTTP interface. It reads the local hub descriptor and token, checks the hub identity and viewer count, and skips cues during a presentation. It sends one short express command on a rising edge. The bridge runs separately from acquisition and does not transmit measurements to the plugin. Acknowledgment records command acceptance only. It cannot establish that a frame was visible. The dashboard particle graphic is an independent state indicator.

Open the companion first. If necessary set `AION_PRESENCE_HOME` to its **data directory**, never the token. Discovery also honours PLUGIN_DATA and CLAUDE_PLUGIN_DATA, then checks for one unambiguous Codex plugin hub, with ~/.aion-presence as fallback. A missing or changed hub leaves sensing available. No installed plugin files are changed. The bridge does not activate audio or change persistent appearance. The companion's optional listening features are independent of CSI and can remain off.

## Extension boundaries

Run separate processes with unique serial ports, `--node` labels and `--http` ports for isolated links. Only enable the bridge on one process while testing. A future aggregator needs clock alignment, per-link quality and independent ground truth. A new physical modality should supply its own measurement adapter and inference logic while retaining the common timestamp, modality, node and event envelope. V0.2 does not implement fusion or inverse reconstruction.
