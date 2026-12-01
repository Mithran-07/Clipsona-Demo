# CP4-B3 · Music intelligence and audio continuity

**Synthetic technical qualification passed.** The final suite passed 393 backend and 83 frontend tests (476 unique), and all nine Chromium workflows passed. In the new Studio workflow the four cuts within the audible bed landed on four independently authored pulses. Nine further cuts occurred after music exhaustion. The creator approved the proposal, refined it, reopened the revision, played the export and retrieved the original download. **Real-world editorial qualification remains BLOCKED_PENDING_REAL_MEDIA.**

The local branch `feature/cp4b3-audio-intelligence` started from clean CP4-B2 commit `25217d97856c2ff33c5a7a0aaa10a046f93bd873`, tree `c3a7b05a1546f320e0bedfb2267b2a4d8a524448`. A fresh baseline used that implementation before product edits. All media and timing evidence stayed in a private directory outside the development checkout. The local provider environment used mock mode and blank Gemini/Sarvam keys.

## Qualification decisions

| Area | Status and measured result |
|---|---|
| Music analysis | PASS on authored acoustics. Stereo RMS rise, an adaptive threshold and prominence recovered quiet events. |
| Pulse timing accuracy | PASS. 154/154 independently authored periodic events matched with no extra reported pulses. Worst error 7.0 ms and worst absolute tempo error 0.095 BPM. |
| Reliability and fallback | PASS on seven nonperiodic, insufficient or ambiguous controls. All kept tempo unknown. Missing and corrupt media were rejected. |
| Music-aware scheduling | PASS. The 27-frame hold case improved from 1 to 4 aligned cuts. Wider alignment stays optional under the existing preference. Both candidates are costed and compared before possible approval. |
| Active-music metrics | PASS. The standard 12 s edit has 11 cuts, 3 within its 4 s bed and 8 outside. The two evaluators now agree on the eligible denominator. Mute, zero gain, offset, exhaustion and unavailable evidence have explicit coverage. |
| Source audio continuity | PASS for measured diagnostics. Review flags active joins. Offline decoding reports sample steps and energy on both sides. Automatic low-energy placement and speech continuity remain deferred. |
| Audio transitions | Investigation complete. An opposite-phase edit produced a decoded step of 0.846. A fade prototype reduced the ideal boundary step to zero. Persisted semantics and preview parity require architecture review. |
| Mixing diagnostics | PASS on controlled gain, mute, short audio, absent source audio, bed exhaustion, offset and overload. A loud sum produced measurable harmonic distortion. |
| CP4-B2 compatibility | PASS. All 23 valid scenarios reached their certified maxima. The conflicting request returned MUSIC_REQUIRED. The independent exhaustive oracle passed 100 seeded cases. Scene and duplicate controls also passed. |
| Studio integration | PASS. The creator sees the active-cut denominator, offset, active extent, evidence state and trade-offs. Rejection, approval, editing and immutable revision retrieval passed. |
| Independent output verification | PASS. Default, preferred-hold and audio-aware workflows each produced 360/355 H.264 frames at 720 × 1280, 30 fps. Independent FFmpeg marker and caption oracles checked the downloaded media. FFprobe found stereo 48 kHz AAC. The tone oracles checked mute, gain and bed timing. |
| Regression | PASS. Frozen schema, builds, lint, API and Chromium results below. |
| Performance | Measured on Apple M4. The candidate completed the 1,920-candidate planning case in 66.72 ms and the two Studio benchmarks in 15.65 and 15.61 seconds. |
| Real-world editorial qualification | BLOCKED_PENDING_REAL_MEDIA. Perceived rhythm, intelligibility and creator preference await authorized footage and independent review. |

[Music benchmark and fixture definitions](../evaluation/MUSIC_INTELLIGENCE_BENCHMARK.md) · [Continuity and mixing evidence](../evaluation/AUDIO_CONTINUITY_EVALUATION.md) · [Review backlog](../evaluation/CP4-C_BACKLOG.md)

## Compatibility and evidence identity

Analysis identity advances from `conform-analysis/2` to `conform-analysis/3`. The scoped analysis cache key and candidate evidence IDs include this version. Pulse evidence carries the method name, rate, hop, observed positions and heuristic origin. A new first cut requires analysis matching the current verified inputs and pipeline. Prior serialized reports remain readable. The generated analysis schema changes only its version defaults and its generated TypeScript representation stays identical. The planner uses existing preferences and writes existing clip and audio commands. The review, idempotency, stale-revision and approval paths passed regression.

TimelineV1 retained SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. The renderer and timeline semantics are unchanged. Historical downloads were checked against earlier bytes after the refined revision existed.

## Apple M4 measurements

| Measurement | CP4-B2 | CP4-B3 |
|---|---:|---:|
| 60 s stereo decode, median of five warmed runs | 53.38 ms | 53.67 ms |
| Pulse calculation on the same 60 s input | 5.60 ms | 5.71 ms |
| Source activity calculation | 1.11 ms | 0.95 ms |
| 1,920-candidate stress planning | 64.26 ms | 66.72 ms |
| Unequal-cost recovery planning | 8.01 ms | 8.17 ms |
| Rapid planning request, first / repeat | 56.9 / 54.6 ms | 53.6 / 55.6 ms |
| Slow planning request, first / repeat | 37.7 / 38.9 ms | 53.1 / 50.1 ms |
| Analysis worker, first / repeat | 1292 / 1119 ms | 1010 / 984 ms |
| Generated export worker, first / repeat | 1994 / 1802 ms | 1838 / 1849 ms |
| Refined export worker, first / repeat | 1836 / 1843 ms | 1895 / 1727 ms |
| Full Studio workflow, first / repeat | 16.85 / 15.51 s | 15.65 / 15.61 s |
| Sampled process-tree RSS, first / repeat | 1169 / 1236 MiB | 1234 / 1234 MiB |
| Sampled temporary storage, first / repeat | 487.49 / 487.60 MiB | 487.49 / 487.49 MiB |

The original CP4-B2 report recorded stress / unequal-cost planning of 67.67 / 8.17 ms. The table uses fresh paired runs. OS caches and other machine load were uncontrolled. The Studio benchmark starts fresh application, registry and browser processes. Sampled RSS can count shared pages twice and miss short peaks. All synthetic detector outputs repeated exactly, as did successful benchmark proposals. These runs characterize the specified bounds and fixtures.

## Regression record

| Final check | Exit and observation |
|---|---|
| Full backend | 0 · 393 passed in 52.33 s. The earlier 391-test run preceded the two final fixture checks. |
| Timeline, editor and commands | 0 · Contract round trip, 25 editor and 51 frontend command tests. The 62 targeted backend cases overlap the full run. |
| Save and export | 0 · 7 frontend tests. |
| Ruff, TypeScript and both production builds | 0 · All passed. An import-order finding during development was corrected. |
| Focused regression | 0 · 239 overlapping analysis, duplicate, music, scheduling, renderer, assistant and voiceover checks in the focused invocation. Both additional fixture checks passed in the full suite. |
| Scheduling and capacity | 0 · All 24 CP4-B2 scenarios, 100 seeded small cases and 10 rhythm comparisons. The independent 27-frame bounded-hold search found a maximum of four eligible matches. |
| Chromium 151.0.7922.34 | 0 each · Media, editor, render, commands, analysis, first cut, assistant, preferred hold, audio-aware. The earlier intermittent download timeout did not recur. |
| CP4-A Studio benchmark | 0 · First and repeat, baseline and candidate, including new registries and historical download recovery. |
| Independent export audit | 0 · Rechecked both revisions in seven captured sessions, including the three separate final editor policies. Both evaluation paths agreed on the approved cuts. |
| Whitespace and frozen digest | 0 · Verified against the expected digest above. |

Private evidence for this run is under `evidence-local/cp4b3.Y8xr19` in the backup-audit workspace. The paired JSON reports are `baseline-versus-candidate.json`, `performance-comparison.json` and `independent-exports.json`. Raw fixture clocks, both Studio profiles, render diagnostics, exit records, service logs, downloaded revisions and screenshots are retained there.

## Reproduction

Use the qualified local checkout, its virtual environment, installed font, free loopback ports 5173/8000 and a new private directory. Run from the checkout in zsh.

```zsh
umask 077
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY='' PYTHONPATH=backend:scripts
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
export HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 NO_PROXY=127.0.0.1,localhost
base="$HOME/Documents/My projects/Clipsona-Local-Source-Through-CP3C/evidence-local"
run=$(mktemp -d "$base/cp4b3.XXXXXX")
export TMPDIR="$run/tmp" NUMBA_CACHE_DIR="$run/numba" CP2B_EVIDENCE="$run/browser" CP1A_EVIDENCE="$run/browser/editor"
mkdir -p "$TMPDIR" "$CP1A_EVIDENCE"
git show 25217d97856c2ff33c5a7a0aaa10a046f93bd873:backend/cutback/v2/planning/planner.py > "$run/planner_b2.py"
git show 25217d97856c2ff33c5a7a0aaa10a046f93bd873:backend/cutback/v2/analysis/measure.py > "$run/measure_b2.py"
.venv/bin/python - "$run" <<'PY'
import importlib.util, json, sys
from pathlib import Path
import music_intelligence_benchmark as bench
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("cutback.v2.analysis.archived", root / "measure_b2.py")
bench.measure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench.measure)
(root / "before.json").write_text(json.dumps(bench.benchmark(root / "pulse")))
PY
.venv/bin/python scripts/music_intelligence_benchmark.py "$run/pulse" > "$run/after.json"
.venv/bin/python scripts/rhythmic_scheduling_benchmark.py --planner-file "$run/planner_b2.py" > "$run/rhythm-before.json"
.venv/bin/python scripts/rhythmic_scheduling_benchmark.py > "$run/rhythm-after.json"
.venv/bin/python scripts/shot_scheduling_benchmark.py > "$run/scheduling.json"
make test
make timeline-contract test-editor test-commands
node --test frontend/scripts/check-export-save.mjs
make lint build build-v2
.venv/bin/python -m pytest -s backend/tests/test_{analysis,analysis_api,analysis_intelligence,first_cut,first_cut_api,shot_scheduling,music_intelligence,timeline_render,render_jobs,assistant*,voiceover}.py
node frontend/scripts/check-media-browser.cjs
node frontend/scripts/check-editor-browser.cjs
node frontend/scripts/check-render-browser.cjs
for suite in commands analysis first-cut assistant; do node frontend/scripts/check-render-browser.cjs "--$suite" || break; done
node frontend/scripts/check-render-browser.cjs --assistant --balanced
node frontend/scripts/check-render-browser.cjs --assistant --audio-aware
.venv/bin/python scripts/editorial_fixture_benchmark.py "$run/studio"
captures=("$run"/studio/first/evidence/cp3c-browser-*)
capture=$captures[1]
echo '[8,23,38,53,68,83,98,113]' > "$run/truth.json"
.venv/bin/python scripts/first_cut_evaluation.py metrics "$capture/bundle.json" "$capture/proposal-slow.json" --truth "$run/truth.json"
for rev in 2 9; do
  .venv/bin/python scripts/editorial_evaluation.py measure "$run/studio/fixture/manifest.json" "$capture/bundle.json" "$capture/timeline-$rev.json" "$capture/revision-$rev.mp4" --truth "$run/truth.json"
  .venv/bin/python scripts/assistant_output_check.py "$capture/revision-$rev.mp4" "$capture/timeline-$rev.json"
  .venv/bin/python scripts/audio_continuity.py "$capture/revision-$rev.mp4" "$capture/timeline-$rev.json"
done
git diff --check
shasum -a 256 contracts/timeline-v1/schema.json
```

The private `stage/performance.py` and `stage/outputs.py` scripts retain the exact cross-version and cross-session comparisons for this run. The next editorial gate is authorized music and speech with independent listening judgments.
