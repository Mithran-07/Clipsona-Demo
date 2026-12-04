# CP2-B · Verified MP4 export

**PASS for human review, 30 November 2026.** The production Studio exported two saved revisions through the protected V2 API. Chromium played and downloaded both MP4s. Independent decoding verified the edited picture order, caption intervals and sound.

## Checkout and preflight

The starting checkout was `work` at `4a369f3a58428c35e720869b2941f16f99a469b6`, with CP1-C, CP1-B, CP1-I and CP1-A present as unstaged work. The review covered CP0, prior checkpoint handovers, the V2 revision, access and asset services, the legacy renderer, caption rasterizer and job store, and the Studio editing commands, preview and save coordinator. CP0 and the checkpoint brief called for selective reuse within the existing architecture. The standalone Gemini research was unavailable in the checkout and supplied attachments. The checkpoint brief provided its recommendation to retain the current architecture.

| Preflight command | Result |
|---|---|
| `make timeline-contract` | Exit 0. Both frozen fixtures round-tripped. |
| `XDG_CACHE_HOME=/workspace/.cache make test` | Exit 0. 83 passed in 46.73 s. |
| `make test-editor` | Exit 0. 25 passed. |
| `make lint`, `make build`, `make build-v2` | Exit 0. Ruff, TypeScript and both Vite builds succeeded. |
| `node frontend/scripts/check-media-browser.cjs` | Exit 0. Chromium 156.0.8078.79 reproduced A3 (254,0,0), A8 (0,0,253) and B6 (0,255,2). |
| `node frontend/scripts/check-editor-browser.cjs` | Exit 0. Chromium 156.0.8078.79 saved r8 and restored it as r17, including replay, stale head and session recovery checks. |
| `git diff --check` and `sha256sum contracts/timeline-v1/schema.json` | Exit 0. TimelineV1 SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |

Final HEAD is `4a369f3a58428c35e720869b2941f16f99a469b6` on `work`. The checkpoint changes remain unstaged. The cloud browser runs used host execution to keep Chromium's native sandbox enabled. npm reported an available major-version update during the builds. The repository dependency versions were retained.

| Files | CP2-B changes |
|---|---|
| `backend/cutback/v2/rendering.py` | New typed snapshot compiler, FFmpeg composition, caption rasterizer and output verifier |
| `backend/cutback/v2/render_jobs.py`, `render_http.py`, `migration_002.sql` | New persistent worker, protected routes and immutable job records |
| `backend/cutback/v2/api.py`, `store.py`, `assets/service.py` | Connect worker startup and routes, apply schema migration and reuse byte-range streaming |
| `backend/tests/test_render_jobs.py`, `test_timeline_render.py`, `test_platform_v2.py` | New lifecycle and independent output oracles, plus the additive migration assertion |
| `frontend/src/editor/Exports.tsx`, `Editor.tsx`, `session.ts`, `studio.css`, `frontend/src/mediaApi.ts` | Export UI, protected playback and download, save acknowledgement and render polling |
| `frontend/scripts/check-export-save.mjs`, `check-render-browser.cjs`, `render-download-oracle.cjs`, `render-preview-audio.cjs` | Save coordinator, browser export, independent download validation and signal tests |
| `docs/handovers/CP2-B.md` | Qualification evidence and integration handover |

## Render pipeline

The worker compiles a typed `RenderManifest` from the stored revision and authorized registry. It validates TimelineV1 and compares its asset descriptors to current immutable registrations. For each referenced master it pins the original and normalized hashes, derivative identity, conform transform, normalized file size and FFmpeg build. The job also pins the canonical timeline digest, entire sequence, music and captions, canvas, rate, format, renderer version and caption font. The snapshot digest identifies content independently of the job ID and private paths. The worker verifies normalized hashes and toolchain identity before encoding. A later save can advance the project head while the selected revision renders.

Each segment uses `trim=start_frame=src_in:end_frame=src_out` on the normalized master. Cover scaling and a centered crop produce 720 × 1280 square-pixel frames. The worker checks the size of every raw YUV420 span before appending it to the raw project sequence. The final encode reads that sequence at 30 fps, so the integer frame count is the source of truth. FFprobe verifies the decoded frame count and every presentation timestamp. Each output frame lasts 1600 ticks on the 48 kHz track clock.

A source segment with source range `[a,b)` contributes exactly `[1600a,1600b)` in its conform sample clock. The worker applies the linear gain and pads silent or muted spans to the exact project sample count. The verified PCM music master begins at `1600 × src_in`, runs from project sample zero and pads with silence when exhausted. Mixing is a direct sum with no automatic normalization, followed by per-channel hard clipping to [−1,1] before AAC encoding. The MP4 track duration matches the canonical sample count. The decoded tail can contain up to 1,023 extra samples in the final AAC block. AAC can also reconstruct peaks slightly above full scale.

The installed FFmpeg 7.1.5 has libass. This checkpoint uses Pillow to raster literal caption text, pinning `demo-bold` to DejaVu Sans Bold 2.37 with SHA-256 `a4c5bc453ca281d90ea079e596da7ae0dfeb5777497c29ec254e76d97ff6f890`. The license is installed with `fonts-dejavu-core`. Caption text follows TimelineV1 NFC validation, and the ink is centered at the approved x/y thousandths. The PNG sequence selects each cue for `[start,end)` at 30 fps. Text passes only through Pillow. The fixed font and BASIC layout were qualified for the tested glyphs. Tamil shaping and full multilingual coverage remain unverified.

The final CPU encode uses H.264 with yuv420p, AAC stereo at 48 kHz and MP4 fast start. The worker validates both streams, dimensions, pixel format, presentation clocks, duration and the MP4 box order before publication. Native tab preview remains an approximation of this composition.

A shortened internal manifest example shows the relationship among saved edit, resolved bytes and renderer. The actual manifest holds the full validated TimelineV1 and complete digests.

```json
{
  "job_id": "example_job",
  "timeline_digest": "<canonical TimelineV1 SHA-256>",
  "frame_count": 22,
  "renderer": "timeline-h264/1",
  "ffmpeg": "ffmpeg version 7.1.5-0+deb13u1",
  "timeline": {
    "workspace_id": "w_demo",
    "project_id": "example_project",
    "revision": 2,
    "fps": {"num": 30, "den": 1},
    "canvas": {"width": 720, "height": 1280},
    "sequence": [
      {"asset_id": "source_a", "src_in": 2, "src_out": 6, "start": 0, "end": 4,
       "audio": {"mute": false, "gain_milli": 500}},
      {"asset_id": "source_b", "src_in": 0, "src_out": 12, "start": 4, "end": 16,
       "audio": {"mute": false, "gain_milli": 1000}},
      {"asset_id": "source_a", "src_in": 6, "src_out": 12, "start": 16, "end": 22,
       "audio": {"mute": false, "gain_milli": 1000}}
    ],
    "music": {"asset_id": "bed", "src_in": 2, "gain_milli": 350, "mute": false},
    "captions": [{"text": "I", "start": 2, "end": 10, "x": 500, "y": 750, "size_px": 48, "font_id": "demo-bold"}]
  },
  "masters": {
    "source_a": {
      "path": "<private registered editing master>",
      "sha256": "<normalized SHA-256>",
      "original_sha256": "<original SHA-256>",
      "derivative_identity": "<CP1-B digest>",
      "transform": "edit-conform/1"
    }
  },
  "font": {"id": "demo-bold", "path": "<approved font>", "sha256": "<font SHA-256>"}
}
```

## Protected render API

Under `/api/v2/workspaces/{w}/projects/{p}/renders`, all requests require the local session and an authorized project. Creation requires owner/editor access, an approved local Origin, CSRF and a UUID `Idempotency-Key`. The JSON intake is limited to 4 KiB and five seconds. Only a positive integer revision is accepted. Read access is sufficient for list, status and content. HTTP responses use the established V2 error envelope. An empty revision returns 422 `EMPTY_TIMELINE`. Missing registered media returns a typed conflict, inaccessible revisions return 404 and unfinished content returns 409 `RENDER_NOT_READY`.

| Method and suffix | Request | Result |
|---|---|---|
| POST collection | JSON `{"revision":8}` | 202 with a job record. Reusing the same key and revision returns that job's current state. Using the same key for a different revision returns 409. |
| GET collection | Optional `limit` (1–50) and `cursor` | 200 with `items` ordered newest first and a nullable `next_cursor`. |
| GET `/{job_id}` | — | 200 with the job record. |
| GET or HEAD `/{job_id}/content` | Optional single byte range and `download=true` | 200 or 206 for a completed artifact. Invalid ranges return 416. HEAD sends metadata without bytes. Download adds an attachment filename such as `clipsona-r8.mp4`. |

Each job record contains `id`, `workspace_id`, `project_id`, `revision`, `timeline_digest`, `snapshot_digest`, `state`, `created_at`, nullable `started_at` and `finished_at`, nullable `error_code`, and nullable `output` and `content_url`. Only completed jobs return output metadata, including dimensions, frame rate and count, duration, codecs, channels, pixel format, sample rate, expected and decoded audio samples, fast-start status, bytes and SHA-256. The API exposes the safe content URL without filesystem paths or private asset keys.

The database migration adds a job table to the existing V2 SQLite database. Job creation and its idempotency receipt commit together. Matching active snapshots reuse the same worker job. Matching complete artifacts can be reused. A distinct request gets 429 while one job is queued or running. A failed job can be retried by creating a new request. The worker holds a database-scoped filesystem lock, encodes into private staging and verifies the output before rename. It has a 180-second deadline and an 80 MiB output cap. At the 900-frame limit the two audio lanes and raw video take up to 1,267,200,000 bytes of scratch, plus the encoded output, a small caption raster set and a 96 MiB free-space reserve. The worker admits up to 2,048 history entries and reserves room against an 8 GiB completed-output cap per database. Download authorization requires the persisted completed state. Abrupt API loss stops the isolated worker group and recovery marks abandoned running jobs failed. A queued job can run after restart. Completed jobs and their immutable source revisions remain available.

## Studio and preview

Start `make api-v2` and `make web-v2` from the checkout, then open the editor at `http://127.0.0.1:5173/editor.html`. Pair with a one-use code from `make pair-v2`. For the production build use `make build-v2` and `make preview-v2`.

**Export MP4** waits for the intended edit to be acknowledged by the existing save coordinator. It uses the full-document PUT, strong ETag and frozen save retry packet when necessary. A new render request contains only the accepted revision number. If a save conflicts or the edit changes before the intended content is acknowledged, Studio reports the issue. A lost render-creation response can be retried with the same key and revision. The export history displays the actual queued, running, failed or completed job state. Completed jobs show measured output metadata, a native protected MP4 player and **Download MP4**.

The earlier media fixtures retain their original proxy bytes. The CP1-B encode uses x264 with a maximum GOP of 30. In seven retained video proxies, ffprobe reported two B-frame reorder slots, time base 1/15360, 512 ticks per presented frame, lengths of six or twelve frames and keyframes at frame zero or frames zero and six. That verifies the 30 fps conform clock on these sources. Longer-GOP cut accuracy remains unverified. The registered proxies were retained.

## Independent render qualification

The backend oracles decode the MP4 through a separate FFmpeg process and use ffprobe, pixel sampling and PCM analysis. Timing checks include every frame's decoded PTS and both track durations. They check these representative boundaries and signals.

| Measurement | Observed result |
|---|---|
| Original fixture order | f0 red (252,0,0), f6 blue (0,0,253), f12 green (0,254,0) |
| Edited fixture order | f0 green, f3 blue, f4 red, f8 blue, f11 green, in a 17-frame mixed-span export. The suite checks every frame through repeated assets, replacement, a one-frame selection and the complete six-frame source. |
| Portrait cover and rotation | Landscape A's four output corners were red and its source corner marker was cropped. Rotated input retained the expected lower-left white (253,253,253) and upper-left red (252,0,0). VFR-derived spans used the conformed frame clock. |
| Caption visibility and content | `IIII` and `WWWW` matched independently generated glyph masks with IoU 0.9474 and 0.9322. Adjacent intervals were 1,3) and [3,5). Frames 0 and 5 were blank. |
| Source order, gain and mute | Reordered peaks 1320 Hz then 439 Hz. RMS 0.0623648 at unity, 0.0308198 at half, 0 for both silent source and explicit mute. Signal edges at samples 14,400, 24,000 and 43,200 matched the video boundaries at the test's 120-sample analysis resolution. |
| Independent music | Mixed 440 Hz source amplitude 0.08788 and 880 Hz music amplitude 0.08826. Half-gain music amplitude 0.04419 and muted 880 Hz about 9.75 × 10⁻⁸. The exhausted bed measured zero RMS. An offset fixture yielded 882 Hz then 1760 Hz at the intended positions. |
| Over-full-scale mix | Pre-clamp peak 1.07208, decoded AAC peak 0.96574. RMS error 0.03716 versus independently clamped PCM and 0.05452 versus the unclipped input. The decoded clipping harmonic amplitude 0.01733 was close to the independent hard-clamp expectation 0.01836. |
| Edit and clock | A 17-frame export was 0.566667 s, 27,200 timeline sample frames and 27,648 decoded AAC sample frames. One-frame silent output had exactly 1/30 s of presented audio. |
| Encode and verify wall time | 1–36 frame fixture exports took 0.336–2.239 seconds in the focused run. The ad hoc 900-frame stress rendered three reused 300-frame spans in 7.350 seconds. It produced 30.000 s, 1,440,000 effective audio samples and 84,121 output bytes. These figures describe synthetic fixtures. |

Browser preview's per-element decoded audio came from Web Audio analyser samples taken during native playback. Source/mix foundation and bus measurement are separate from the renderer's decoded export verification. Preview gain and mute matched within the suite's tolerance. Preview can still buffer around cuts, and the native preview mix was not qualified against the authoritative pre-AAC hard clamp. Physical speaker output, Tamil glyph shaping and frame-locked real-time preview remain unverified.

## Production browser and artifacts

Chromium 156.0.8078.79 used the real private API and production Studio build. The browser qualified pairing, uploads, trim, split, reorder, caption changes, source gain and mute, music offset and gain, save and reopen. It exported r4, recovered its lost creation receipt by replaying the same UUID and revision, then exported the new edit as r5. It played and downloaded both MP4s and rechecked both protected artifact digests after r5. Logout revoked artifact access.

The final test project was `853cb14ea25841a48258a6349d84049f`. Both outputs were 720 × 1280, 30 fps, 22 decoded frames, 0.733333 s, H.264 yuv420p and AAC stereo at 48 kHz with fast start. Both presented 35,200 audio sample frames, with 35,840 decoded sample frames including AAC tail. The job durations below run from worker start to verified publication.

| Revision | Job ID | Bytes | Job duration | Evidence |
|---|---|---|---|---|
| r4 | `8468d42d9db441e48fecbf3f3329b1e7` | 24,881 | 3.643 s | [MP4 (private cloud evidence) · Studio screenshot (private cloud evidence) |
| r5 | `24fc189b740c4562b7656aaaa5fe7b9f` | 31,350 | 1.844 s | MP4 (private cloud evidence) · Studio screenshot (private cloud evidence) |

The download oracle checked every color frame. At boundaries, f3 was red (253,0,0), f4 and f15 were green (0,254,0), and f16 was blue (0,0,254). Caption ink appeared only in 2,10), centered near (360,960), and widened from 8 px to 294 px when the edit changed from `I` to `WIDE TEXT`. In r4 the red clip's 440 Hz amplitude was 0.04411 versus 0.08743 in the blue clip. In r5, muting red reduced 440 Hz to below 0.000001 while the 880 Hz bed remained about 0.03089. The green clip had no linked audio, and the exhausted bed interval measured zero RMS. The artifact manifest contains the checksums, snapshot revision associations, raw measurement summaries and screenshot names. [Evidence manifest (private cloud evidence) · Reopened project (private cloud evidence)

The browser's independent native preview probe measured 430.664 Hz for source A and 882.861 Hz for music using 21.53 Hz analyser bins. Source RMS was 0.063234 at unity and 0.031609 at half. Music RMS was 0.063157 at unity and 0.031544 at half. Both mutes and silent source B measured zero across the sampled native playback windows. Protected proxy probes independently measured 12, 12, 6 and 12 frames for A, B, the short source and VFR-derived conform, respectively, all with exact 30 fps presentation steps.

## Regression and failure verification

| Final command | Result |
|---|---|
| `make timeline-contract` and `sha256sum contracts/timeline-v1/schema.json` | Exit 0. TimelineV1 and golden fixture contract preserved. |
| `XDG_CACHE_HOME=/workspace/.cache make test` | Exit 0. **98 passed in 124.81 s**, including 83 existing backend tests and 15 new render tests. |
| `make test-editor` | Exit 0. 25 passed. |
| `node --test frontend/scripts/check-export-save.mjs` | Exit 0. Five save-to-export tests passed. |
| `make lint`, `make build`, `make build-v2` and `git diff --check` | Exit 0. Ruff, TypeScript and both production builds passed. npm reported a pending major update. |
| `XDG_CACHE_HOME=/workspace/.cache .venv/bin/python -m pytest -q -s backend/tests/test_timeline_render.py` | Exit 0. Seven independent oracle cases, 12 generated MP4s. |
| `XDG_CACHE_HOME=/workspace/.cache .venv/bin/python -m pytest backend/tests/test_render_jobs.py` | Exit 0. Eight cases passed in 36.34 s. |
| `node frontend/scripts/check-media-browser.cjs`, `node frontend/scripts/check-editor-browser.cjs` | Exit 0. Both prior sandboxed Chromium suites passed. |
| `CP2B_EVIDENCE=/workspace node frontend/scripts/check-render-browser.cjs` | Exit 0. Chromium 156.0.8078.79 verified the production workflow, native preview signals, replay and two decoded downloads. |

Lifecycle cases covered simultaneous render requests, historical snapshots while the head advanced, lost-creation replay, access denial, foreign and missing media, publication failure preserving prior MP4s, process timeout, abrupt parent termination, database busy recovery, restart, range streaming and the v1-to-v2 migration. An additional renderer check rejected changed master bytes, changed font bytes and an elapsed deadline without creating an output.

## Next checkpoint

The render job boundary accepts a saved revision ID and resolves the snapshot on the server. A draft from a future AI or command workflow can use this same boundary after validation and revision publication. A failure in a draft or subsequent edit leaves this saved render addressable by its project, revision and job.

A future server-side command engine should preserve the semantics in `frontend/src/editor/commands.ts`. Apply each command to an authorized, immutable base revision with a strong ETag. Resolve asset IDs to trusted registry descriptors. Validate the complete result before committing an immutable revision and its idempotency receipt. Use a shared golden and negative fixture set to compare server and optimistic browser behavior.

| Editor operation | Semantics to preserve |
|---|---|
| Add, trim, move, delete | Integer, half-open conform intervals. Recompute the gapless prefix starts and ends from source lengths. Permit an empty edit. Enforce the frozen duration and item caps. |
| Split | Convert the interior project frame to a source frame. Keep the left ID, allocate a stable right ID and preserve the linked audio settings. New right-hand provenance uses its ID. |
| Replace and clip audio | Preserve the segment ID and duration and reject an insufficient registered source. Respect source audio presence, mute and linear gain. |
| Caption and music | Caption text is NFC and its time remains absolute. Shortening trims or removes out-of-bounds cues with a warning. Music runs from its source offset against global project time. |
| Undo, redo and reconciliation | Undo includes ripple effects on captions and audio. An invalid command preserves local state and history. Reconcile against the accepted immutable revision, preserve server-owned metadata and provenance, and require deliberate conflict resolution when the base changes. |

Transient selection, playhead, scrub and viewport state stay in the browser. The user can keep editing during a render. Render evidence and download remain associated with the earlier rendered revision.
