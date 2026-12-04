# CP1-I · Private browser media integration

**PASS for human review, 29 November 2026.** A paired Chromium browser created a manual project, uploaded two videos with the same filename and one music file, played all three through the project's protected preview URLs, and recovered the same three asset IDs after restarting the API. The backend suite passed all 83 tests. The browser's decoded marker measurements and the reproducible commands appear below.

## Checkout and scope

Branch `work`, HEAD `4a369f3a58428c35e720869b2941f16f99a469b6` at preflight and handover. The checkout contained CP1-C and CP1-B as unstaged changes. Preflight covered the CP0 specification, both handovers, the V2 access, project, timeline, database and media implementations, frontend helpers, launch profiles and fixtures. The baseline passed 61 tests. The index is empty of staged changes. All checkpoint work is local.

| Files added by CP1-I | Responsibility |
|---|---|
| `backend/cutback/v2/media_http.py` | Bounded multipart admission, upload receipts, protected GET and HEAD, startup recovery |
| `backend/tests/test_media_http.py` | 22 HTTP, parser, concurrency and recovery cases |
| `frontend/src/mediaApi.ts` | Typed session, project, upload, listing and preview helpers for CP1-A |
| `frontend/media.html`, `frontend/src/mediaHarness.ts` | Pairing, project creation, upload and native media controls |
| `frontend/scripts/check-media-browser.cjs` | End-to-end browser qualification with freshly generated CP1-B fixtures |
| `docs/handovers/CP1-I.md` | Integration contract and qualification results |

| Prior files modified by CP1-I | Change |
|---|---|
| `backend/cutback/v2/api.py`, `backend/cutback/v2/access.py` | Attach media routes, share the CP1-C error envelope with admission checks, send range and backoff headers |
| `backend/cutback/v2/assets/service.py` | Optional receipt lookup and insert within existing worker and publication boundaries |
| `frontend/vite.config.ts`, `Makefile` | Loopback V2 harness target and same-origin API proxy |

CP1-I uses the existing project registry, worker, storage layout, migrations and TimelineV1. Asset upload leaves the project's head revision alone. Timeline saves and restores retain their existing revision and ETag checks. The legacy API, generation pipeline and dashboard keep their original entry points. See the [platform handover](../CP1-C.md) and [media-engine handover](CP1-B.md).

## Local launch and pairing

1. From the repository root, start `make api-v2` and `make web-v2` in separate terminals. Use the private browser page at `http://127.0.0.1:5173/media.html`. Both services bind to loopback. The V2 Vite profile proxies `/api/v2` to port 8000, disables CORS and confines filesystem serving to the frontend root.
2. Run `make pair-v2` from the same checkout and with the same database setting as the API. Paste the one-use code into the page within five minutes. Pairing sets an eight-hour HttpOnly, SameSite=Strict cookie scoped to `/api/v2`. Keep the same hostname throughout.
3. Create a manual project, select one local file, select its kind, confirm rights and upload. Click the asset label to open its native player. The project ID in the URL fragment lets a refresh recover the session and list. Sign out revokes the session.
4. To generate examples by hand, follow the fixture command in [CP1-B](CP1-B.md#source-clock-media-and-evidence) and select files from its generated `inputs/` directory. The automated browser check generates and uploads its own originals.

## CP1-A HTTP contract

Use the exported functions in [mediaApi.ts](../../frontend/src/mediaApi.ts). All paths are relative to the current local origin. The API derives the actor from the cookie. Workspace membership and the workspace/project relationship are checked on each operation. Owners and editors may upload. Viewers may read. Each content request checks the asset's registration in that exact project.

| Call | Request and result |
|---|---|
| `pair(code)` | `POST /api/v2/session` with JSON `{"code":"<one-use code>"}`. Returns user, CSRF token and expiry. |
| `recoverSession()`, `logout(csrf)` | `GET /api/v2/session` recovers the current token. `DELETE /api/v2/session` with CSRF returns 204. |
| `createProject(w, name, csrf, key)` | `POST /api/v2/workspaces/{w}/projects` with JSON `{"name":"Browser media","mode":"manual"}`, CSRF and a fresh UUID key. Use the returned project ID. The seeded local workspace is `w_demo`. |
| `uploadAsset(w, p, file, kind, rights, csrf, key)` | `POST /api/v2/workspaces/{w}/projects/{p}/assets`. The multipart parts are one `file`, one `kind` (`video` or `music`) and one `rights_confirmed` with the literal value `true`. Send `X-CSRF-Token` and a UUID `Idempotency-Key`. The browser provides the boundary and Origin. |
| `listAssets(w, p)` | `GET /api/v2/workspaces/{w}/projects/{p}/assets?limit=50`. The helper follows `next_cursor` to exhaustion. Store the complete returned MediaRef and use its ID for edits and previews. |
| `previewURL(w, p, a)` | Returns `/api/v2/workspaces/{w}/projects/{p}/assets/{a}/content?variant=proxy`. Assign directly to a same-origin video or audio element's `src`. The cookie authenticates GET and HEAD. |

For example, given a selected browser File, an authenticated session and a manual project, this sends the exact upload request. Retain the generated key for the lifetime of this upload, including an ambiguous outcome.

```ts
const key = crypto.randomUUID();
const body = new FormData();
body.append("file", selectedFile, "take.mp4");
body.append("kind", "video");
body.append("rights_confirmed", "true");
const response = await fetch(`/api/v2/workspaces/${workspace}/projects/${project}/assets`, {
  method: "POST",
  credentials: "same-origin",
  headers: { "X-CSRF-Token": session.csrf_token, "Idempotency-Key": key },
  body
});
```

Both a fresh upload and a successful replay return HTTP 201 with this shape. IDs in the examples are illustrative. Dimensions refer to the verified master. Music uses null dimensions.

```json
{
  "asset": {"id":"3171362f703d4b13a6c99b0f138aef47","kind":"video","label":"take.mp4","registry_version":1,"frame_count":12,"has_audio":true,"width":96,"height":64},
  "preview_url":"/api/v2/workspaces/w_demo/projects/p_example/assets/3171362f703d4b13a6c99b0f138aef47/content?variant=proxy"
}
```

Listing that project with one asset returns HTTP 200.

```json
{
  "items":[{"id":"3171362f703d4b13a6c99b0f138aef47","kind":"video","label":"take.mp4","registry_version":1,"frame_count":12,"has_audio":true,"width":96,"height":64}],
  "next_cursor":null
}
```

**Formats and bounds.** CP1-B probes the bytes. Video accepts single-stream 8-bit 4:2:0 SDR H.264 in the supported MOV/MP4 family, with optional supported mono/stereo audio. Music accepts audio-only AAC or supported 16/24/32-bit little-endian integer PCM in the accepted containers, including WAV. Supported audio sample rates are 8–96 kHz. CP1-B also enforces decode-work, duration, dimension and output limits. Current upload limits are 200 MiB of file data, 64 KiB of multipart overhead, 8 KiB of part header text, 64 bytes per text field, and 90 seconds for reading the body. The byte counters cover chunked transfers. Two requests per API process may hold upload slots, with one normalization worker per database. Project storage is capped at 2 GiB and 64 assets, workspace storage at 8 GiB.

**Progress.** The call remains pending during transfer, validation, normalization and publication. Show an indeterminate processing state until the 201 arrives. The API provides one final result. Transfer completion alone cannot mark an asset ready.

**Errors.** An unauthorized write can return `403 {"error":{"code":"CSRF","message":"csrf","fields":{},"request_id":"<request id>"}}`. A changed replay returns `409 {"error":{"code":"KEY_REUSED","message":"key reused","fields":{},"request_id":"<request id>"}}`. Additional cases include 401 for missing/expired sessions, 403 for foreign Origin or viewer writes, 404 for inaccessible project/workspace/asset, 408 for upload timeout, 413 for size or quota, 415 for unsupported format, 422 for malformed media or missing rights, and 409 MEDIA_UNAVAILABLE for missing registered bytes. A busy parser or worker returns 429 with `Retry-After: 1`. Storage errors may return 503 or 507. The typed helper exposes HTTP status and the server's error code.

## Publication, retry and recovery

Admission checks the session, Origin, CSRF, membership and write access before multipart parsing. The route passes the bounded spool to CP1-B in a thread pool. Under the worker's filesystem lock, CP1-B computes SHA-256 while copying the original into its owned staging directory. The HTTP receipt is scoped by workspace, authenticated actor, project-specific operation and UUID. Its fingerprint includes the original digest, kind, normalized display label (basename, Unicode NFC, trimmed) and confirmed rights.

The optional service hook checks a receipt before encoding. It revalidates the session and write access on replay and at publication. Successful replay returns the original asset and protected URL. A different digest, kind or label under the same key conflicts. A different key represents a new upload and can legitimately create another asset with the same filename.

FFmpeg runs outside a SQLite write transaction. The short publication transaction inserts both the asset and its receipt into the existing CP1-C tables, renames the synced files, syncs the parent and commits. A concurrent contender can receive 429. Retry after backoff with the same key, bytes and metadata. Use the same rule after a lost response or recoverable storage failure. A 409 KEY_REUSED requires resolving the conflicting intent before submitting another operation. The helper performs retries only when its caller invokes it again. A client that needs retry recovery across page reloads must retain the original key and reselect the same bytes.

Parser spools close on completion, rejection or interruption. Failed normalization leaves no successful receipt. A forced commit failure after file rename rolled back both rows, removed the unregistered files and allowed the same key to succeed. Startup runs CP1-B recovery under its worker lock. It protects every registered storage key, including assets used by historical revisions, and removes only specifically named, engine-marked, unregistered directories. The lost-response test discarded the first result and replayed after recreating the app. The browser test independently restarted the API process.

## Protected streaming

GET and HEAD accept `variant=source|normalized|proxy`, defaulting to proxy. Each call uses the existing scoped stream and resolver. Video master and proxy use `video/mp4`. Music master uses `audio/wav` and music proxy uses `audio/mp4`. Source MIME follows the probed container. Successful responses carry `Accept-Ranges: bytes`, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, `Cross-Origin-Resource-Policy: same-origin` and the exact content length.

| Verified request for an N-byte asset | HTTP result |
|---|---|
| GET without Range | 200, N bytes. Source response matched the uploaded bytes. |
| GET with `bytes=0-99` | 206, first 100 bytes and `Content-Range: bytes 0-99/N` |
| GET with `bytes=400-` or `bytes=-23` | 206, bytes from offset 400 or the final 23 bytes respectively |
| HEAD with and without a valid Range | Same status, length and range headers as GET, empty body |
| GET with an unsatisfiable or multiple range | 416 and `Content-Range: bytes */N` |
| GET with unknown variant or missing registered preview | 422 INVALID_VARIANT or 409 MEDIA_UNAVAILABLE |

## Frame mapping and browser evidence

A TimelineV1 segment covers project frames `[start,end)` and conform source frames `[src_in,src_out)`. For a playhead inside the segment, seek to `(src_in + playhead - start) / 30` seconds on the asset's proxy. For example, a segment starting at project frame 20 with source in-point 6 seeks to source frame 8 at project frame 22. Use the original timestamp mapping only when CP1-B verified it. Preserve unknown timestamps as unknown.

| Registered fixture | Reproduction and observed evidence |
|---|---|
| Six-frame short | Use `[0,6)` for 0.2 seconds. Index 5 is the last displayed frame. CP1-B saves this interval in an actual revision. |
| Source A, 12 frames | Red in `[0,6)`, blue in `[6,12)`. Chromium decoded center RGB (254,0,0) at 3/30 s and (0,0,253) at 8/30 s. The registered descriptor reports source audio. |
| Source B, 12 frames | Another upload named `take.mp4` received a different ID. Native playback advanced and frame 6 yielded RGB (0,255,2). `has_audio=false` allows CP1-A to disable linked source audio controls. |
| VFR | CP1-B's six decoded source instants produce twelve conform frames. Their mapped original timestamps on a 30 Hz scale are `[0,1,1,3,4,4,4,4,4,9,9,11]`. For example, seek conform index 8 at 8/30 s, whose mapped source time is 4/30 s. |
| Music | The registered half-second 880 Hz fixture covers `[0,15)`. At 48 kHz there are 1,600 sample frames per project frame, 24,000 total. Its audio element loaded the protected AAC preview and advanced its native playback clock. |

The browser run used sandboxed headless Chromium **156.0.8078.79**, the real Vite proxy, Uvicorn, SQLite and FFmpeg. It checked native play, seek completion and decoded pixels, refreshed the project, restarted Uvicorn against the same database, recovered all three IDs, and fetched a 206 range. Requests for a sibling project and a real foreign workspace returned 404. Anonymous and post-logout requests returned 401. Playback ran muted. The measured marker regions qualify these fixtures in this browser. Frame-locked display and audible output were outside this measurement.

## Verification record

| Command from repository root | Observed result |
|---|---|
| Preflight `make timeline-contract`, `XDG_CACHE_HOME=/workspace/.cache make test`, `make lint`, `make build` | All exit 0. 61 backend tests passed in 32.39 s. |
| `make timeline-contract` and `sha256sum contracts/timeline-v1/schema.json` | Both exit 0. Schema version 1, SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |
| `XDG_CACHE_HOME=/workspace/.cache make test` | Exit 0. **83 passed in 39.02 s** including the 61 prior tests and 22 CP1-I cases. |
| `make lint`, `make build`, `git diff --check` | All exit 0. Ruff, TypeScript and the existing Vite production build succeeded. The private harness runs through its own development launch target. |
| `node frontend/scripts/check-media-browser.cjs` | Exit 0. Real playback results above. Requires Node with Playwright available, a codec-capable Chromium executable (override with `CHROMIUM_PATH`), and free loopback ports 5173 and 8000. The cloud run used host execution to allow Chromium's native sandbox to initialize. |

Backend coverage includes denial before body parsing, missing rights, unsupported media, declared and chunked size limits, excess multipart overhead, truncated and disconnected streams, timeout, outstanding upload slots, busy-worker concurrency, content/metadata conflicts, failed publication, lost-response replay, all three variants, byte ranges, missing media and revoked access. Earlier cases continue to exercise CP1-C revision semantics, CP1-B normalization and orphan protection, and legacy profile isolation.

**Deferred for separate checkpoints:** the full editor and trim/split controls, final timeline renderer, AI-to-TimelineV1 conversion, Gemini inference, Brand DNA, BrandGuard, subscriptions and payments, public deployment, additional codecs and HDR, professional XML export, and CP2 features. CP1-I ends with this private integration handover.
