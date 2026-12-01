# Scene detection on authored clips

At threshold 40, the CP4-A control produced two boundaries during the single-frame flash. CP4-B1 produces one continuous shot. Across the hard-cut and exposure-control stratum, both methods found all 28 labeled cuts. False cuts fell from eight to zero. The intentional exposure insert has the same pixels as the flash and receives the same decision.

## Detector and matching rule

The reference and original paths use the same 30 fps conform. The existing decoder produces one 64 × 48 RGB image per frame. Adjacent-frame mean absolute difference still proposes edges. The new pass considers a pair of adjacent proposed edges at most three frames apart. It requires two observed context frames on each side, mean absolute return error and adjacent context motion at most six RGB levels, and isolation from other proposed edges by more than three frames. Every interior frame must show a signed mean shift at least the configured threshold in magnitude, with mean absolute residual at most eight after subtracting that shift. Only then are both edges removed. Missing context at either end preserves the original decision. Motion, brightness and sharpness statistics retain their original definitions.

Labels were specified from the fixture construction before scoring. All positions are zero-based conform frames. Frame zero starts the partition and is excluded from accuracy scoring. Matching requires the exact frame, with one match per labeled boundary. Timing errors for all matches were zero frames. Unmatched edges count as false positives or false negatives. Fades and dissolves have authored transition windows across the full clip and zero instantaneous hard-cut labels. This experiment does not assign a detected duration or center to gradual transitions.

| Fixture | Authored interior boundaries | CP4-A | CP4-B1 |
|---|---|---|---|
| Static | None | None | None |
| Hard cut | 12 | 12 | 12 |
| One-frame flash, textured and CP4-A flat control | None in each | 12, 13 in each | None in either |
| Two-frame flash | None | 12, 14 | None |
| Three-frame exposure step and return | None | 12, 15 | None |
| Sustained lighting cue within one take | None | 12 | 12 |
| Alternating colors each frame | 1 through 11 | All 11 | All 11 |
| Six-frame sequence | Every 6 from 6 to 54 | All 9 | All 9 |
| Thirty-frame sequence | 30, 60, 90 | All 3 | All 3 |
| Gradual fade and dissolve | None in each | None in either | None in either |
| Pan | None | None | None |
| Zoom | None | 1 through 6 | 1 through 6 |
| Dark cut and low-contrast cut | 12 in each | Both missed | Both missed |
| One-frame clip | None | None | None |
| Two-frame clip | 1 | 1 | 1 |
| Final-frame cut | 29 | 29 | 29 |
| Genuine one-frame color insert | 12, 13 | Both | Both |
| Intentional one-frame exposure insert | 12, 13 | Both | Both suppressed |

| Stratum | CP4-A TP / FP / FN | CP4-B1 TP / FP / FN | Precision before → after | Recall before → after |
|---|---|---|---|---|
| Hard cuts, static and flash controls | 28 / 8 / 0 | 28 / 0 / 0 | 77.8% → 100% | 100% → 100% |
| Low signal | 0 / 0 / 2 | 0 / 0 / 2 | Undefined | 0% → 0% |
| Motion | 0 / 6 / 0 | 0 / 6 / 0 | 0% → 0% | Undefined |
| Sustained lighting cue | 0 / 1 / 0 | 0 / 1 / 0 | 0% → 0% | Undefined |
| Gradual transitions | 0 / 0 / 0 | 0 / 0 / 0 | Undefined | Undefined |
| Ambiguous exposure insert | 2 / 0 / 0 | 0 / 0 / 2 | 100% → undefined | 100% → 0% |

Repeated measurements produced the same boundaries for all 21 cases. The CP4-A flat-flash measurement took 0.85 ms before and 0.88 ms after. Maximum traced allocation within the detector call across these cases was 181,240 bytes before and 249,048 bytes after. Input arrays were allocated before tracing. The M4 report in the handover covers sampled process-tree memory including native tools. The existing cap of 240 output shots, 1,800 conform frames per asset and 5,400 per analysis still applies.

## Alternatives and interpretation

Raising the global difference threshold can lose genuine cuts while still admitting a strong flash. A minimum shot length or temporal median can remove genuine rapid alternation and color inserts. Histograms discard spatial arrangement. Running scene-adaptive thresholds or motion compensation would introduce a separate tuning problem for the zoom and low-signal classes. The chosen rule reuses the conform frames and examines at most three interior images per pair. The thresholds are conservative engineering choices for these authored controls. Longer, clipped, colored or moving flashes can remain. Real error rates require independent labels on authorized footage.

Reproduce using the commands in the [checkpoint handover](../handovers/CP4-B1.md). The [fixture and scorer](../../scripts/scene_boundary_benchmark.py) emits per-case labels, detections, TP, FP, FN, precision, recall, timing errors, elapsed milliseconds and traced peak bytes.
