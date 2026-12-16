# V0.3.4 · Independent A/B session

This follow-up tests a frozen classifier against new wireless measurements from the same room. Use the same four fixed nodes, assignments, A/B spots and movement protocol as the [pilot](spatial-033.md). The participant sees each current cue. The prediction stage gets timing and measurements without the new target labels. This is a classifier-blind experiment with a new recording, conducted on the same equipment. It does not test generalisation to a different room or participant.

## Fixed analysis

1. Before the first new poll, compute the two mean feature vectors using **all eight** covered V0.3.3 visits, including the affected visit 3. Disregard prior fold predictions and the pilot sensitivity analysis. Reject incomplete training sessions. Save the model, its SHA-256 digest and an independently salted commitment to the new schedule. The digests use compact sorted-key JSON encoded as UTF-8.
2. Shuffle four A and four B cues uniformly, rejecting the exact pilot order. Each of 69 remaining orders is allowed, including repeats of one zone. The first transfer takes 12 seconds and subsequent transfers take 8. Follow with 7 seconds still and 8 seconds marching in place with arm swing. The server controls all 188 seconds.
3. Reuse the V0.3.3 alignment, time margins, coverage rules and centered four-link log-ratio features unchanged. Take the closest frozen centroid by Euclidean distance for each visit independently. No threshold tuning or refitting occurs on the new recording. No use is made of the expected class counts in prediction.
4. The denominator is always eight. An uncovered interval or a numerical tie is an abstention and counts as a miss. Compare the locked predictions with the prompts only after collecting adherence notes. Keep reported disturbances in the primary result.
5. The optional HTML review counts how many allowed orders would match the fixed predictions at least as often. This descriptive comparison is sensitive to cue order, fatigue and carryover. It is not a population accuracy estimate.

## Reproduce locally

Use Python 3.11+ with `requirements-v031.txt`. Stop other receivers first. From the checkout, use a completed V0.3.3 pilot folder containing `protocol.json` and `summary.json` and the private pairing root.

```powershell
python -m pfi.blind collect --nodes <private-root> --pilot <pilot-directory>
```

Keep a record of the two printed commitments. Open [the local cue screen](http://127.0.0.1:8768/) and press Start when the four links are ready. Keep it visible during the trial. The collection stops automatically. Use its new `captures/blind-<UTC>` directory for the commands below. Each stage is a separate process.

```powershell
python -m pfi.blind predict <run-directory>
```

Save the printed prediction digest separately. Before looking at the results, ask the participant whether they could follow every cue and record any affected visit numbers in local UTF-8 `operator.txt`. Leave uncertain labels unconfirmed. Use the digest in the following command.

```powershell
python -m pfi.blind score <run-directory> --digest <prediction-digest>
python -m pfi.blind_review <run-directory>
```

Open `review.html` locally. The separate schedule file `answer-key.json` is read by scoring, never required by prediction. It is stored locally in plaintext. The separation and hashes are audit aids, not protection against someone with access to the host. Recordings and private configuration must stay out of Git. A repeated experiment requires a fresh directory. A partial capture lacks the completion marker and cannot be scored.

## Experiment 003D · 16 December 2026

The participant confirmed unchanged node placement and A/B spots before collection. Before reveal they reported completing all eight prompts consistently. The classifier used the entire pilot including its affected 3B visit. A second calculation using scalar log ratios and Euclidean distances agreed with all eight stored predictions before scoring. No measurements from this follow-up entered training.

The 188 s trial contained 10,734 authenticated measurements, with 2,687 / 2,686 / 2,677 / 2,684 on N1 through N4. No sequence gaps, rejected samples or reboots were observed. Of 1,879 timing slots, 1,876 had all four samples and 1,816 passed the 40 ms span limit (96.65%). No selected observation was reused. Median and P95 estimated complete-frame spans were 0.743 and 15.060 ms. These values describe software alignment.

| Visit | Prompt | Locked prediction | Still frames | Movement frames |
| ---: | :---: | :---: | ---: | ---: |
| 1 | B | B | 34 | 42 |
| 2 | B | B | 34 | 44 |
| 3 | A | A | 32 | 44 |
| 4 | A | A | 35 | 44 |
| 5 | A | A | 35 | 45 |
| 6 | A | A | 32 | 42 |
| 7 | B | B | 32 | 42 |
| 8 | B | B | 35 | 42 |

All eight predictions matched. No exclusions or abstentions occurred. As a post-run illustration, the N3 difference between movement and still median variation ranged from 0.0133 to 0.0226 for A and 0.1248 to 0.1434 for B. The model always used all four links.

Only one of the 69 allowed orders matches this fixed prediction vector exactly. This session had two switches and four consecutive A visits. Time and zone are therefore partially confounded. These are repeated movements from one participant under one placement, with self-reported adherence. They do not establish a general accuracy rate, passive detection of a stationary person, coordinates or body shape. A useful replication would change the time of day and use more transitions without retraining.

### SHA-256 audit trail

| Item | Digest |
| --- | --- |
| Frozen model | `5ed974bc84af3a12f871c4048ab0f4f67bc016187c66c3737fddfeb5eeae451a` |
| Salted order | `952207142a9a4104389ccc9bf7fe68f1fb8a1f36a28ef3b546ff584b137d223d` |
| Predictions before reveal | `c44f1e4bd748a10f7678b864b0dbe2d9e6142acc1b6ac897d6feff07d0b005fa` |
