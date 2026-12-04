# CP4-A · Editorial evaluation baseline

**Real-world verdict — BLOCKED_PENDING_REAL_MEDIA.** The owner confirmed that no rights-cleared real media was ready. The evaluator, private intake structure, human scorecard, synthetic Studio workflow, Mac benchmark and preliminary CP4-B backlog are ready. Human quality, real correction counts and time saved remain pending.

**Date** 1 December 2026 (Asia/Kolkata).

The designated checkout is `$HOME/Projects/Clipsona-a202722.dYxFN3`, with the evaluation changes on local branch `feature/cp4a-editorial-evaluation` from qualified commit `a202722596bfb88c34057e748a8df54ae815cc12`, tree `45cc6047f4b7b5596a6506c4e0fa6707b2fc5a05`. Both local integration tips were checked at the start. The other permanent checkout was inspected for identity only. The public draft PR was outside this work.

## What the baseline measures and what it infers

| Layer | Actual implementation and interpretation |
|---|---|
| Conform and measured evidence | Ingestion registers scoped media and produces a 30 fps conform clock. The V2 analyzer reads all conform frames at 64 × 48 for per-frame luma and brightness percentiles, mean absolute frame difference as motion, and Laplacian variance as a sharpness proxy. It decodes audio at 12 kHz and marks RMS activity. [Analysis measures](../../backend/cutback/v2/analysis/measure.py) |
| Heuristic evidence | Fixed RGB frame-difference threshold partitions source and reference shots. Pacing statistics describe the partitions, so flash or motion can contaminate them. Audio envelope onset peaks are pulses and estimated tempo. Actual musical phrasing, word boundaries and narrative meaning are absent from these signals. When references' medians differ by at least 2×, the Studio requires a selection or blend. [Analysis assembly](../../backend/cutback/v2/analysis/pipeline.py) |
| Selection and ranking | First cut considers disjoint ranges of registered analyzed originals and removes byte-identical original files. For each range, the deterministic score weights distance to duration-weighted reference motion and brightness, measured sharpness and optional audio activity. Ranking adds a length-fit term, avoids back-to-back use of the prior asset and candidate where alternatives are present, and breaks ties deterministically. The first shot uses the same ranking without a previous shot. [Planner](../../backend/cutback/v2/planning/planner.py) |
| Allocation and explanation | The scheduler cycles the selected or pooled reference shot lengths, applies the fixed pace factor, advances the used source range, and may snap a nearby cut within two frames of a detected pulse. The target is constrained by usable frames and the edit-command budget. It adds the supplied opening caption and requested music/audio settings, and links the proposal to analysis evidence. The proposal needs explicit approval against a saved revision. [First-cut contract](../../contracts/first-cut-v1/schema.json) |
| Semantics, speech and manual control | The deterministic Studio path uses no external providers. Optional fixture semantics/transcripts are mocked and fixture transcripts are excluded from planning. A free-text brief remains visible for review. The analyzer does not claim opening hook, narrative, framing, transitions or semantic style. The assistant maps bounded selected-target trim, audio and caption requests to reviewable commands. [CP3-A](CP3-A.md) · [CP3-C](CP3-C.md) |
| Export verification versus creative judgment | The authoritative renderer reads a saved immutable TimelineV1, crops to portrait, mixes linked audio and the music bed, renders captions and produces H.264/AAC. The evaluation's independent FFprobe, FFmpeg and synthetic marker oracles check delivery, frame identity, cue timing and controlled audio. Source readability, human speech continuity, visual storytelling, and publishability require appropriate footage and human review. [Renderer](../../backend/cutback/v2/rendering.py) |

## Technical findings

- **Confirmed technical behavior.** Sandbox-enabled Chromium generated two production proposals from the same fixture originals. Rapid pacing produced 60 shots at a six-frame median. Slow pacing produced 12 shots at a 30-frame median. Both targeted and reached 360 frames, used 75% of eligible original frames, and reused no source frames. This proves pace sensitivity on authored inputs. It does not establish the right pace for a viewer.
- **Confirmed controlled-input defect.** One authored luminance flash at frame 12 in an otherwise continuous clip generated false boundaries at 12 and 13. The detector cannot distinguish this fixture's flash from a cut without additional temporal evidence. Actual false-cut rates on real video are unknown.
- **Confirmed capability limitation.** A remux with different container bytes and equal decoded video passed through the exact-byte deduplication filter alongside the original. Real visually overlapping takes and their incidence remain unmeasured.
- **Confirmed capability limitation.** The existing 1920 × 1080 source case uses a 608 × 1080 centered source window. There is no subject-aware choice of that window. This establishes crop exposure, not the amount of actual real subject loss.
- **Confirmed output integrity.** The approved slow cut decoded to 360 authored source frames. The scripted refinement decoded to 355 matching frames, with one five-frame trim, a source mute, a lower music gain and an updated caption. Native playback, reopening and historical export retrieval all passed. No human did the scripted refinement.
- **Insufficient evaluation evidence.** There are no human hook, relevance, continuity, pace, readability, audio-quality or publishability ratings. Real-world speech interruption, perceived rhythm, target adequacy and manual vs assisted productivity were not evaluated.

See the [preliminary CP4-B backlog](../evaluation/CP4-B_PRELIMINARY_BACKLOG.md) for priorities, proposed corrections, dependencies and acceptance tests. No backlog item was implemented in this checkpoint.

## Deliverables and evidence layout

| Deliverable | Location |
|---|---|
| Dataset, local permission workflow, V2 capture and time comparison protocol | [Editorial evaluation protocol](../evaluation/EDITORIAL_EVALUATION_PROTOCOL.md) |
| Reusable intake manifest | [Manifest schema](../evaluation/editorial-manifest-v1.schema.json) · [Template](../evaluation/EDITORIAL_MANIFEST_TEMPLATE.md) |
| Intake, timeline checks, independent decode and saved revision delta | [Evaluation runner](../../scripts/editorial_evaluation.py) · [Fixture benchmark](../../scripts/editorial_fixture_benchmark.py) |
| Human anchored 1–5 editorial ratings | [Human scorecard](../evaluation/HUMAN_EDITORIAL_SCORECARD.md) |
| Private reports | `REAL_FOOTAGE_EVALUATION.md`, `PERFORMANCE_MEASUREMENTS.md`, and `SCRIPTED_REFINEMENT_COMPARISON.md` in the private CP4-A evidence directory outside this Git checkout |
| Private intake | `dataset/` in the private evidence directory, with references, originals, music, exports and reviews under each of the five scenarios |

The first and repeat synthetic Studio runs took 15.80 s and 15.58 s wall. Upload through registration totaled 1.914 s and 1.787 s. Analysis worker time was 955 ms and 939 ms, combined across roles. Automatic export worker time was 1.900 s and 1.898 s. No separate normalization or per-role worker clock is exposed in the current app. Sampled process-tree RSS peaked at roughly 1,249–1,266 MiB. These timings describe low-resolution synthetic inputs, not real footage performance or capacity.

## Regression qualification

| Check | Result |
|---|---|
| Full backend, `make test` | 312 passed, including eight new intake and evaluator tests. Prior baseline 304. |
| Full frontend | 25 editor, 51 command, and seven save/export tests passed. 83 unique tests. |
| `make timeline-contract test-editor test-commands` | Python and TypeScript contract/command checks passed. The 62 targeted backend command cases overlap the full backend set. |
| Focused analysis, first-cut and assistant | 136 passed. These overlap the full backend set. |
| `make lint build build-v2` | Ruff, TypeScript and both builds passed after correcting an import order in the new test file. No product code or existing assertions were changed. |
| Seven Chromium workflows | Media, editor, render, commands, analysis, first cut, and assistant passed on Chromium 151.0.7922.34. |
| Instrumented Studio benchmark | Two separate synthetic assistant workflows passed. The first-cut browser harness adds optional timing observations. |
| `git diff --check` and TimelineV1 check | Passed. Frozen digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |

Use the protocol for exact reproduction commands and measurement definitions. The private evidence contains the command exit record, timing logs, benchmark JSON, controlled diagnostic results, independent metrics, source-frame oracle records and MP4s. Both provider credentials were blank during execution, evaluation used local services and synthetic data, and qualification released the loopback ports. Human review and real-media measurements are the remaining CP4-A gate.
