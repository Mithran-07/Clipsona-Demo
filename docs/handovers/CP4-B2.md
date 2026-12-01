# CP4-B2 · Duration-aware first-cut scheduling

**Synthetic technical qualification: PASS. Real-world editorial qualification: BLOCKED_PENDING_REAL_MEDIA.** The five reproduced scheduling shortfalls improved from 384→900, 64→360, 248→320, 105→360 and 65→122 frames. Every authored success reached its independently established feasible maximum. The incompatible request was rejected. [Full 24-scenario results and algorithm comparison](../evaluation/SHOT_SCHEDULING_BENCHMARK.md)

## Starting point and scope

The existing checkout is `$HOME/Projects/Clipsona-a202722.dYxFN3`, branch `feature/cp4b2-shot-scheduling`. The reviewed local CP4-B1 parent is `d8f99648652c45aadc9882e8a995ca141e632c9d`, tree `3337d17a91d0500613a0186be729f121e03c5b8c`. CP4-A remains at `9495fe6e6bfdca9eb772009769422eb584ee8d80` and integration remains at `a202722596bfb88c34057e748a8df54ae815cc12`. The resumed work used the saved CP4-B1 measurements and the existing environment. This checkpoint is local. Runtime data, native media, exports, diagnostics and private reports are outside the development checkout.

## Qualification decisions

| Area | Verdict | Evidence |
|---|---|---|
| Scheduler technical qualification | PASS | All 24 authored outcomes matched, including one expected rejection. Repeated calls on each successful case produced identical proposals. |
| Constraint correctness | PASS | Independent checks covered source eligibility, half-open bounds, evidence IDs, positive length, no repeated picture position, audio settings, clean base timeline, resulting sequence/timing and caption/music state. A separate exhaustive search checked 100 seeded small overlapping-range problems. |
| Duration-aware allocation | PASS | Preserves the initial cadence when it fits. Otherwise tries longer holds, then a bounded capacity search where duration can still improve. No new timeline primitives. |
| Command budgeting | PASS | Actual compiled command counts matched the independent accounting. The unequal-cost case reaches 122 frames using 120 silent frames and two gain-adjusted audio frames. Two capacity-limited controls remain at 21 and 64 frames. |
| Reference pacing compatibility | PASS | Default rapid and slow cuts reached 360 frames with 60 × 6 and 12 × 30 respectively. The optional 24-frame hold produced 15 shots in the planner fixture. |
| Duplicate policy preservation | PASS | Byte copies and exact picture pairs share their single picture supply. Alternate sound stays eligible on unused picture ranges. The real-ingestion CP4-B1 duplicate, flash, reference alias and audio-sensitive regressions passed. |
| Studio integration | PASS | Reference selection, faster pace, preferred hold, evidence review, reject, generate, approve, edit, assistant trim/mute, undo, save/reopen, historical revision and export passed. |
| Independent export verification | PASS | Two distinct Studio workflows produced separate approved and refined MP4s. All four matched expected frame counts and source markers. |
| Regression | PASS | 369 backend + 83 frontend = **452 unique tests**. Seven existing Chromium workflows and one additional balanced workflow passed. |
| Performance | PASS on synthetic loads | Largest observed candidate planner call was 67.67 ms on 1,920 one-frame candidates. Full workflow measurements below. |
| Real-world editorial quality | BLOCKED_PENDING_REAL_MEDIA | Rights-cleared footage, human comparison and correction-time evidence remain outstanding. |

## Scheduling and compatibility

The existing authorization, project/asset bindings, duplicate inventory, reference choice, stale revision checks and transaction compiler remain authoritative. A proposal can consume only measured source ranges. Requested source gain and mute determine the price of each clip. Music and caption reservations come first. The command limit is 64, below the timeline's 120-segment ceiling, and the output limit is 900 frames. Once those requirements are met, duration takes precedence over hold fidelity, ranking/diversity and optional pulse alignment. The allocator makes no narrative, camera-angle or speaker classifications.

`preferred_hold_frames` is optional, null or a strict integer from 1 to 900. An absent or null value follows the reference cadence. Historical clients receive the original preference field set when that value is unset. The generated TypeScript field is optional, and new requests with a selected hold bind that value to the proposal and idempotency fingerprint. The Studio checkbox starts at 24 frames and allows an explicit replacement. The preferred length can yield to source exhaustion, shorter legal candidates, the target or a nearby reliable pulse. Review shows selected references, median hold, requested and achieved frames, command usage and unused unique footage. No new analysis-cache identity is needed because analysis inputs, evidence and measurements are unchanged.

A valid default cadence is preserved even when it leaves a short last cut. In balanced/recovery allocation an earlier hold can absorb a one- or two-frame tail if the evidence range allows it. Arbitrary neighboring clips are never combined across candidate or provenance boundaries. Anchoring a creator-selected opening or closing range would require a scoped picker, reservation on a shared picture clock and new review bindings; it is recorded as a CP4-C design prerequisite. CP4-B1 zoom false cuts, low-signal misses and ambiguous exposure inserts remain documented limitations. [CP4-B1 handover](CP4-B1.md) · [CP4-B3 backlog for review](../evaluation/CP4-B3_BACKLOG.md)

## Independent Studio and MP4 checks

On the established workflow the slow reference generated 12 shots and the saved revision matched the reviewed proposal shot for shot. On a separate fresh project, the operator path rejected the first cut, selected the rapid reference, faster pace and a 40-frame preferred hold, and disabled pulse snapping. The authored expectation was **nine 40-frame shots**. The saved timeline matched each reviewed source ID, range, start/end and audio setting; music matched too. This second run used the original fixture files.

Each workflow reopened the saved project, applied the supported five-frame assistant trim, changed the caption, muted the selected source and lowered music gain. FFprobe counted 360 and 355 video frames respectively at 720 × 1280, 30 fps. Independent color and frame-number oracles checked source identity and timing on every picture. In both workflows the visible caption occupied [0,90), the selected source tone was muted and the bed amplitude ratio was 0.665. Historical r2 content retrieved after r9 matched its original download SHA-256. The browser played the final bytes. The earlier CP4-B1 download-link timeout did not recur. Its cause remains unresolved. The harness now records render-job status, visible alerts and links on that timeout, alongside the existing service log, before teardown.

## M4 measurements

The baseline and candidate used the same MacBook Air M4, local fixture set and instrumented Studio entry point. First/repeat each used a fresh application, registry and sandboxed browser. Filesystem caches were uncontrolled. Values describe these runs on small synthetic sources.

| Measurement | CP4-B1 first / repeat | CP4-B2 first / repeat |
|---|---:|---:|
| Rapid first-cut request and response, ms | 51.9 / 53.5 | 54.4 / 58.8 |
| Slow first-cut request and response, ms | 41.6 / 37.5 | 45.9 / 45.2 |
| Analysis worker, ms | 1,184 / 1,085 | 1,192 / 1,214 |
| r2 export worker, ms | 1,735 / 1,800 | 1,940 / 1,941 |
| r9 export worker, ms | 1,783 / 1,726 | 1,873 / 1,832 |
| Full upload-through-edit/export/retrieval workflow, s | 15.86 / 15.41 | 15.92 / 16.60 |
| Peak sampled process-tree RSS, MiB | 1,248.4 / 1,244.5 | 1,237.5 / 1,229.0 |
| Peak sampled temporary storage, MiB | 487.60 / 487.60 | 487.60 / 487.60 |

Planning alone on the authored rapid case was 0.42→0.46 ms. The unequal-cost recovery took 2.48→8.17 ms and traced peak allocation rose from 87,253 to 391,548 bytes. The 1,920-candidate stress case took 66.90→67.67 ms with 225,224→225,184 traced bytes. The bounded search spends extra work where coverage can improve. The highest observed stress latency remained below the existing 15-second planning route deadline. The earlier CP4-B1 checkpoint reported 1,132–1,133 ms for analysis; the present table uses the directly paired baseline from this checkpoint. Analysis and rendering code were unchanged. Two runs do not isolate the cause of worker-time variation or establish performance on real footage. RSS sums process memory and may count shared pages multiple times.

## Regression record and files

* `make test`: 369 passed in 49.04 s. The focused analysis, duplicate, first-cut, scheduler, assistant and legacy voiceover run passed 201 overlapping cases. The new scheduler test module passed 32 cases including the seeded oracle; a separate new API test verified hold-specific idempotency.
* `make timeline-contract test-editor test-commands`: contract round trip passed, 25 editor and 51 command frontend tests passed. Its 62 backend tests overlap the full backend run. Seven save/export frontend tests passed separately.
* Ruff, TypeScript, both production builds and Git whitespace checks passed. Frozen TimelineV1 SHA-256: `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`.
* Chromium media, editor, render, commands, analysis, first cut and assistant each passed. The separate preferred-hold assistant workflow and both CP4-A benchmark runs passed. No provider credential or external inference was used.

| Change | Files |
|---|---|
| Scheduler and optional hold | [Planner](../../backend/cutback/v2/planning/planner.py), [capacity recovery](../../backend/cutback/v2/planning/allocation.py), [preferences](../../backend/cutback/v2/planning/contracts.py) |
| First-cut wire types | [First-cut schema](../../contracts/first-cut-v1/schema.json), [TypeScript](../../frontend/src/firstCutV1.ts), [schema export](../../scripts/planning_schema.py), [shared type emitter](../../scripts/analysis_schema.py) |
| Studio and browser qualification | [First-cut review](../../frontend/src/editor/FirstCut.tsx), [discard API client](../../frontend/src/mediaApi.ts), [browser harness](../../frontend/scripts/first-cut-browser.cjs) |
| Independent checks | [Benchmark](../../scripts/shot_scheduling_benchmark.py), [active-bed metric](../../scripts/first_cut_evaluation.py), [feasibility tests](../../backend/tests/test_shot_scheduling.py), [API identity test](../../backend/tests/test_first_cut_api.py) |
| Documentation | This handover, the full benchmark and the CP4-B3 review backlog linked above |

## Reproduction on the qualified checkout

Run from the development checkout in zsh with the qualified local environment, installed font and free loopback ports 5173/8000. The shell snippet uses a new private directory. The frozen baseline evidence from this checkpoint remains in its original location.

```zsh
set -e
umask 077
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY='' PYTHONPATH=backend:scripts
export HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 NO_PROXY=127.0.0.1,localhost
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
root="$HOME/Documents/My projects/Clipsona-Local-Source-Through-CP3C/evidence-local"
run=$(mktemp -d "$root/cp4b2.XXXXXX")
export TMPDIR="$run/tmp" NUMBA_CACHE_DIR="$run/numba" CP2B_EVIDENCE="$run/browser" CP1A_EVIDENCE="$run/browser/editor"
mkdir -p "$TMPDIR" "$CP1A_EVIDENCE"
git show d8f99648652c45aadc9882e8a995ca141e632c9d:backend/cutback/v2/planning/planner.py > "$run/planner_b1.py"
.venv/bin/python scripts/shot_scheduling_benchmark.py --baseline-module "$run/planner_b1.py" > "$run/baseline.json"
.venv/bin/python scripts/shot_scheduling_benchmark.py > "$run/candidate.json"
make test
make timeline-contract test-editor test-commands
node --test frontend/scripts/check-export-save.mjs
make lint build build-v2
git diff --check
shasum -a 256 contracts/timeline-v1/schema.json
.venv/bin/python -m pytest backend/tests/test_{analysis,analysis_api,analysis_intelligence,first_cut,first_cut_api,shot_scheduling,assistant*,voiceover}.py
node frontend/scripts/check-media-browser.cjs
node frontend/scripts/check-editor-browser.cjs
node frontend/scripts/check-render-browser.cjs
node frontend/scripts/check-render-browser.cjs --commands
node frontend/scripts/check-render-browser.cjs --analysis
node frontend/scripts/check-render-browser.cjs --first-cut
node frontend/scripts/check-render-browser.cjs --assistant
node frontend/scripts/check-render-browser.cjs --assistant --balanced
.venv/bin/python scripts/editorial_fixture_benchmark.py "$run/studio"
evidence=("$run/studio/first/evidence"/cp3c-browser-*)
for rev in 2 9; do
  .venv/bin/python scripts/editorial_evaluation.py measure "$run/studio/fixture/manifest.json" "$evidence[1]/bundle.json" "$evidence[1]/timeline-$rev.json" "$evidence[1]/revision-$rev.mp4"
  .venv/bin/python scripts/assistant_output_check.py "$evidence[1]/revision-$rev.mp4" "$evidence[1]/timeline-$rev.json"
done
```

The balanced harness runs both independent decode oracles against its own MP4s. To repeat the standalone editorial measurements for that run, copy the synthetic manifest beside the original and set reference path to `references/rapid.mp4`, pace to `faster`, and music alignment to false. Use the evidence directory printed by that balanced run. The private checkpoint report retains the paired raw metrics, both manifest interpretations, render oracles and independently measured export checks.
