# CP3-B · Reference-guided first cuts

**PASS.** From the same registered originals, the rapid reference produced a 60-shot first cut and the slow reference produced a 12-shot first cut. Both lasted 12 seconds. In production Studio, a reviewer approved the slow cut, exported it, trimmed and muted a generated clip, changed the opening caption, saved and reopened the edited timeline, and exported it again. Independent decoding verified both MP4s. Qualification manifest (private cloud evidence)

## Checkout and preflight

Branch `work`, HEAD `4a369f3a58428c35e720869b2941f16f99a469b6`. The index was empty before and after the checkpoint. The working tree includes unstaged tracked changes to `.gitignore`, `Makefile`, `backend/cutback/api.py` and `frontend/vite.config.ts`, plus untracked cumulative V2 platform, media, editor, command, analysis, contract, test and handover files. CP3-B is present locally for review. The repository has no applicable AGENTS.md.

Preflight reviewed the CP0 specification, previous checkpoint handovers, the CP3-A schema, complete example, analysis implementation and provider boundaries, CP2-A publication, project and media services, the renderer, Studio and the legacy editing pipeline. The original 190 backend tests passed in 132.06 s, and all 81 frontend tests, both production builds and all five existing Chromium suites passed. The previously reported intermittent native seek-color failure did not recur in either the preflight or final media suite. The original seek assertions ran as written. [CP3-A handover](CP3-A.md) · [CP2-A handover](CP2-A.md)

## Inputs and planning decisions

Studio accepts one to three registered reference videos, one to eight original videos and optional registered music through the existing analysis workflow. The planner loads the completed analysis job within the authorized workspace and project. It binds the profile, pipeline, original and master identities, registry versions, candidate IDs, analysis brief, music and evidence to the review. The existing limits of 1,800 analyzed frames per asset and 5,400 total apply. Planning reads stored measurements. Approval reads the registered files for integrity verification.

1. **Resolve style.** One explicitly selected reference supplies its ordered observed shot durations. Where the profile reports disagreement, the reviewer must select a reference or request a blend. Blending interleaves the first observed duration from each reference, then the second, continuing through the longest list. Compatible references use this aggregation by default. Repeat the resulting distribution as needed. Scale each target by 1, 0.75 or 1.5 for reference, faster or slower pace and round to the nearest frame, with a minimum of one.
2. **Build the candidate pool.** Keep the first original for each exact original-file SHA-256. Use its analyzed, disjoint candidate intervals in normalized source-frame coordinates. Reference-only assets and byte-identical copies of references are ineligible. Cuts may revisit a source using as-yet unused frames. Every consumed range advances the candidate cursor.
3. **Rank candidates.** The score is `0.40D + 0.25M + 0.20B + 0.10S + 0.05A`. Duration fit D is `min(remaining / desired, 1)`. Motion similarity M is `1 − min(abs(sourceMAD − referenceMAD) / 64, 1)`. Brightness similarity B is `1 − abs(sourceMean − referenceMean) / 255`. Sharpness S is `min(LaplacianVariance / 1000, 1)`. Audio activity A is the fraction of the eligible candidate interval overlapping detected activity when retaining source audio, otherwise zero. Reference brightness and motion are frame-weighted across participating references. Rank lexicographically by optional validated mock preference, change of source asset, change of candidate, descending score rounded to six decimals, fewer previously used frames of that candidate, asset ID, original candidate start and candidate ID. These measurements express technical preferences. Semantic relevance is unknown.
4. **Allocate frames.** Consume up to the target length, remaining candidate span and remaining output. Join the remaining continuous span if there is only one candidate left, since splitting it at an unchanged source position would produce an invisible cut. The target is 1–900 frames at 30 fps. The output stays gapless with positive-length, half-open source and timeline intervals. Plan at most 64 CP2-A commands, reserving room for captions, the music bed and required audio edits. This is within TimelineV1's 120-segment limit. If the requested duration exceeds the available media or command budget, show the feasible shorter duration and its cause for review. The checked-in CP3-A example supplies just 18 unique frames. [Short-source fixture](../../contracts/analysis-v1/example.json)
5. **Apply sound and text.** Retain source audio at unity by default. Source mute and linear gain apply to linked audio where present. Optional music uses its registered asset, source offset and gain. With pulse alignment enabled, move an internal boundary to the nearest available detected pulse within two frames of its proposed position, resolving ties toward the earlier pulse. Subtract the music source offset from each eligible pulse. Unknown or exhausted pulse data yields reference pacing. Music plays once, with silence after exhaustion. An opening caption uses the creator's NFC text, 1–160 characters, the existing `demo-bold` font at 48 px, normalized position (500, 750), and frames [0, min(90, output length)). Free-text instructions from analysis or generation are retained with an explicit unsupported-instructions message.
6. **Validate, review, publish.** Resolve every pick through `AnalysisBundle.candidate(asset_id, candidate_id)`. Validate range, contiguous placement, evidence, audio, uniqueness, duration and project binding. Compile to AddClip, linked SetClipMute/SetClipGain, SetMusic and AddCaption. CP2-A evaluates the complete transaction against the project's authorized asset catalog at review and again during publication. Studio displays the proposed sources, frame ranges, origin, evidence, warnings and timing. Approval is a separate action. [Planner and compiler](../../backend/cutback/v2/planning/planner.py)

## Provider boundary and provenance

The public flow uses deterministic reference-guided heuristics. The optional in-process `IntentProvider` interface accepts validated analysis and preferences and returns a closed `EditorialIntent`. It can order candidates, narrow source ranges, attach a categorical evidence-linked intent and optional opening/body/closing role, and propose supported audio or caption preferences consistent with the creator's instructions. IDs, ranges, evidence and eligibility are checked against the authorized pool. Invalid structured data, forged origins, paths, arbitrary commands or effects, inconsistent creator preferences and timeouts discard the entire fixture suggestion. The warning identifies the rejection category and the accepted draft records its deterministic origin. Valid fixture suggestions record `mock_assisted`. The public API has no provider override.

Cuts carry heuristic provenance, their analyzed candidate ID, supporting analysis evidence and the proposal and bundle identity. The planner excludes mocked transcripts and semantic fixture labels from deterministic ranking and captions. The provider-neutral word-span accessor exposes only word intervals from a transcript marked model-inferred. Speech-aware cutting and real inference accuracy remain unqualified. [Provider and wire types](../../backend/cutback/v2/planning/contracts.py)

## Review and publication API

All routes are under `/api/v2/workspaces/{w}/projects/{p}/first-cuts`. Requests use existing paired session, same-origin and workspace access checks. Mutations require editor or owner access, `X-CSRF-Token` and a UUID `Idempotency-Key`. Creation and approval also require a strong `If-Match: "rev-N"`; POST bodies use `application/json`.

| Method and suffix | Body and success response |
|---|---|
| POST collection | `{"analysis_id":"…","bundle_id":"<64 hex>","base_revision":1,"preferences":{}}`. Returns 200, a version-1 proposal and base ETag. |
| GET `/{proposal_id}` | Returns 200 with that actor's complete proposal, all decisions and evidence IDs, private/no-store. |
| POST `/{proposal_id}/approve` | Accepts `{}`. Returns 200 with the immutable TimelineV1 and its new ETag. |
| DELETE `/{proposal_id}` | Discards that actor's pending review. Returns 200 with `{"discarded":true}`, including on repetition. |

Preferences default to 360 frames, profile pacing, original gain 1000, source audio retained, no music, music offset 0 and gain 300, pulse alignment off, empty caption and empty brief. Gain ranges from 0 to 1000. The proposal includes requested duration within preferences, actual and available frames, scoped review/job/bundle/profile identities, pipeline, base revision, planning origin, ordered decisions with source and sequence intervals, evidence, explanations, caption/music settings, unsupported requirements and warnings. Unknown request fields are rejected. [Versioned JSON Schema](../../contracts/first-cut-v1/schema.json) · [Generated TypeScript](../../frontend/src/firstCutV1.ts)

Generation is synchronous with a processing state. Create bodies are limited to 8 KiB and approval bodies to 256 bytes, with a five-second read deadline. Each application instance admits one planning operation at a time, waits up to 250 ms for the lock, and keeps at most 64 reviews for ten minutes. Planning and media hashing use a 15-second time budget. Overload returns 429, timeout 503, invalid instructions 422, oversized requests 413, missing preconditions 428, inaccessible/expired reviews 404, changed identities or an edited project 409, and stale revisions 412. Authentication and membership are checked before receipt lookup.

Only revision 1 is eligible. Studio directs owners of edited projects to create a separate project and register its media. Approval rechecks the base and project, verifies the registry, derivative, source and master identities and hashes the registered original and normalized bytes. CP2-A allocates stable operation-scoped UUIDs, evaluates the command packet and writes the revision and receipt in a single SQLite transaction. An injected failure after revision insertion rolled back publication. The browser accepts the returned revision through the normal Studio session and checks the current project head. Concurrent local edits enter conflict review.

A live creation retry with the same key and same body returns the same proposal. A changed request with that live key gets a conflict. Discard, expiration or restart retires the review URL. Recreating the proposal assigns it a fresh ID. Exact successful approval retries return the committed receipt even after restart or subsequent manual edits. Approving a different review against the old head fails. [Route implementation](../../backend/cutback/v2/planning/http.py) · [Shared publication service](../../backend/cutback/v2/edit_transactions.py)

## Independent qualification

Chromium 156.0.8078.79 created and paired the project `48e904846b9c40ffaa3dd417a4557e7e`. The browser uploaded both 60-frame references, two 240-frame originals and a four-second pulse bed. Analysis yielded three candidates per original and eight pulse frames at 8, 23, 38, 53, 68, 83, 98 and 113. The Studio disabled generation until the reviewer resolved the pacing disagreement. Both proposals requested a 360-frame edit, unity source audio, “I” as an opening caption, music with gain 300 at offset zero and pulse alignment. Both retained the creative brief “Open with a dramatic reveal” and displayed why the planner could only act on structured preferences. The project stayed at revision 1 through both reviews. Analyzed bundle (private cloud evidence) · Rapid review screenshot (private cloud evidence) · Slow review screenshot (private cloud evidence)

| Independently calculated measure | Rapid reference | Slow reference |
|---|---:|---:|
| Requested / generated / available unique frames | 360 / 360 / 480 | 360 / 360 / 480 |
| Valid contiguous original intervals | 60 / 60 | 12 / 12 |
| Intervals with candidate evidence | 60 / 60 | 12 / 12 |
| Unique original footage used | 75% | 75% |
| Duplicate frames / reference frames used | 0 / 0 | 0 / 0 |
| Generated median / mean length in frames | 6 / 6 | 30 / 30 |
| Distance from selected reference median in frames | 0 | 0 |
| Internal cuts within two frames of a detected pulse | 4 / 59 | 0 / 11 |
| Browser Generate click to response, one run | 156.97 ms | 106.32 ms |
| Warm plan and command compilation, median of 25 runs | 1.779 ms | 0.382 ms |

The warm measurement used Python’s monotonic performance counter around `plan` and `transaction` on the parsed, saved bundle after one warm-up run. It excludes media lookup, HTTP and database writes. Each final draft matched the saved proposal. The rapid proposal ID was `cee6649f4bdcb158758b0d048f059c58`. The slow proposal ID was `32bf4619352079f42028056381a72647`. Rapid decisions (private cloud evidence) · Slow decisions (private cloud evidence)

| Saved output | Generated revision 2 | Manually edited revision 3 |
|---|---|---|
| First sequence interval | timeline 0, 30), tone.mp4 [80, 110) | timeline [0, 28), tone.mp4 [82, 110), muted |
| Next interval | timeline [30, 60), quiet.mp4 [0, 30) | timeline [28, 58), quiet.mp4 [0, 30) |
| Decoded frame count / maximum channel error on marker pixels | 360 / 2 | 358 / 2 |
| First clip 440 Hz amplitude | 0.088487 | 0 |
| Music 240 Hz amplitude at 0.25 s and 5 s | 0.064694, 0.000013 | 0.064046, 0 |
| Visible caption / frame range / measured width in half-scale crop | “I” / [0, 90) / 4 px | “WIDE TEXT” / [0, 90) / 147 px |
| Render job ID | `584eee176fc246eb8ed1d18ede6a598b` | `d08629546e7247a8914030cdb7b2a53c` |
| MP4 SHA-256 | `15eb34717d83437cfaa6521cdb98000cb4888ec562bc5951f629d0f1c1390a55` | `8b48974097ac2deb339b4842448c314b78d2fe4699256cc26cd6986050d805e4` |

Revision 2 contains the accepted 12-shot sequence. Revision 3 contains the two-frame trim, mute and caption edit after Studio save and reload. The original export remained retrievable with the same digest. [Generated timeline (private cloud evidence) · Generated MP4 (private cloud evidence) · Generated export screenshot (private cloud evidence) · Edited timeline (private cloud evidence) · Edited MP4 (private cloud evidence) · Edited export screenshot (private cloud evidence)

The evaluator imports neither the planner nor the renderer. It resolves candidate bounds from the saved bundle, counts contiguous eligible intervals and divides by total decisions. Evidence completeness counts decisions that link to an actual candidate observation and contain only known evidence IDs. Utilization counts distinct (original hash, frame) pairs divided by unique available frames. Median pacing distance is the absolute difference between the median generated length and the median observed reference shot length. This measures typical cut duration. Internal pulse alignment counts boundaries within two frames of an observed music pulse after the chosen offset. [Evaluation code](../../scripts/first_cut_evaluation.py)

The authored visual markers identify the source and its 80-frame color block. FFmpeg decoded every output frame for comparison with the expected marker for its source interval. Source-range checks also compared exact integer frame coordinates. Repeated identical pixels within a marker block cannot distinguish individual frames visually. The PCM check measured the 440 Hz source tone and 240 Hz music bed, including silent-source intervals, a manually muted interval, and music exhaustion. The caption check measured white ink per frame and its width before and after the edit. The browser verified a historical timeline read and downloaded the first export again after publishing the manual changes.

## Implementation files

| Files added or extended in this checkpoint | Work |
|---|---|
| `backend/cutback/v2/planning/{__init__,contracts,planner,http}.py` | Closed contracts, optional intent provider, deterministic planner, validation, review cache and authorization |
| `backend/cutback/v2/{api,edit_transactions,projects}.py` | Register routes, share internal first-cut publication and preserve generated lineage |
| `contracts/first-cut-v1/schema.json`, `scripts/planning_schema.py`, `frontend/src/firstCutV1.ts` | Generated review contract and parity checks |
| `frontend/src/editor/{FirstCut.tsx,Analysis.tsx,Editor.tsx,session.ts}`, `frontend/src/mediaApi.ts` | Planning preferences, evidence review, approval and opening the saved timeline |
| `scripts/{cp3b_fixtures,first_cut_evaluation}.py` | Long original footage, independent proposal and MP4 evaluation |
| `backend/tests/{test_first_cut,test_first_cut_api}.py` | Planner, provider faults, media drift, stale approval, atomicity, restart and replay tests |
| `frontend/scripts/{first-cut-browser,check-render-browser}.cjs` | Production Chromium qualification, raw evidence and historical downloads |
| `docs/handovers/CP3-B.md` | Checkpoint verdict and reproduction details |

## Regression results

Commands ran from the checkout root. All exits below are zero. Counts for focused backend suites overlap the full backend result.

| Command | Exit | Observed result |
|---|---:|---|
| `XDG_CACHE_HOME=/workspace/.cache make test` | 0 | 241 backend tests passed in 245.66 s, including 51 planning and API cases. |
| `XDG_CACHE_HOME=/workspace/.cache .venv/bin/python -m pytest backend/tests/test_first_cut.py backend/tests/test_first_cut_api.py backend/tests/test_analysis.py::test_serialized_contract` | 0 | 52 passed in 15.07 s, including both schema checks. |
| `make timeline-contract test-editor test-commands lint build build-v2` | 0 | Frozen contract, 25 editor tests, 51 command tests, 62 focused backend cases including shared command fixtures, Ruff, TypeScript and both production builds passed. |
| `node --test frontend/scripts/check-export-save.mjs` | 0 | 5 save/export tests passed, giving 81 total frontend tests. |
| `node frontend/scripts/check-media-browser.cjs` | 0 | Protected upload, native playback and seek, refresh, restart, isolation and logout. |
| `node frontend/scripts/check-editor-browser.cjs` | 0 | Manual edits, preview, held save, restart and recovery. |
| `node frontend/scripts/check-render-browser.cjs` | 0 | Preview audio and independent revision downloads. |
| `node frontend/scripts/check-render-browser.cjs --commands` | 0 | Command publication through revision export. |
| `node frontend/scripts/check-render-browser.cjs --analysis` | 0 | Deterministic analysis, reload and two verified exports. |
| `CP2B_EVIDENCE=/workspace node frontend/scripts/check-render-browser.cjs --first-cut` | 0 | Two distinct proposals, one approval, manual revision and two independently decoded MP4s. |
| `git diff --check` and `sha256sum contracts/timeline-v1/schema.json` | 0 | Frozen TimelineV1 digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |

The six browser suites ran sequentially with the system Chromium sandbox enabled. Evidence is stored in a sibling directory of the repository in this workspace. To rerun the independent comparison from the checkout, use `.venv/bin/python scripts/first_cut_evaluation.py metrics ../cp3b-browser-p4G6py/bundle.json ../cp3b-browser-p4G6py/proposal-rapid.json`. To check the downloaded edited reel, use `.venv/bin/python scripts/first_cut_evaluation.py decode ../cp3b-browser-p4G6py/revision-3.mp4 ../cp3b-browser-p4G6py/timeline-3.json`.

## Qualification still needed

No authorized non-synthetic footage was supplied. The measured timing, audio, caption and editability results apply to these synthetic inputs. Editorial quality, narrative relevance, real-world cut detection, speech recognition, physical-speaker output and Tamil glyph shaping remain unverified. Exact deduplication covers identical original bytes. Visually similar re-encodes or separate takes can still pass as distinct sources.

**Real-provider qualification.** Before enabling inference, verify provider and account eligibility, media rights and permission to transmit, retention/deletion and billing terms. Test structured output, unknowns, timeout behavior, interval and evidence accuracy and speech timing on rights-cleared examples. The deterministic path and fixture adapter already expose the boundary for these checks.

**CP3-C integration.** A later editing interface can consume the scoped proposal, evidence IDs, saved revision and existing command-preview/commit API. It must reload the current head, preserve manual edits, honor stale ETags and use separate human approval for publication. Expired reviews need fresh generation and review.

**CP4 release qualification.** Run a rights-cleared real-footage evaluation across varied shot changes, motion, music pulses, mixed audio and caption scripts. Qualify representative devices and browsers, preview timing, physical audio, Tamil shaping, concurrency and sustained load at current intake limits. The recorded results cover local private Studio in the Chromium version above.
