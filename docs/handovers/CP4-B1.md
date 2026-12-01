# CP4-B1 · Scene boundaries and visual equivalence

**Technical verdict: PASS on synthetic media. Real-world editorial qualification: BLOCKED_PENDING_REAL_MEDIA.** Both reproduced CP4-A defects met their acceptance criteria. All 419 unique automated tests, seven Chromium workflows, lint, TypeScript and both production builds passed. No real footage or human ratings entered this evaluation.

## Provenance and implementation

Work used the existing `$HOME/Projects/Clipsona-a202722.dYxFN3` checkout. CP4-A was reviewed against the published integrated commit `a202722596bfb88c34057e748a8df54ae815cc12`. Its ten evaluation-only paths were staged explicitly and preserved on `feature/cp4a-editorial-evaluation` at **`9495fe6e6bfdca9eb772009769422eb584ee8d80`**. The local CP4-B1 branch `feature/cp4b1-analysis-intelligence` starts at that commit. Its changes are in the working tree for review. No remote action was taken.

Before editing, the existing detector returned `[0,12,13]` on the authored 30-frame control. Separate file and decoded-plane hashes confirmed identical pictures across a metadata remux, and the existing planner retained both copies. The original outputs and architecture trace are in the private evidence root.

| Stage | Source and result |
|---|---|
| Intake and analysis | Registered, rights-checked originals produce immutable 30 fps conform masters. The worker verifies the registered bytes, uses all 64 × 48 conform frames for scene measures and independently decodes native originals for exact equivalence. [Pipeline](../../backend/cutback/v2/analysis/pipeline.py) |
| Scene detector | A bounded return-to-scene check removes isolated 1–3 frame uniform exposure excursions with stable neighbors. Texture/color changes and rapid runs remain eligible. No unconditional hold time. [Measurement code](../../backend/cutback/v2/analysis/measure.py) · [21-case benchmark](../evaluation/SCENE_DETECTION_BENCHMARK.md) |
| Duplicate handling | Original SHA identity remains intact. Full native-frame SHA-256 records picture and audio evidence separately. Equivalent pictures share one supply of positions. Distinct sound versions remain eligible when sound is retained. Registry and manual selection preserve every original. [Fingerprint](../../backend/cutback/v2/analysis/equivalence.py) · [12-case benchmark](../evaluation/VISUAL_DUPLICATE_EVALUATION.md) |
| Planning and approval | Reference pace comes from the measured partition. Candidates bind scoped asset, registry version, master digest, analysis version and half-open range. Selection applies the existing cadence/ranking, then reserves used positions across exact picture equivalents. Approval rechecks range overlap, evidence and revision before publishing. [Planner](../../backend/cutback/v2/planning/planner.py) |
| Studio | Analysis displays equivalence groups, audio differences, manual-overlap guidance and an actionable message for an exact reference/original alias. [Analysis panel](../../frontend/src/editor/Analysis.tsx) |

## Contracts, cache and privacy

Pipeline identity advanced from `conform-analysis/1` to `conform-analysis/2`. Bundle schema version remains 1. The existing typed evidence record carries the observation `decoded_identity`, method name, two identity values and registered asset link. Existing `exact_duplicate_sources` still describes file bytes. Completed old bundles and historic revisions remain readable. New analyses get fresh scoped keys. Historical bundles require reanalysis before generating a new first cut against the current pipeline. An idempotent replay of a prior request still resolves its original receipt.

The regenerated schema changes only pipeline-version defaults. Generated TypeScript is byte-identical because the fields already allow version strings and typed observations. The old example round-trips exactly. Behavioral fixtures exercise new measured records through the real analyzer. TimelineV1 retained SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. [Analysis contract](../../backend/cutback/v2/analysis/contracts.py) · [Generated schema](../../contracts/analysis-v1/schema.json) · [Regression tests](../../backend/tests/test_analysis_intelligence.py)

All media, databases, output fingerprints, browser captures and detailed timing logs are in the owner-only CP4-B1 evidence directory outside this checkout. Sessions used local mock mode, blank Gemini and Sarvam credentials, sandbox-enabled Chromium and loopback services.

## M4 performance and output

The fresh CP4-A control and final candidate each ran the unmodified CP4-A fixture benchmark twice on an Apple M4. Inputs were two small authored references, two eight-second originals and a pulse bed. Each run used a new registry, browser and app process. System caches were warm or uncontrolled.

| Observation | CP4-A first / repeat | CP4-B1 first / repeat |
|---|---:|---:|
| Analysis worker, ms | 1,071 / 1,071 | 1,133 / 1,132 |
| Complete workflow, s | 16.60 / 15.77 | 15.64 / 15.65 |
| Peak sampled process-tree RSS, MiB | 1,178.3 / 1,239.1 | 1,237.8 / 1,239.6 |
| Peak sampled temporary storage, MiB | 487.60 / 487.60 | 487.49 / 487.60 |
| Rapid / slow proposal, shots × median frames | 60 × 6 / 12 × 30 | 60 × 6 / 12 × 30 |
| Both proposals, requested and actual | 360 frames | 360 frames |
| Original coverage, repeated frames, reference frames | 75%, 0, 0 | 75%, 0, 0 |
| Approved / refined export | 360 / 355 frames | 360 / 355 frames |

Analysis added 61–62 ms on this small Studio workload. Direct five-run median on the same one-second file was 43.07 ms for baseline conform decoding and 42.62 ms for candidate conform decoding. Native original probing, decoding and hashing together added 45.77 ms for that asset. That figure includes subprocess startup and decoder work. A separate local API exercise recorded two misses (902 and 1,023 ms through completion) and one repeated-selection hit (9.5 ms); changing threshold created a new job. The before/after pipeline keys differed on identical scoped inventory. RSS sums sampled process RSS, including shared pages, and misses peaks between samples. Two small runs do not establish throughput at intake limits.

Independent FFmpeg and FFprobe checks decoded the downloaded r2/r9 MP4s at 720 × 1280 and 30 fps. Source-color signatures and 360/355 authored frame markers matched the saved half-open ranges. Both captions were visible on [0,90), and measured width changed from 4 to 195 pixels. The selected source tone was muted and the bed amplitude ratio was 0.665 after the scripted gain change. Historical r2 bytes matched their previous SHA-256 after r9 existed. Native browser playback, save/reopen, explicit approval, immutable revisions and the nonmutating preview passed. [Independent output evaluator](../../scripts/editorial_evaluation.py) · [Marker oracle](../../scripts/assistant_output_check.py)

## Regression record

| Check | Observed final result |
|---|---|
| Full backend | 336 passed in 53.07 s, including 24 new test cases and the legacy mock voiceover workflow |
| Frontend | 25 editor, 51 command and 7 save/export tests passed, 83 total |
| Contract, lint and builds | Timeline fixture round-trip, Ruff, TypeScript, legacy build, V2 build, whitespace and frozen schema digest passed. The 62 targeted backend command tests overlap the 336. |
| Seven Chromium suites, in order | Media PASS · editor PASS · render PASS · commands PASS · analysis PASS · first cut PASS · assistant PASS. Chromium 151.0.7922.34. |
| Final instrumented benchmark | First and repeat PASS, including separate downloads of both revisions in each run |

An initial focused run exposed an incorrect registry variant name. The worker now uses the existing scoped `source` variant. One intermediate instrumented repeat timed out after 180 seconds waiting for the r9 download link. Its retained log does not establish the root cause. The two fresh final benchmark runs and the standalone assistant workflow succeeded with the original deadlines and browser protections.

## Reproduction

Run from the designated checkout with the qualified local toolchain and free loopback ports 5173 and 8000. The following zsh commands create a fresh private evidence root outside Git. For a before/after Studio comparison, the baseline benchmark command was run on the preserved CP4-A implementation before CP4-B1 editing. The detector control below can be run directly on the CP4-B1 working tree.

```zsh
umask 077
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY=''
export HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 NO_PROXY=127.0.0.1,localhost
export PYTHONPATH=backend:scripts CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
audit="$HOME/Documents/My projects/Clipsona-Local-Source-Through-CP3C/evidence-local"
run=$(mktemp -d "$audit/cp4b1.XXXXXX")
export TMPDIR="$run/tmp" NUMBA_CACHE_DIR="$run/numba" CP2B_EVIDENCE="$run/browser" CP1A_EVIDENCE="$run/browser/editor"
mkdir -p "$TMPDIR" "$CP1A_EVIDENCE"
git show 9495fe6e6bfdca9eb772009769422eb584ee8d80:backend/cutback/v2/analysis/measure.py > "$run/cp4a_measure.py"
.venv/bin/python scripts/scene_boundary_benchmark.py --baseline-module "$run/cp4a_measure.py" > "$run/scenes-before.json"
.venv/bin/python scripts/scene_boundary_benchmark.py > "$run/scenes-after.json"
.venv/bin/python scripts/visual_duplicate_benchmark.py "$run/pairs"
make test
make timeline-contract test-editor test-commands
node --test frontend/scripts/check-export-save.mjs
make lint build build-v2
git diff --check
shasum -a 256 contracts/timeline-v1/schema.json
node frontend/scripts/check-media-browser.cjs
node frontend/scripts/check-editor-browser.cjs
node frontend/scripts/check-render-browser.cjs
node frontend/scripts/check-render-browser.cjs --commands
node frontend/scripts/check-render-browser.cjs --analysis
node frontend/scripts/check-render-browser.cjs --first-cut
node frontend/scripts/check-render-browser.cjs --assistant
.venv/bin/python scripts/editorial_fixture_benchmark.py "$run/studio"
evidence=("$run/studio/first/evidence"/cp3c-browser-*)
for rev in 2 9; do
  .venv/bin/python scripts/editorial_evaluation.py measure "$run/studio/fixture/manifest.json" "$evidence[1]/bundle.json" "$evidence[1]/timeline-$rev.json" "$evidence[1]/revision-$rev.mp4" > "$run/metrics-r$rev.json"
  .venv/bin/python scripts/assistant_output_check.py "$evidence[1]/revision-$rev.mp4" "$evidence[1]/timeline-$rev.json"
done
```

The working-tree change set consists of the seven production and generated paths linked above, the [scene fixture and scorer](../../scripts/scene_boundary_benchmark.py), the [duplicate fixture and oracle](../../scripts/visual_duplicate_benchmark.py), the analysis intelligence tests, this handover, the two benchmark reports and the [CP4-B2 review backlog](../evaluation/CP4-B2_BACKLOG.md). The remaining qualification gate is labeled rights-cleared media and human review. The backlog records follow-up proposals only.
