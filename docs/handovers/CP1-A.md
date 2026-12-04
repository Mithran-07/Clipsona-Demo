# CP1-A · Private manual video editor

**PASS for human review, 30 November 2026.** The V2 editor creates and reopens authenticated projects, uploads registered media, edits and previews the canonical sequence, and saves immutable server revisions. The browser qualification ran against the production V2 build with Chromium 156.0.8078.79, the same-origin Vite proxy, Uvicorn, SQLite and FFmpeg.

## Checkout and change inventory

Branch `work` at `4a369f3a58428c35e720869b2941f16f99a469b6`. CP1-C, CP1-B and CP1-I were present as unstaged work at preflight. The index is empty of staged changes. Applicable source, launch profiles, fixtures and the CP0 editor specification were reviewed before implementation.

| File | Responsibility |
|---|---|
| `frontend/editor.html`, `frontend/src/editor/main.tsx` | Dedicated V2 entry, pairing, authorized workspace and project navigation |
| `frontend/src/editor/commands.ts` | Deterministic TimelineV1 commands, validation, prefix sums, bounded history and server-field reconciliation |
| `frontend/src/editor/session.ts` | Serialized saves, debounce, frozen replay, conflict review and restore |
| `frontend/src/editor/Editor.tsx`, `Library.tsx`, `Monitors.tsx`, `Inspector.tsx`, `Timeline.tsx`, `studio.css` | Editor surfaces and interaction |
| `frontend/scripts/check-editor.mjs`, `check-editor-browser.cjs` | Editing-engine and real production-browser qualification |
| `frontend/src/mediaApi.ts` | Added typed V2 listing, timeline, save and history methods |
| `frontend/vite.config.ts`, `Makefile`, `.gitignore` | Separate private V2 build and launch profile |
| `docs/handovers/CP1-A.md` | Review evidence and renderer handoff |

The existing legacy dashboard still builds to `frontend/dist`. V2 builds to `frontend/dist-v2` and uses CP1-C's TimelineV1, revision and session endpoints and CP1-I's protected media routes. The frozen schema is version 1 with SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. All backend tests passed.

## Local launch

Run `make api-v2` and `make web-v2` in separate terminals, then open `http://127.0.0.1:5173/editor.html`. Run `make pair-v2` against the same database and enter its one-use code. Create a project under the authorized workspace. To qualify the production build, use `make build-v2` and `make preview-v2` in place of `make web-v2`. The ports are loopback only. The CP1-I harness is still available at `/media.html` in development mode.

Choose one rights-confirmed media file at a time. `Preparing media…` covers upload and normalization. Asset IDs disambiguate duplicate labels. Retrying the same file and metadata uses the same upload key, while changing a file or field starts a new operation. Sessions use the relevant HttpOnly cookie and in-memory CSRF value. The URL fragment carries workspace and project IDs for reopening.

## Editing and preview

The project document is the same full TimelineV1 JSON used by the API. Add inserts at the selected boundary. Trim and replace validate against the registered asset's decoded frame count. Split keeps the left clip ID, generates a stable right clip ID and applies manual provenance to the new clip. Reorder and delete recompute contiguous positions. Basic drag reorder and the selected clip's trim handles use the same commands as the explicit buttons and numeric fields. Trim handles appear when the selected block is wide enough. Undo and redo retain up to 50 editing snapshots, including caption and audio state. Reopening starts a new local history. The server owns its revision envelope, registry descriptors and provenance.

Project and source intervals use integer, half-open 30 fps coordinates. At project frame `f`, the active clip's preview seeks to `(src_in + f - start) / 30` seconds. Native media drives the playhead while playing. A source change detaches the old handlers and waits on the active video. The player pauses at the final project frame and surfaces unavailable previews. A six-frame clip can display indices 0–5. The source monitor exposes in/out separately from the source seek position. The browser uses conform timing and leaves unknown original timestamps unspecified.

Captions have absolute project times, NFC text, contract position and size, the `demo-bold` font ID and nonoverlapping cues. Shortening the video clips or removes out-of-range cues with a warning. Undo restores the affected cues. The viewer displays the active caption using browser typography.

Clip gain and mute control the native video element. A silent source disables the linked audio controls. Music is a single native audio element with 0–1000 linear gain, mute and source offset. It follows program time, pauses across buffering and ends at its source boundary without looping. The browser measured a nonzero decoded music signal and checked clip element gain and mute against the UI. Gain ratios, mute attenuation, export waveform parity and the audible result on a physical device are unverified. Preview transitions can buffer, the next video is not preloaded, and frame-locked cut timing was not qualified.

## Saves, retry and history

A 750 ms debounce or **Save now** submits the complete document with the strong ETag and a fresh UUID. One request runs at a time. An ambiguous failure freezes the byte-identical body, key and `If-Match` until the user retries. After success the editor checks the server head because a replay can return an accepted historical revision. Pending local content is reconciled against the accepted revision, taking its server-owned envelope and provenance before the next request. Edits made while a save is running remain visible and save against the newly acknowledged ETag.

On 412 or a superseded replay the editor pauses autosave and keeps local edits during review. The operator can load the newer server document or explicitly save the local edit over the reviewed revision using the newer ETag. A session expiry during save offers local re-pairing. The current editing session keeps its pending save packet in memory. A full refresh recovers the saved head. Project navigation warns about pending local edits. History uses server revisions, supports inspecting the canonical document, and restores the selected revision as a fresh revision.

## Executed checks

| Command from the checkout root | Result |
|---|---|
| Preflight `make timeline-contract`, `XDG_CACHE_HOME=/workspace/.cache make test`, `make lint`, `make build` | Exit 0 throughout. 83 backend tests passed in 38.34 s. |
| Preflight `node frontend/scripts/check-media-browser.cjs` | Exit 0. Chromium 156.0.8078.79 measured A3 (254,0,0), A8 (0,0,253) and B6 (0,255,2), with pairing, ranges, restart, isolation and logout. |
| Final `make timeline-contract` and `sha256sum contracts/timeline-v1/schema.json` | Exit 0. Contract fixtures round-tripped and the schema digest matched. |
| Final `XDG_CACHE_HOME=/workspace/.cache make test` | Exit 0. 83 passed in 42.40 s. |
| `make lint`, `make build`, `make build-v2`, `git diff --check` | Exit 0. Ruff, TypeScript, legacy build and V2 production build succeeded. npm printed its optional major-version update notice. |
| `make test-editor` | Exit 0. 25 passed, covering required commands, invalid edits, frame limits, captions, gain, provenance and fixture compatibility. |
| `CP1A_EVIDENCE=/workspace/cp1a-evidence/final node frontend/scripts/check-editor-browser.cjs` | Exit 0. Chromium 156.0.8078.79 completed the production editor workflow, persistence and conflict scenarios, and captured 11 screenshots. |
| Final `node frontend/scripts/check-media-browser.cjs` | Exit 0. Chromium reproduced the three CP1-I marker values and passed pairing, native playback, restart, isolation and logout. |

Both browser suites require Playwright, codec-capable Chromium (optionally set `CHROMIUM_PATH`), and free ports 5173 and 8000. The managed cloud run used host execution to keep Chromium's native sandbox enabled. The scripts use fresh databases, generated CP1-B fixtures and private local browser sessions.

## Browser interaction evidence

The browser exercised the 20 requested integration scenarios through real controls and the API. The test delayed one real committed response, dropped another after commit, then verified the exact replay. It forced a stale write using a separate client, preserved the unsaved UI state during conflict and verified the accepted revision against the API. The latest seek won after 20 rapid scrubs between sources, and the left arrow moved one frame. The browser also reopened through the project dashboard, recovered a pending save through re-pairing after a forced session expiry, and tested opening revision history and restoring a historical document, drag reorder, pointer trim, missing preview handling and access denial on logout. The program player verified red, blue and green seeks before editing, then decoded blue at project frame 2 after trimming A to source frame 6 and green after reordering. The program transitioned across clip boundaries and paused at the project's end. A second viewport at 1100 px verified the compact monitor switch and fitted the editor width.

The screenshots and revision manifest are under `/workspace/cp1a-evidence/final/`. The manifest identifies the project and exact server revision at each screenshot. Source playback was observed through an advancing native clock before seeking and capturing the paused frame.

| Evidence | Server revision |
|---|---|
| Registered library and native source A preview | r1 |
| Two assembled clips, B displaying green | r2 |
| Out-of-range source in rejected | r2 |
| Trimmed A displaying blue at project frame 2 | r3 |
| Split A at project frame 3 | r4 |
| Reordered A/B/A sequence | r5 |
| Undo and redo of the reorder | r6 and r7 |
| Edited caption and audio settings, saved and reopened after process restart | r8 |
| Local edit preserved during stale revision review | r12 |

The final qualification project was `83fac4becbcc44ab8eec4376d1147a6f`. Revision r8 matched the API document byte-for-field after a page refresh and an API restart. Restoring r8 produced r17, and a separate historical read returned the original r8. The Web Audio probe measured a peak of 0.0319 and first observed music playback at 0.0859 seconds, consistent with the two-frame source offset.

The time delay and connection loss were injected at the browser transport boundary of real requests. Initial qualification runs exposed overly strict dropdown and populated textarea selectors and a test interception rule that also matched the independent writer. The final run used visible controls and a separate Playwright HTTP client for the concurrent write.

## CP2 handoff and scope

- Open future drafts as TimelineV1 in the existing editor. Preserve stable element IDs, complete verified MediaRefs, and server-origin provenance. Use the same strong ETag, full-document save and immutable revision endpoints.
- Render a pinned server revision and its authorized registry assets. Resolve private normalized variants by the workspace, project and asset IDs. Check renderability and asset identity before work starts. Preserve previous revisions and outputs during retries or edits.
- Trim by exact 30 fps half-open intervals and produce the 720 × 1280 cover composition. Use `1,600` 48 kHz sample frames per video frame. Apply linked gain, mute and silence padding for silent clips, then mix the music offset and gain through the end of its source. Rasterize approved caption bounds and its pinned font against the output canvas.
- Keep render job identity tied to the immutable revision, verified asset digests and render settings. Qualify the decoded export against known marker frames and full audio waveform checks before surfacing a result.

Deferred for later authorization are AI-to-TimelineV1 conversion, rendering and export, Gemini, Brand DNA, BrandGuard, subscriptions, payments, XML, additional compositing, advanced color or transitions, public deployment and B2C onboarding.
