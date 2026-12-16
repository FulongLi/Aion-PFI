# V0.3.3 · Align four links and compare two movement zones

This host-side experiment reuses the [four-node pairing](network-032.md) and V0.3.1 firmware. Keep the access point, boards and surroundings fixed. Stop other pollers. Use Python 3.11+ with `requirements-v031.txt` installed. Run from the checkout. Both modes save local measurements in a new ignored `captures/spatial-<UTC>/` directory. Keep this folder private.

```powershell
python -m pfi.spatial --nodes <private-root> --timing-only 60
python -m pfi.spatial --nodes <private-root>
```

Run the commands separately. For the second one open [the local prompt screen](http://127.0.0.1:8767/). Choose two distinct spots A and B with a clear view. Start when ready and keep the page visible. The server waits up to ten minutes and requires fresh data on all four links. Ctrl+C interrupts a run. The trial clock continues through any browser disconnection. Record missed cues, timing problems and disturbances separately before interpreting any comparison.

## Timing model

The wireless receiver records high-resolution host receipt microseconds from one shared performance counter origin. UTC remains for reference. Each radio supplies its own unsigned 32-bit CSI timestamp. The firmware may return an earlier AP sample. The poll midpoint is an approximate reference with unknown bias from sample age and asymmetric network delays.

* Extend increasing timestamps through wrap. Reject repeated or backward observations. Discard the offset history after reboot or a receipt gap of at least three seconds.
* Use the previous 12 seconds of accepted midpoint minus device offsets. Wait for 12 observations. Ignore RTT above 40 ms and offsets more than 12 ms from the rolling median. Estimate sample time from the unwrapped timestamp plus that median, capped at receipt. The absolute midpoint residual measures agreement with this proxy. No shared reference clock was measured.
* Offline, after initial warmup, assign each observation once to the closest 100 ms grid point within 45 ms. Keep the closest per link. Require all four observations and estimated span at most 40 ms. Missing and wide frames remain identifiable in `aligned.jsonl`. There is no interpolation. The span statistics include wide complete frames. Link statistics cover the whole file including waiting, whereas the trial grid covers only the timed cues.

## Two-zone protocol

The order is AB, BA, BA, AB. Allow 12 s for the first transfer, then 8 s on each subsequent visit. Remain in place if the same zone repeats. Stand still for 7 s, then march in place and swing arms for 8 s facing the screen at a consistent pace. Total duration is 188 seconds. The displayed zone is a cue. Check adherence separately with the participant.

Use the existing per-link rolling variation (2.4 s history), independent of the detector's motion state. Discard transfers, the first 3 s and final 0.5 s of each still and movement interval. Require at least 75% coverage in each retained interval. One visit supplies four median variation values for each condition. Compute log((move + 0.005) / (still + 0.005)) on each link and subtract the four-link mean. This removes common log changes in overall intensity.

Use only complete pairs and require at least three. Hold out both visits in one pair, form the mean feature vector for each zone from the other pairs, then choose the nearest Euclidean centroid for each held-out visit. Ties count as misses. Repeat for every pair. The comparison target is the prompt. Adjacent frames are correlated and never counted as independent trials. This small within-session comparison cannot establish generalisation, absolute position or body shape.

The command writes `summary.json`, and for completed zone runs also `review.html`. To annotate a run, add a UTF-8 `operator.txt` file in the recording directory. Recompute with `python -m pfi.spatial_report <run-folder>`. This replaces derived outputs only. The note is included in both summaries and never silently changes labels or removes visits. Raw logs, the cue schedule and completion marker stay untouched. Incomplete runs have no completion marker and should be repeated.

## Experiment 003C · 16 December 2026

A 60 s hardware timing run with four distributed boards returned 3,253 authenticated observations (811, 814, 814, 814). After 2 s warmup there were 580 grid points, 578 complete and 566 within the span limit (97.6% of all points). Estimated complete-frame spans had median 1.461 ms, P95 2.918 ms and maximum 80.804 ms. Per-link absolute midpoint residuals at P95 were 2.181, 2.148, 2.470 and 2.134 ms. These are software timing diagnostics. No hardware synchronisation accuracy is inferred.

### First two-zone session

The 188 s prompt interval contained 10,766 wireless measurements (2,701, 2,693, 2,678 and 2,694). There were no observed sequence gaps, rejected replies or node reboots. Of 1,879 grid points, 1,873 had all four links and 1,809 passed the span limit (96.3%). No sample was reused. Estimated median, P95 and maximum complete-frame spans were 0.786, 30.342 and 78.302 ms. The tail varied considerably between runs.

| Visit | Cue | Held-out prediction | N3 movement minus still median variation |
| ---: | :---: | :---: | ---: |
| 1 | A | A | +0.01152 |
| 2 | B | B | +0.10698 |
| 3 | B | A | −0.06069 |
| 4 | A | A | +0.01540 |
| 5 | B | B | +0.10002 |
| 6 | A | A | +0.02313 |
| 7 | A | A | +0.01202 |
| 8 | B | B | +0.12044 |

All visits met coverage requirements. Seven of eight predictions agreed with the prompts. The participant independently flagged visit 3 as affected by timing or interference. Retain it in the primary analysis. The N3 contrast was selected for illustration after review. The classifier used all four links throughout.

Optional sensitivity analysis uses an operator-supplied JSON array of affected visit numbers in `affected.json`. With `[3]`, the analysis omits the entire second pair (visits 3 and 4) from both training and evaluation and recomputes all folds. This gave 6/6 prompt agreements. It is a post-hoc comparison on the same session. Neither figure measures validated localisation accuracy. Next, freeze the features and decision rule and test on a separate session with new cue order and independently recorded adherence.
