# Clipsona AI

**You live your life. We edit it.**

> **Engineering philosophy:** *AI creates the first cut. Humans perfect it.*

Clipsona AI is a local-first, reference-guided short-form video editing platform built for **daily lifestyle vloggers and short-form creators**. Instead of producing an uneditable black-box video, Clipsona AI analyzes reference reels and raw footage to assemble a deterministic, reviewable, editable timeline inside a browser-based Studio—so creators keep full editorial control from first draft to final MP4 export.

*(Note: Internal Python modules and some legacy routes retain the original hackathon working name `cutback` for backwards compatibility.)*

---

## The problem Clipsona solves

Short-form creators and daily lifestyle vloggers spend hours scrubbing raw clips, finding usable moments, matching pacing to a reference style, aligning cuts to music, adding captions, and re-rendering revisions. Generic automated editors strip away creative control and produce cookie-cutter outputs.

Clipsona AI bridges automation and manual craft:

**Reference reels + raw footage + preferences → deterministic analysis → editable `TimelineV1` first cut → human Studio refinement → authoritative FFmpeg MP4 export**

---

## Current implemented functionality

Clipsona AI currently contains **two distinct application paths** in one repository:

### 1. Clipsona V2 Studio (Primary path — qualified through CP4-B3)
- **Private media registry & conform (`cutback.v2.assets`):** Uploads H.264 MP4/MOV video and AAC/PCM music (up to 200 MiB), probes streams with `ffprobe`, normalizes masters/proxies, and serves protected byte-range streams (`HEAD`/`GET` with `Content-Range`).
- **Reference-guided analysis (`cutback.v2.analysis`):** Deterministic visual and acoustic measurement using OpenCV/FFmpeg/librosa:
  - Shot boundary detection with bounded flash-frame suppression (CP4-B1).
  - Exact visual duplicate detection across sources (CP4-B1).
  - Acoustic pulse/onset detection and active-music diagnostics (CP4-B3).
- **Duration-aware automatic first-cut planner (`cutback.v2.planning`):** Proposes a valid, reviewable `TimelineV1` sequence (up to 900 frames / 30 s at 30 fps) honoring requested duration, pace, preferred hold frames, optional pulse-aligned cut placement, and source/music gain within the 64-command execution budget (CP4-B2 / CP4-B3).
- **Manual Studio editor (`frontend/src/editor/`):**
  - Dual **Source** and **Program** monitors with frame stepping, keyboard shortcuts (`Space`, `ArrowLeft`/`ArrowRight`, `Home`/`End`, `Ctrl/Cmd+Z`), and scrubbable multi-lane **Timeline** (Video, Captions, Linked Audio, Music).
  - **15 server-authoritative editing commands:** add, delete, trim, split, reorder/move, replace clip, source gain/mute, add/update/remove caption, set music, music gain/mute, plus undo/redo, conflict detection (`ETag` / `If-Match`), idempotency receipts, and immutable revision history/restore.
- **Bounded editing assistant (`cutback.v2.assistant`):** Translates supported natural-language edit requests (e.g., muting a clip, trimming frames, adjusting music volume, updating caption text) into diff-previewed, server-validated command proposals with explicit approve/reject and undo.
- **Authoritative deterministic rendering (`cutback.v2.rendering`):** Single-pass FFmpeg export (`libx264` video + `48 kHz` stereo `AAC` audio + Pillow/DejaVu caption overlay) bound to an immutable timeline revision with reproducible render manifests.

### 2. Legacy Automatic Reel Generator & Voiceover (Preserved path — `cutback.api:app`)
- Single-screen 5-step pipeline (`learn_style`, `analyze_clips`, `plan_edit`, `render`, `voiceover`) using per-upload project folders under `assets/projects/`.
- Supports optional Gemini Flash (`google-genai`) style/clip/script inference and **Sarvam AI Bulbul** (`httpx`) spoken voiceover mixed with music ducking (with mock/fallback modes for offline runs).

---

## Technical architecture

| Layer | Implementation |
|---|---|
| **Backend API & Engine** | Python 3.11, FastAPI, Uvicorn, Pydantic v2, SQLite (`WAL` mode, migrations `001`–`003`) |
| **Media & Signal Analysis** | `ffmpeg` / `ffprobe`, OpenCV (`opencv-python-headless`), PySceneDetect, `librosa`, `soundfile`, `numpy`, `Pillow` |
| **Frontend Studio** | React 19, TypeScript, Vite, Tailwind CSS v4 (served at `/editor.html` in `--mode v2`) |
| **Contracts** | Frozen JSON schemas in `contracts/` (`timeline-v1`, `analysis-v1`, `first-cut-v1`, `edit-commands-v1`) |
| **Legacy AI / Voice** | `google-genai` (Gemini Flash) and Sarvam AI REST API (`httpx`) — legacy path only |

### Supported media & export specifications (V2 Studio)
- **Video uploads:** H.264 `.mp4` / `.mov` (up to 200 MiB per file)
- **Music uploads:** AAC (`.m4a`/`.aac`) or PCM (`.wav`), up to 200 MiB
- **Timeline / Export output:** Vertical `720 × 1280` (`9:16`), `30 fps` (`30/1`), max `900` frames (`30.0 s`), `H.264` MP4 + `48,000 Hz` stereo `AAC` audio

---

## Installation requirements

Verified on **Apple Silicon macOS** (arm64, macOS 15+) and Linux:

- **Python 3.11** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 24** (`npm ci --prefix frontend`)
- **FFmpeg & ffprobe** on `PATH` with `libx264` and `aac` encoders (`brew install ffmpeg`)
- **DejaVu Sans Bold (`2.37`)** for V2 captions: place `DejaVuSans-Bold.ttf` at `~/Library/Fonts/DejaVuSans-Bold.ttf` (or set `CUTBACK_V2_CAPTION_FONT`)
- **Playwright Chromium** (for browser test suites): `cd frontend && npx playwright install chromium`

```bash
make setup
```

> **Note on V2 environment variables:** Documented placeholders live in [`.env.example`](.env.example). Keep `.env.local` private and never commit real API keys. V2 Studio reads `CUTBACK_V2_DB` (default `.cutback-v2/projects.sqlite3`) and `CUTBACK_V2_CAPTION_FONT` from your shell environment.

---

## Reproducible launch instructions

### Option A — Launch Clipsona V2 Studio (Recommended)

Open three terminals in the repository root. Never expose secrets or commit `.cutback-v2/`.

**Terminal 1 — Start the loopback V2 API (`127.0.0.1:8000`):**
```zsh
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY=''
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
export CUTBACK_V2_DB="$PWD/.cutback-v2/projects.sqlite3"
make api-v2
```

**Terminal 2 — Start the V2 Studio frontend (`127.0.0.1:5173`):**
```zsh
make web-v2
```
*(Or build once with `make build-v2` and serve the production bundle with `make preview-v2`.)*

**Terminal 3 — Pair your browser:**
```zsh
export CUTBACK_V2_DB="$PWD/.cutback-v2/projects.sqlite3"
make pair-v2
```
1. Open **`http://127.0.0.1:5173/editor.html`** in your browser.
2. Paste the single-use pairing code printed by `make pair-v2` (valid for 5 minutes; must use the exact same `CUTBACK_V2_DB` as `make api-v2`).
3. Create a project, upload reference and source media, run **Analysis → First cut**, refine in **Timeline / Inspector**, and click **Export MP4**.

### Option B — Launch the Legacy Auto-Reel + Voiceover Prototype
```zsh
make api-mock   # or `make api` with keys in .env.local
make web
```
Open `http://127.0.0.1:5173` (uses the same ports as V2; do not run both simultaneously).

---

## Testing & verification procedures

Ensure no dev server is bound to ports `8000` or `5173` before running browser suites:

```zsh
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY=''
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"

make test                                          # Backend pytest suite
make timeline-contract test-editor test-commands   # Contract round-trip + TS editor/command tests
node --test frontend/scripts/check-export-save.mjs # Save & export checks
make lint build build-v2                           # Ruff + TypeScript + both production builds
shasum -a 256 contracts/timeline-v1/schema.json    # Verify frozen TimelineV1 digest
```

Browser qualification harnesses (Playwright Chromium):
```zsh
node frontend/scripts/check-media-browser.cjs
node frontend/scripts/check-editor-browser.cjs
node frontend/scripts/check-render-browser.cjs
for suite in commands analysis first-cut assistant; do
  node frontend/scripts/check-render-browser.cjs "--$suite" || break
done
node frontend/scripts/check-render-browser.cjs --assistant --balanced
node frontend/scripts/check-render-browser.cjs --assistant --audio-aware
```

---

## Reported CP4-B3 qualification

Reported qualification results for commit `6f5bc8d6fe901170b48ac049bd489b929d56b85d` ([`docs/handovers/CP4-B3.md`](docs/handovers/CP4-B3.md)):

- **Backend tests:** `393 passed`
- **Frontend tests:** `83 passed` (`476` unique passing tests total)
- **Chromium workflows:** `9 / 9 passed` (media, editor, render, commands, analysis, first-cut, assistant, balanced/preferred-hold, audio-aware)
- **Production builds:** `2 / 2 passed` (`build` and `build-v2`)
- **Frozen `TimelineV1` schema SHA-256:** `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`
- **Exports:** Independently decoded H.264 (`720 × 1280`, 30 fps) and 48 kHz stereo AAC MP4 outputs verified across revisions

---

## Current limitations

- **Synthetic technical qualification only:** Real-world creator editorial evaluation remains `BLOCKED_PENDING_REAL_MEDIA` (no authorized real-footage benchmark or human editorial preference study has been completed yet).
- **Semantic video understanding:** Genuine model-driven semantic recognition and speech-aware editing are **not completed** (`semantic_provider` and `speech_provider` operate in `none` / fixture contract mode).
- **Persistent style personalization:** Style profiles are analyzed per project; cross-project creator style memory is not yet implemented.
- **Voiceover in V2:** Spoken TTS voiceover (Sarvam AI) exists in the legacy path only; native editable V2 voiceover tracks are not yet implemented.
- **Local prototype only:** Loopback-only single-operator workspace; not a multi-tenant production SaaS service.

---

## Future roadmap

See [`FUTURE_SCOPE.md`](FUTURE_SCOPE.md), [`docs/handovers/`](docs/handovers/), and [`docs/evaluation/`](docs/evaluation/) for the planned roadmap:

1. **CP4-C:** Semantic intelligence, creator footage direction, and speech-aware cut windows (in progress on a separate feature branch, excluded from this qualified release).
2. **Real-world creator validation:** Authorized vlog/creator dataset benchmarking and human editorial scorecards.
3. **Native V2 voiceover & regional Indic workflows:** Editable voiceover lanes and Tamil/Tanglish/Hinglish captions.
4. **Creator style memory & NLE handoff:** Versioned style profiles and Premiere/Resolve XML interchange.

---

## Attribution & License

- **Collaborative development history:** Originated at the 10-Hour Startup event (IIT Madras Research Park, 28 Nov 2026) with initial MVP and voiceover commits preserved from contributor history, followed by V2 architecture and CP1–CP4 engineering.
- **License status:** No open-source license has been selected or granted yet. Do not redistribute without explicit permission from the project owner.
