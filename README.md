# Cutback

Creators spend hours editing every reel, and AI editors make everything look the same.
**Cutback learns a creator's editing style from their own reels** (pacing, cut rhythm, hook, captions)
and uses it to turn raw clips into a finished reel that still feels like them.

One screen shows three things:

1. **What it learned**: the style profile from 1–3 reference reels
2. **How it edited**: every cut on a beat-snapped timeline, with the reason for it
3. **Final edit**: the output next to the reference, with a style-match checklist and a spoken voiceover

---

## Quick start

Requirements: macOS/Linux, [uv](https://docs.astral.sh/uv/), Node 20+, and ffmpeg on `PATH` (`brew install ffmpeg`).

```bash
make setup
```

This creates `.venv` (Python 3.11), installs backend and frontend deps, and creates `.env.local`. Then paste your key into `.env.local`:

```dotenv
GEMINI_API_KEY=...
```

Then check it and run. Each command goes in its own terminal:

```bash
make check-key
```

```bash
make api
```

```bash
make web
```

Open http://localhost:5173, drop in 1–3 reference reels and 5–10 raw clips, and click **Generate reel**.

For the spoken voiceover, also add `SARVAM_API_KEY=...` (optional; without it reels are delivered with music only).

**No key yet?** Run `make api-mock` instead of `make api`. Cut detection, BPM, beat-snapping and the render all
run for real; only the Gemini calls are replaced with sample answers.

**No footage yet?** `make sample-media` writes synthetic reference reels (fast 124 BPM and slow 95 BPM) and 8 test
clips to `samples/media/`.

**Single port for the stage:** `make build` and then `make api` serve the dashboard at http://127.0.0.1:8000.

---

## How it works

```
Dashboard (React)  ──POST /api/jobs──▶  FastAPI  ──background job──▶  assets/projects/<id>/
       ▲                                                            │
       └──── GET /api/jobs/<id> every 1.5 s ◀── status.json + out/*.json + final.mp4
```

| Step | Input → output | How |
|---|---|---|
| 1. Learn style | reference reels → `style_profile.json` | **PySceneDetect** finds cuts (avg shot, cuts/10 s). **librosa** finds BPM and beats (% of cuts on beat). **Gemini** watches 360p proxies and describes the hook, caption style and a one-line summary, treating the measured numbers as facts. |
| 2. Understand clips | raw clips → `clip_analysis.json` | One **Gemini** request watches every clip and returns a description, best moment, hook score (1–10) and quality. Durations come from ffprobe and moments are clamped in code. |
| 3. Plan the edit | style + clips + music → `edit_plan.json` | **Gemini** drafts the order, in-points, length in beats and a *reason* per cut, plus captions. **Code** snaps every cut to the music's beat grid, enforces the target length and scores the style match. If Gemini fails twice, a heuristic planner takes over. |
| 4. Render | plan + clips + music → `final.mp4` | One **ffmpeg** `filter_complex` pass: trim, scale/crop to 720×1280 at 30 fps, concat, overlay caption PNGs drawn with Pillow, and mix in music aligned to beat 0. |
| 5. Voiceover | final reel + edit plan + clip log → `voiceover.json`, `final_voiced.mp4` | **Gemini** watches the finished reel and writes a first-person script sized to its length (about 2.4 words/s). **Sarvam Bulbul** (`bulbul:v4-flash`, `en-IN`) speaks it, the take is fitted to the reel (Sarvam's own pace first, then a small time-stretch), and **ffmpeg** mixes it in with the music ducked under the voice. The video is copied, not re-encoded. |

Steps 1 and 2 run in parallel. Step 5 never fails a job: without a Sarvam key (or if a call fails) the music-only reel is delivered with a warning, and the script is still shown. Each step writes its JSON as soon as it's done, so the dashboard fills in step by step.

**Why beats are snapped in code:** the model decides *what* to show and *why*, and code decides *exactly when*.
That guarantees cuts land on the beat, which a model can't do reliably.

### Tech stack

| Layer | Choice |
|---|---|
| AI | Gemini Flash (`google-genai` SDK) for every AI step, with structured JSON output validated by Pydantic |
| Voice | Sarvam AI Bulbul text-to-speech over REST (`httpx`); macOS `say` stands in during mock mode |
| Video/audio analysis | PySceneDetect + OpenCV (headless), librosa + soundfile, ffprobe |
| Render | ffmpeg (libx264 + AAC), Pillow for captions |
| Backend | Python 3.11, FastAPI, Uvicorn, pydantic-settings. File-based jobs, no database |
| Frontend | React 19, Vite, TypeScript, Tailwind CSS v4. Plain `fetch` polling |
| Tooling | uv, pytest, ruff, Make |

---

## Project layout

```
backend/cutback/
  config.py          settings from .env.local
  schemas.py         the JSON contracts (style_profile, clip_analysis, edit_plan) + API models
  jobs.py            one project folder per upload: assets/projects/<date>_<time>_<name>_<id>/
  media.py           ffmpeg/ffprobe, beat tracking, music library
  gemini.py          video parts + structured JSON with retries
  api.py             FastAPI routes
  pipeline/          learn_style, analyze_clips, plan_edit, plan_core, heuristic, captions, render, runner
backend/tests/       pytest (contracts, beat snapping, render, full mock API flow)
frontend/src/        App.tsx, components/, api.ts, types.ts (mirrors schemas.py)
samples/             contract examples (+ samples/media from `make sample-media`)
scripts/             sample media, placeholder music, check_key, run_step
assets/music/        background tracks (BPM-matched automatically)
```

## API

| Method | Path | Does |
|---|---|---|
| POST | `/api/jobs` | multipart `refs` (1–3), `clips` (5–10), optional `music` → `{job_id}` |
| GET | `/api/jobs/{id}` | status (`queued`, `learning`, `analyzing`, `planning`, `rendering`, `done`, `error`) plus whichever JSON is ready |
| GET | `/api/jobs/{id}/video` | streams the reel (with voiceover when there is one; `?track=music` for music only, `?track=voice` for the voiced cut). Supports range requests |
| GET | `/api/jobs/{id}/refs/{name}` | streams a reference reel |
| POST | `/api/jobs/{id}/restyle` | new `refs`, same clips. Reuses the clip analysis |
| GET | `/api/demo` | the cached demo job id, or `null` |
| GET | `/api/health` | ffmpeg, key present, mock flag, model names |

## Configuration

Every setting is documented in [`.env.example`](.env.example). The ones you're most likely to change:

| Variable | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | empty | Required unless `CUTBACK_MOCK=1` |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Model for steps 1–2 |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.1-flash-lite` | Tried automatically when the main model fails |
| `GEMINI_TIMEOUT_SEC` | 120 | Stops a stuck Gemini call from hanging a job |
| `GEMINI_PLANNER_MODEL` | empty (= `GEMINI_MODEL`) | Model for step 3 |
| `CUTBACK_MOCK` | `0` | `1` = no Gemini or Sarvam calls (macOS `say` voices the reel) |
| `SARVAM_API_KEY` | empty | Enables the spoken voiceover (step 5). Sign up at https://dashboard.sarvam.ai |
| `SARVAM_MODEL` / `SARVAM_SPEAKER` | `bulbul:v4-flash` / `simran_en_customer` | Voice model and persona |
| `VOICEOVER_WPS` | 2.4 | Words per second used to size the script to the reel |
| `TARGET_MIN_SEC` / `TARGET_MAX_SEC` | 12 / 30 | Output length bounds (the default target is the reference length) |
| `SCENE_THRESHOLD` | 27 | Lower it if reference cuts are missed |
| `BEAT_TOLERANCE_MS` | 80 | Window for counting a cut as on the beat |

## Music

Put royalty-free tracks (`.mp3`, `.m4a`, `.wav`) in `assets/music/`. Each one is BPM-analysed once (cached in
`index.json`), and each job picks the track closest to the reference tempo. A music file uploaded with the job
overrides this. `make music` creates two placeholder drum loops (124 and 95 BPM) for development.

## Demo day

1. Before going on stage, run the real demo once, then cache it: `make save-demo JOB=<id>`. **Replay cached demo** then loads it instantly, so there's no dependency on the network or rate limits.
2. For the wow moment, click **Try another style** under the final edit and drop in a reference with a different style. The same clips are re-edited (clip analysis reused), and both edits appear side by side.
3. Open `http://localhost:5173/#job=<id>` to reopen any past job.

Script (3 min): problem (20 s) → upload and Generate (20 s) → walk through *What it learned* (40 s) → read 2–3
`reason`s from *How it edited* (40 s) → **Play both** and the style-match checklist (40 s) → restyle (20 s).

## Development

```bash
make test        # pytest
make lint        # ruff + TypeScript typecheck
make help        # all tasks
```

Run a single step against an existing job:

```bash
PYTHONPATH=backend .venv/bin/python scripts/run_step.py plan <job_id>
```

Add or redo the voiceover on a finished job (for example the cached demo) without redoing the edit:

```bash
PYTHONPATH=backend .venv/bin/python scripts/run_step.py voice <job_id>
```

Dependencies: `requirements.txt` (runtime, lower bounds), `requirements-dev.txt` (tests and lint) and
`requirements.lock.txt` (exact tested versions, refreshed with `make lock`).
