# CP3-A · Reference style and original footage analysis

**PASS.** Studio analyzed two registered reference reels and one original video, recovered the completed report after reopening, and kept the project at revision 1 throughout analysis. The references had median shot lengths of 6 and 30 frames. The report retained both measurements and flagged the disagreement. Subsequent manual edits produced independently decoded MP4s for revisions 4 and 5. Browser manifest (private cloud evidence) · [Complete example for CP3-B](../../contracts/analysis-v1/example.json)

## Checkout and preflight

Starting and final branch `work`, HEAD `4a369f3a58428c35e720869b2941f16f99a469b6`. The index was empty. Existing unstaged work included the platform, ingestion, browser, Studio, command engine, renderer, schemas, regression harnesses and handovers, plus tracked changes to .gitignore, Makefile, the legacy local API guard and Vite configuration. CP3-A changes are also unstaged. No dependency installation or schema change to TimelineV1 was required.

The preflight reviewed the CP0 specification, all six implementation handovers, the CP2-A architecture decision, the legacy intelligence pipeline, V2 models and private services, the editor and the Chromium harnesses. No applicable AGENTS.md or standalone Gemini editor research report was located. Repository behavior and the supplied briefs determined compatibility.

The baseline commands in the regression table passed with 160 backend tests in 90.54 s, 81 frontend tests, 62 focused command-backend cases already included in the backend total, and four Chromium suites. The first media Chromium attempt failed its seek-color assertion. An unchanged repeat passed and the final regression passed again. During development the new browser test exposed an ambiguous accessible name on the music selector. An explicit label fixed it. The new suite passed on the production build.

## Legacy intelligence reuse matrix

| Existing code | Origin, precision and disposition for V2 |
|---|---|
| schemas.py, config.py | Typed legacy style, clip and plan records and configurable model settings. Preserve the legacy contract. V2 binds evidence to project-owned IDs and normalized frame intervals. |
| media.probe, make_proxy, extract_audio | Reuse probe for stream dimensions/audio and verify by decoding the registered master. The legacy proxy is 24 fps. The private 30 fps conform is the timebase for every V2 candidate. |
| media.analyze_beats, refine_grid, on_beat_pct | Legacy librosa tracking can fit a straight grid. V2 uses librosa sample-to-time conversion on observed envelope peaks, reports peak positions, tests pulse regularity and checks cut distance in conform frames. |
| learn_style.reference_stats | PySceneDetect boundaries, duration-derived cut frequency and beat proximity are real measurements, rounded to seconds in the legacy output. V2 measures every conform frame, retains individual intervals and permits adjacent cuts on very short footage. |
| learn_style._feel_from_gemini and fallback | Hook, caption styling and summary can be model descriptions, pacing heuristics or canned fixture content. V2 marks these unsupported style fields unknown. |
| analyze_clips, gemini.py | Filename-linked proxy descriptions and best moments are model suggestions. Missing notes use defaults, mock notes use scaled sample intervals. The live SDK and these approximate intervals have no role in V2 candidate boundaries. |
| heuristic, plan_core, plan_edit, runner | Draft ranking, beat-constrained selection, plan checks and orchestration belong to generation. The current checkpoint ends at validated evidence. The existing legacy pipeline remains available. |
| V2 asset service, project and render services | Reuse registered rights, scoped lookup, immutable conform manifests, intake limits, SQLite transactions, request receipts and access control. Studio, revision publication and rendering still run through their existing entry points. |

## Analysis and evidence

The worker resolves the entire role selection in the authorized project. It verifies rights, kind, manifest identity, normalized file size and SHA-256, then checks decoded video dimensions, audio presence and exact frame count. Reference and original IDs are disjoint. A byte-identical original re-uploaded under a reference ID also fails role validation. Only the original-source loop constructs candidates. Reference audio may contribute pulse evidence and has no publication path to the timeline.

| Record | Implemented content |
|---|---|
| EditingStyleProfile v1 | Project scope, profile ID, timestamp, pipeline and aggregation policy, reference IDs and analysis digests, per-reference pacing, visual features, rhythm and beat proximity, pooled pacing, disagreement and unknown fields. |
| CandidateShot v1 | Stable ID bound to asset, registry version, master digest, pipeline and interval. Includes integer half-open source span, duration, visual measurements, audio flag, optional speech indices and semantic notes, evidence and sampling quality. |
| MediaIntelligenceRecord v1 | Registry descriptor, original/master hashes, derivative identity, decoded duration, normalized orientation, shot partition, per-frame audio activity ranges, optional transcript, duplicate original-byte matches, warnings and unavailable capabilities. |
| CanonicalTranscript v1 | Source ID and frame count, provider, optional model, language observations, original integer milliseconds, conform bounds, optional word records, speakers, confidence and uncertainty, plus origin and missing capabilities. |
| MusicAnalysis | Master identity, actual sample duration, RMS, peak onset strength, onset frames, detected pulse positions in seconds/frames, conditional tempo, evidence and warnings. |
| AnalysisBundle v1 | Project/workspace, bounded input manifest, eligible source records, style profile, optional music, evidence, limits and warnings. Pydantic validates candidate coverage, ownership, duration and evidence relations. The schema exporter produces corresponding TypeScript types. |

Each evidence item has its own ID, asset, source interval, analyzer/version, observation, configuration, values, origin and optional warning. Origin distinguishes measured, heuristic, mocked, model-inferred and unknown values. Pixel/audio features are measured. Shot boundaries and musical interpretation are heuristic. Unknown style capabilities are enumerated in the profile. The fixture adapters mark their outputs mocked. [Machine-readable schema](../../contracts/analysis-v1/schema.json) · [TypeScript representation](../../frontend/src/analysisV1.ts) · [Python validation](../../backend/cutback/v2/analysis/contracts.py)

**Picture.** Every decoded conform frame is area-scaled to 64 × 48 RGB. A boundary occurs at frame zero or when mean absolute RGB difference from the preceding frame reaches the configured threshold, default 40 on the 0–255 scale. Consecutive boundaries delimit shots. Each source gets a whole-clip candidate if no interior cut crosses the threshold. Motion is mean adjacent-frame difference within the selected interval. Sharpness is the average spatial Laplacian variance. Brightness reports the mean and 10th/90th percentiles of frame-mean luma. These are exposure and detail observations. Normalized dimensions provide geometric framing information. Subject framing, transition type, typography, hook strength, narrative role and semantic action remain unknown.

**Pacing.** The profile pools shot lengths and reports their count, mean, median and population standard deviation. Cut frequency is 300 times the number of internal cuts divided by the total conform frames at 30 fps. Boundaries between separate references never count as cuts. Visual summaries weight each reference by frame count, including the reported average of per-reference brightness percentiles. Reference median spread is max minus min. A ratio of at least two flags disagreement. Missing rhythm and beat-alignment observations remain per-reference unknowns.

**Audio.** Stereo frame RMS at 12 kHz identifies active ranges using a 0.01 threshold. Their complement is below threshold. Music duration comes from normalized 48 kHz sample count. Positive changes in 10 ms RMS windows supply onset peaks. At least four peaks over a signal of at least two seconds, median spacing between 0.25 and 1.5 seconds and deviations within 18% of the median are needed for a tempo. The estimate is 60 divided by median inter-peak seconds. Detected peaks retain their individual times. Half-up frame mapping clamps to the last valid frame. Irregular or insufficient signals retain onset observations with unknown tempo. Reference alignment counts internal cuts within two frames of a detected pulse.

**Providers and timing.** Semantic requests bind capability, asset, evidence ID and conform interval. The adapter validates response structure, source bounds and declared origin. A shared deadline, cancellation event and request budget support optional calls. Provider failures become explicit warnings while usable deterministic observations survive. The speech interface accepts typed provider responses. Start milliseconds round down to frames and exclusive ends round up and clamp at the source end. An interval entirely outside the source, reversed timestamps, raw time overlap or words outside their parent segment fails validation. Original milliseconds survive clipping. Adjacent raw segments can share a conform frame after rounding. Silent assets receive no text. English, Tamil and code-switched fixtures exercise the contract. Studio selects deterministic analysis by default. The private API can explicitly request synthetic speech or descriptions. [Provider interfaces](../../backend/cutback/v2/analysis/providers.py)

## Protected API, lifecycle and cache

The collection is `/api/v2/workspaces/{w}/projects/{p}/analyses`. Reads require a paired authorized workspace member and project. Creation requires editor/owner access, a permitted local Origin, the session CSRF header, application/json and a UUID Idempotency-Key. The body is limited to 8 KiB and five seconds. Full defaulted request shape follows. Replace the sample IDs with real registrations in the selected project.

```json
{"references":["ref_fast","ref_slow"],"sources":["original_a"],"music":null,
 "rights_confirmed":true,"creative_brief":"","scene_threshold":40,
 "semantic_provider":"none","speech_provider":"none"}
```

Required fields are references, sources and rights_confirmed. Music and a brief of up to 1,000 characters are optional. Each provider accepts none or fixture. The inclusive RGB threshold range is 12–100. The system stores the brief as input context for a later planner.

| Method and suffix | Response |
|---|---|
| POST collection | 202 with id, state, stage, created_at, nullable started_at, finished_at and error_code. A successful replay returns the same job's current state. |
| GET collection | 200 with items newest first and null next_cursor. History is bounded by the database job limit. |
| GET /{job} | 200 with the job status record. |
| GET /{job}/bundle | 200 with AnalysisBundle after completion. |
| GET /{job}/profile | 200 with the completed EditingStyleProfile. |
| GET /{job}/sources/{asset} | 200 with an eligible source record in that bundle. A reference or unrelated asset returns 404. |

The API uses the V2 error envelope. Missing session returns 401, CSRF/role failure 403 and unavailable scoped resources 404. Invalid input or roles return 422, cache-key receipt conflicts and unfinished bundle reads return 409, a busy worker returns 429, and enforced size/history limits return 413. Content type and body deadline failures return 415 and 408. Private result GETs use private, no-store cache control.

SQLite migration 003 adds analysis_jobs. A database-scoped worker lock and admission transaction permit one active analysis. The asynchronous API moves blocking admission into a thread pool. A supervised process does media analysis with a 120-second deadline, reporting queued, running with validation/references/sources/music/aggregation stage, then completed or failed. Optional fixture calls occur within the source stage. Progress comes from the worker. A single SQLite update publishes the validated bundle and completed status after an authorization recheck. Failures publish an error code. A fresh key can retry a failed job. A worker recovering an abandoned running row marks it interrupted.

The cache stores complete bundles at the same boundary as the job. Its fingerprint covers workspace/project, ordered role selection, rights, brief, provider modes, analyzer/configuration and schema/policy versions, registry descriptors, conform transform, derivative identity and master SHA-256. Equivalent normalized requests reuse the active or completed job, including its timestamp and evidence. Changing the threshold creates a new bundle. Identical resulting shot intervals retain candidate IDs. Role ordering is significant. Config changes recompute the whole bundle. This private prototype caps history at 128 jobs, result size at 2 MiB per job and analysis receipts at 4,096 per database, with explicit admission failure at capacity.

Bounds are 1–3 references, 1–8 original videos, one optional music asset, 1,800 frames per asset, 5,400 total frames including music, and 240 detected shots per video. Existing intake also caps original bytes at 500 MiB per selection and original video duration at 180 seconds. Optional providers have a shared budget of 64 calls and a 90-second deadline. Analysis leaves the registry media and authoritative revision history intact.

## Measurements and CP3-B handoff

The fixture generator authors boundary positions and pulse times before encoding. Unit tests additionally use static, moving, sharp, blurred, bright and dark patterns, silence and opposite-polarity stereo. Integration tests use real registered masters, including CP1-B six-frame and VFR inputs.

| Fixture | Independent expectation and observation |
|---|---|
| Rapid and slow references | Over 60 frames each, rapid produced ten 6-frame shots and 45 cuts per 10 s. Slow produced two 30-frame shots and 5 cuts per 10 s. The pair yielded 25 cuts per 10 s and median spread 24 frames. Rapid example (private cloud evidence) · Slow example (private cloud evidence) |
| Third reference with synchronized cuts | Authored cuts at frames 8, 23, 38 and 53 were detected and all four fell within the beat tolerance. The combined three-reference profile has 17 shots and 23.333 cuts per 10 s. |
| Original a.mp4 | Twelve conform frames yielded 0,6) and [6,12), audio activity [0,12), mean brightness 64.64 and full-clip motion MAD 14.34. The example carries a clearly marked synthetic Tamil-English transcript association and mocked descriptions. |
| Short, one-frame and VFR sources | The static six-frame source yielded [0,6), zero motion and no audio. The one-frame master yielded [0,1). The VFR-derived source validated against all 12 normalized frames. |
| Pulse and silence | The 4 s music fixture produced eight peaks at 0.25 through 3.75 s, spaced by 0.5 s, and 120 BPM. Their nearest frames were 8, 23, 38, 53, 68, 83, 98 and 113. Opposite-polarity stereo activity was detected in [30,60). Short silence and irregular onsets returned unknown tempo. |

In the production browser, job `507d8a4f8fd74e42aa2df57414895466` took **2.546 s** from worker start to persisted completion. The UI selected both reference roles and a distinct original, showed a real processing state, displayed the disagreement and source candidates, and recovered the report on reload. The API returned the identical timeline and a single historical revision. The subsequent Studio edits and export checks independently decoded both 22-frame downloads. [Processing (private cloud evidence) · Results (private cloud evidence) · Reopened project (private cloud evidence) · Browser-produced bundle (private cloud evidence)

Separate direct pipeline runs on this machine took 1.386 s for the rapid selection, 1.066 s for the slow selection and 1.426 s for the three-reference selection. Each included the same two original videos, music and fixture providers. Those measurements include input lookup and evaluation, excluding registration and queueing. Reproduce with `PYTHONPATH=backend XDG_CACHE_HOME=/workspace/.cache .venv/bin/python scripts/cp3a_fixtures.py /tmp/new-cp3a-examples` using a fresh directory.

**CP3-B prerequisites.** Obtain a completed bundle through the authorized project API, validate AnalysisBundle v1 and retain its bundle ID, profile ID and pipeline version. Resolve each chosen (asset ID, candidate ID) through AnalysisBundle.candidate. Validate source registry version and immutable identity against the same project before passing a range to the existing command service. Link explanations to evidence IDs, keep the underlying interval and origin, and preserve conflicting reference observations. Unknown capabilities supply no factual basis for a planning decision. A planner can consume the cached records directly. Any later timeline publication still needs its own authorized base revision, validation and receipt. The checked-in example is complete and synthetic. Its IDs belong to its fixture project. [Validated example bundle](../../contracts/analysis-v1/example.json)

## Files and regression commands

| CP3-A files | Change |
|---|---|
| backend/cutback/v2/analysis/{contracts,providers,measure,pipeline,jobs,http}.py and __init__.py | Wire models, provider boundaries, deterministic analysis, worker and protected API |
| backend/cutback/v2/{api,store}.py and migration_003.sql | Application lifespan, analysis routes and additive SQLite migration |
| frontend/src/editor/{Analysis,Editor}.tsx, frontend/src/mediaApi.ts and frontend/src/analysisV1.ts | Studio analysis inspector, private client and generated wire representation |
| contracts/analysis-v1/{schema,example}.json and scripts/{analysis_schema,cp3a_fixtures}.py | Machine contract, complete example, generated type checks and reproducible media |
| backend/tests/test_analysis.py and test_analysis_api.py | Independent observations, timing, provider failure, authorization, cache and publication checks |
| backend/tests/test_platform_v2.py and test_render_jobs.py | Extend existing migration expectations through version 3 |
| frontend/scripts/{analysis-browser,check-render-browser}.cjs | Production Chromium qualification using the existing pairing, upload and render harness |
| docs/handovers/CP3-A.md | Results and planner integration contract |

Commands ran at the checkout root. The browser suites ran sequentially on loopback with Chromium's native sandbox enabled.

| Command | Exit | Observed result |
|---|---:|---|
| `XDG_CACHE_HOME=/workspace/.cache make test` | 0 | **190 backend tests passed in 125.84 s**, including the prior 160. |
| `XDG_CACHE_HOME=/workspace/.cache .venv/bin/python -m pytest backend/tests/test_analysis.py backend/tests/test_analysis_api.py` | 0 | 30 focused backend tests. |
| `make timeline-contract test-editor test-commands lint build build-v2` | 0 | Frozen contract, 25 editor tests, 51 command tests, 62 focused backend cases, Ruff, TypeScript and both production builds. |
| `node --test frontend/scripts/check-export-save.mjs` | 0 | Five save/export tests, giving **81 frontend tests** across the three frontend suites. |
| `node frontend/scripts/check-media-browser.cjs` | 0 | Protected upload, native color seeks, restart and logout. |
| `node frontend/scripts/check-editor-browser.cjs` | 0 | Manual editing, save recovery and restore in production Studio. |
| `node frontend/scripts/check-render-browser.cjs` | 0 | Existing render qualification and two decoded downloads. |
| `node frontend/scripts/check-render-browser.cjs --commands` | 0 | Existing synthetic command-to-render qualification. |
| `CP2B_EVIDENCE=/workspace node frontend/scripts/check-render-browser.cjs --analysis` | 0 | New real analysis workflow, reload, manual edit and verified downloads in Chromium 156.0.8078.79. |
| `git diff --check` and `sha256sum contracts/timeline-v1/schema.json` | 0 | Frozen schema digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |

**Limits of verification.** The qualification uses synthetic media. Real-world scene recall, pulse accuracy across genres, perceived sharpness and speech recognition accuracy remain unverified. Flashes and large camera moves can cross the cut threshold. Near-duplicate and repeated-take inference, semantic interpretation, live speech recognition and automatic first-cut planning remain deferred. The prior frame-locked browser preview, physical-speaker and Tamil glyph-shaping qualifications also remain open.
