# CP1-B · Private project media engine

**PASS for the typed service and fixture handover, 29 Nov 2026.** Given an authenticated project scope, a rights-confirmed input stream and a display name, the service preserves the original, verifies an editing master and preview by decoding them, then publishes one CP1-C registry entry. The frozen 30 fps contract accepts the resulting descriptors. HTTP upload and playback adapters remain platform integration work. No browser upload or playback is claimed.

## Checkout and change inventory

Starting and final HEAD: `4a369f3a58428c35e720869b2941f16f99a469b6`, branch `work`. The CP1-C changes were present in the working tree, including its modified .gitignore, Makefile and legacy API file and its untracked V2 platform, contracts, tests, frontend type/fixture checks and handover. Preflight matched all 36 reported tests and the expected TimelineV1 SHA-256 `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. No new repository instructions were found.

CP1-B adds [service.py](../../backend/cutback/v2/assets/service.py), [probe.py](../../backend/cutback/v2/assets/probe.py), [conform.py](../../backend/cutback/v2/assets/conform.py), their package initializer, the [fixture generator](../../scripts/cp1b_fixtures.py), [media tests](../../backend/tests/test_media_assets.py) and this handover. No prior files needed edits. No migrations, dependencies, lockfiles, shared router or TimelineV1 changes. Nothing staged or committed.

## Integration contract

Instantiate `MediaService(database_path, limits=Limits())` with the existing CP1-C local SQLite path. Private files live in a mode-0700 sibling directory named after the database with suffix `.media`. Use one trusted local filesystem. Never put this directory under the frontend dist or a static mount.

| Call | Contract |
|---|---|
| `ingest(scope, stream, label, kind, rights_confirmed=True) -> MediaRef` | Synchronous worker. Scope contains **authenticated** actor ID, workspace and project. Membership and editor rights checked before reading and again before committing. Supply a binary reader, display label and video/music kind. Inspect bytes independently. Every accepted call creates a new immutable asset, including repeated calls with the same name. |
| `metadata(scope, asset_id)` | Private record with distinct original/normalized/preview properties, content hashes, recorded FFmpeg argv/build, transform version, mapping and scope. Project membership required. A future JSON endpoint should expose only a selected public subset. |
| `resolve(scope, asset_id, variant)` | Returns private server path, byte count and MIME only after checking membership and the asset's project. Fixed variants: source, normalized, proxy. Unknown variant → 422. Missing foreign/inaccessible ID → 404. Registered media missing on disk → 409. Never serialize the path into a browser response. |
| `stream(scope, asset_id, variant, byte_range=None)` | Returns a StreamSlice with headers and bounded chunk iterator, or 416 for invalid/unsatisfiable ranges. Supports bounded, open-ended and suffix **single** byte ranges. HEAD can use the headers without consuming chunks. |
| `check_ai_inputs(scope, asset_ids)` | Validates the complete selection against 14 entries, 500 MiB of original bytes and 180 seconds of decoded video span. Counts repeated inputs and includes music bytes. Future AI caller must additionally enforce its role/count rules. Manual ingest is not an AI job. |
| `cleanup()` | Explicit local operator recovery. Under the same OS writer lock, removes only engine-marked stage/orphan directories with the expected opaque-name shape and no live registry key. Run on recovery/startup before admitting new work. |

**Proposed HTTP binding (not installed).** Keep the V2 loopback application separate from legacy. Use the CP1-C cookie, Host/Origin, CSRF, membership and idempotency rules. For `POST /api/v2/workspaces/{w}/projects/{p}/assets`, authenticate before buffering, stream one file with multipart fields kind and rights_confirmed, bound the entire request including multipart overhead, then run the synchronous service off the event loop. A blocking worker response can return 201 with the MediaRef and a project-scoped preview URL. The adapter must coordinate idempotency with publication before enabling automatic client retries; the service itself does not deduplicate requests. No provider consent is implied. Resolve actor from the session, never from request fields.

For GET/HEAD use `/api/v2/workspaces/{w}/projects/{p}/assets/{a}/content?variant=source|normalized|proxy`, or have the platform resolve the owning project under authorization before calling the service for CP0's workspace-scoped URL. For no Range send 200; for an accepted Range send 206 plus Content-Range, Content-Length, MIME, private/no-store, nosniff and Accept-Ranges from the slice. For 416 set `Content-Range: bytes */<size>`. Do not mount the filesystem or share content URLs across tenants. Preserve existing descriptor-list routes. Known service errors include 403 (permissions), 413 (media/quota), 415 (unsupported stream/kind), 422 (bad media/timing/timeout/rights), 429 (busy), 503 (storage failure) and 507 (low free space). Map errors to safe CP1-C envelopes.

## Source clock, media and evidence

Probe local files using an input format whitelist (MOV/MP4 family or WAV) and file-only protocol. Accept a single progressive or unspecified-field-order, 8-bit 4:2:0 SDR H.264 video stream with at most one supported mono/stereo audio stream; audio-only AAC or supported integer PCM uses the music lane. Reject unsupported stream layouts, known HDR transfer functions and unsupported rotation matrices. Unspecified color metadata is treated as ordinary SDR. This is a limited prototype profile; HDR/color mastering, multi-track sources, HEVC, WebM and broad camera interoperability were not qualified.

Store original bytes and SHA-256. Keep decoded presentation timestamps as integer ticks with rational time bases. Require increasing PTS, stable dimensions, meaningful final-frame duration and bounded spans. Track header duration, decoded span and variable interval evidence separately. In one VFR test the header said 0.267 s while six actual presentation instants spanned 0.400 s including the last frame. Never use nominal FPS × header duration for timeline bounds.

Video master uses FFmpeg autorotation, square-pixel scaling with even dimensions and retained display aspect, long edge up to 1280. It starts at video frame zero, uses the 30 fps filter with upward rounding, H.264 and fast-start MP4. The normalized stream is decoded again: every output PTS must equal its zero-based frame index / 30 and its frame count must agree with the decoded source span. MediaRef takes its frame count and dimensions from this verified master. No 720×1280 final project crop occurs here. The preview is encoded from that master at up to 480 px long edge, using unchanged pacing and copying the master audio. Both outputs are verified before registration. The editing preview is distinct from the legacy Gemini proxy.

For each conform frame the encoder records input frame index, original PTS and time base. The manifest accepts an original timestamp only when index and rational PTS match the independently decoded source. Repeated timestamps identify duplicated frames. Source frames may also be dropped. A missing/unmatched original identity produces a null entry; display conform-frame time only for that entry. Missing required source timing evidence or an incomplete map fails ingest. Recording the transform version, commands, scoped immutable asset ID, digest and FFmpeg build avoids basename or cross-workspace cache aliasing. There is no global derivative cache.

Linked audio retains its timing relative to the first displayed video frame. Resample to stereo 48 kHz, trim preroll, pad leading gaps and fit the actual video span (1,600 samples per project frame). Allow one AAC block of terminal padding in verification. Video without an audio stream stays silent **without** an invented audio stream. Music produces a stereo 48 kHz PCM WAV master and fast-start AAC/M4A preview, with frame_count = ceil(actual PCM samples / 1600) and null dimensions. Preserve the exact sample count separately from this ceiling.

## Limits, publication and recovery

Default limits are injectable through the frozen Limits dataclass. One worker per database across processes (nonblocking POSIX flock); 1 MiB reads, 200 MiB max file, 64 registered assets/project, 2 GiB/project and 8 GiB/workspace including managed originals and derivatives. Manual source target cap is 300 s/stream with up to one frame header tolerance and 50 ms decoded tolerance for packet boundaries. Longer work may fail earlier under the pixel budget. Caps include 2,073,600 input pixels, longest edge 2048, nominal FPS ≤120, 3 billion decoded pixel-frames, 8–96 kHz input audio, 8 MiB probe stdout and 256 MiB single FFmpeg allocation limit. Each probe has 45 s and each encode 180 s, independently. A bounded operation is not a machine-wide CPU or memory sandbox. The future HTTP layer must bound slow client reads, multipart spooling and outstanding requests too.

FFmpeg and ffprobe use fixed local filenames, argument vectors and a separate process group. Timeout, excessive probe output or decoder errors terminate the group and reap the process. Master and preview use encoder size ceilings of 160 and 32 MiB; the resulting file must be strictly below its ceiling. Before staging, require space for source + both ceilings + 64 MiB headroom. Quotas are checked after upload and again on the actual verified footprint in the publication transaction.

1. Make a private unique staging directory, write an engine marker and hash the source while streaming. Original display filenames are labels only.
2. Probe/decode, normalize, encode preview, decode the derivatives, verify counts and store the mapping/metadata manifest. Sync staged files and directory.
3. In a short CP1-C write transaction, recheck membership/quota and call store.register_asset. Rename the complete stage on the same filesystem to the returned, server-owned storage key, sync its parent, then commit. A registry reader cannot observe an uncommitted row.
4. On failure discard this operation's stage. If rename succeeded but commit failed, query the registry before removing uncommitted bytes. If a process dies in that window, the operator sweep reconciles against live keys. Unknown/unmarked directories are preserved for inspection. This is local crash recovery, not a distributed transaction. Decoder kill-on-timeout, failed rename, deferred-FK commit failure, rollback and orphan recovery were tested; host power loss and actual disk exhaustion were not simulated.

## Reproduce the editor and renderer fixtures

From the repo root with Python 3.11 environment and FFmpeg/ffprobe 7.1.5 on PATH:

```bash
fixture_parent=$(mktemp -d)
PYTHONPATH=backend .venv/bin/python scripts/cp1b_fixtures.py "$fixture_parent/demo"
```

The generator refuses an existing output directory and runs the literal lavfi FFmpeg commands in scripts/cp1b_fixtures.py. It writes originals in inputs/, uses a fresh registry.sqlite, creates a scoped manual project, then writes registered.json with the **actual** project ID and each new MediaRef. Point CUTBACK_V2_DB at this database for local platform descriptor tests. The generator leaves the malformed input unregistered. No hardcoded demo IDs or binary fixtures in Git.

| Fixture | Independent acceptance evidence |
|---|---|
| A and B, both displayed as take.mp4 | A red center at frames [0,6), blue at [6,12), 440 Hz source. B green, 960×540 master / 480×270 preview, no audio. Different IDs and output pixels. |
| short | Exactly six decoded frames at 30 fps (0.2 s). The service test saves [0,6) in an actual TimelineV1 revision. |
| vfr | Six source PTS on the 30 fps scale: 0,1,3,4,9,11. The twelve verified conform frames map to 0,1,1,3,4,4,4,4,4,9,9,11. |
| fast | 24 source frames at 60 fps, SAR 2:1. Verified master 128×48 square pixels, twelve distinct source PTS selected. |
| rotate | Genuine 90° display matrix in a 96×64 input. The master and preview are 64×96; decoded white upper-left source patch moves to the lower left. |
| offset | Video starts at original 2.0 s, tone at 2.2 s. First conform frame maps to 2.0 s. Decoded early interval is near silent; measured tone after the offset is 440 Hz in both variants. |
| music | 0.5 s, 880 Hz mono source at 44.1 kHz. Verified 24,000 stereo PCM sample frames at 48 kHz, 15 project frames, 880 Hz peak after both encodes. |
| bad | Deliberately non-media bytes, rejected before registry publication. |

**Observed ffprobe rows.** Independent command: `ffprobe -v error -count_frames -show_entries stream=codec_name,width,height,avg_frame_rate,start_time,nb_read_frames,sample_rate,channels -of compact=p=0 <resolved-file>`. A master: H.264, 96×64, 30/1, start 0.000000, 12 frames; AAC, 48000 Hz, 2 channels. Rotated preview: H.264, 64×96, 30/1, start 0, 12 frames plus AAC. B preview: H.264, 480×270, 30/1, start 0, 12 frames, no audio. Music master: pcm_s16le, 48000 Hz, 2 channels. PCM decoder blocks are not project frames. Pixel and audio assertions are independent of these headers.

**Measured service time.** One final fixture run including stream write, probes, encodes, verification and registration. A: 6,628 B / 1.853 s; B: 2,160 B / 1.098 s; fast: 3,122 B / 0.865 s; music: 44,178 B / 0.938 s; offset: 40,832 B / 1.210 s; rotate: 6,628 B / 1.420 s; short: 1,926 B / 1.385 s; VFR: 1,785 B / 2.230 s. Synthetic fixtures are unusually compressible and the full regression suite was running concurrently. These observations do not establish a throughput target for client footage.

## Verification and integration decision

| Command (repository root) | Observed result |
|---|---|
| Preflight: make timeline-contract; XDG_CACHE_HOME=/workspace/.cache make test; make lint; make build | All exit 0. 36 tests passed in 18.66 s. Schema digest matched CP1-C. |
| XDG_CACHE_HOME=/workspace/.cache .venv/bin/python -m pytest backend/tests/test_media_assets.py | Development run after VFR and rotation fixture corrections: 24 passed in 11.41 s, exit 0. The final rights/role/kind case brought the suite to 25 new tests. |
| XDG_CACHE_HOME=/workspace/.cache make test | **61 passed in 37.20 s, exit 0** (36 existing + 25 CP1-B). |
| make timeline-contract; make lint; make build; git diff --check; sha256sum contracts/timeline-v1/schema.json | All exit 0. Ruff, TypeScript typecheck and Vite production build passed. npm printed an optional major-version update notice. |
| Fixture command above and independent ffprobe inspection | Both exit 0. Eight usable assets were registered; byte, clock, pixel and tone evidence is described above. |

Early negative results exposed two issues: using declared track duration as an equality oracle rejected legitimate VFR, and a legacy rotate-tag command produced a fixture without a display matrix. Qualification uses decoded presentation span and a fixture built with FFmpeg's display_rotation option. Tests include unauthorised workspace/sibling-project reads, viewer writes, bad media, timeouts, file/storage/job caps, expected range bytes, rollback and cleanup. No live provider request, deployment or external media transfer was needed.

**CP1-A:** consume registry-issued descriptors; keep the server ID distinct from the displayed label. Seek the normalized preview at conform frame / 30. Add [0,6) for the short clip, disable linked source controls when has_audio is false, and use the music sample clock above. HTTP upload/streaming and browser/codec playback remain untested and require the platform-owned adapter; B's range iterator has been exercised in-process.

**CP2:** resolve normalized media using trusted scope and original immutable IDs from the saved revision. Trim video by conform frame and aligned audio by sample index. Use mapped original PTS for evidence only when verified. Crop and compose into the project canvas in the future renderer. CP1-B ends at verified source assets; the editor UI, timeline render, AI proxy and AI-to-timeline conversion are outside this implementation.
