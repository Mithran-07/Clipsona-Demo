# Run Clipsona V2 on Apple Silicon macOS

Use a native arm64 terminal on an Apple Silicon Mac running macOS 15 or newer. The pinned OpenCV 5.1 arm64 wheels require macOS 15. Install Python **3.11** through uv and use **Node 24** for the contract and editor scripts. The migration ran on Linux with Python 3.11.18, Node 24.22.3, npm 11.19.1 and uv 0.13.9. The commands below prepare the same source on macOS. Browser, codec and wheel availability still need to be verified on the Mac.

With Homebrew installed, run:

```sh
uname -m
brew install uv node@24 ffmpeg
export PATH="$(brew --prefix node@24)/bin:$PATH"
node --version
uv --version
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -encoders | grep libx264
```

`uname -m` should print `arm64`. If a source dependency needs system headers, install the Xcode Command Line Tools with `xcode-select --install`. Keep the terminal, uv interpreter and Node architecture consistent.

## Get and install the source

```sh
git clone --single-branch --branch migration/cp3b-complete https://github.com/Mithran-07/Clipsona-Demo.git
cd Clipsona-Demo
uv venv --python 3.11 .venv
VIRTUAL_ENV=.venv uv pip install --constraint requirements.lock.txt -r requirements-dev.txt
npm ci --prefix frontend
```

The existing Python lock constrains runtime dependencies. The dev requirements select pytest, HTTPX and Ruff, with transitive runtime pins where specified. `npm ci` installs the exact frontend and Playwright lock. If using the offline backup, replace the clone command with `git clone --branch migration/cp3b-complete Clipsona-CP3B.bundle Clipsona-Demo` from the folder containing the downloaded bundle.

## Configure captions and Chromium

V2's `demo-bold` renderer uses DejaVu Sans Bold. Install the licensed `DejaVuSans-Bold.ttf` from the upstream DejaVu Fonts 2.37 distribution in `~/Library/Fonts`, then export the path in each terminal that starts the API or runs tests. The renderer hashes this font as part of each render manifest. Its Pillow and FreeType versions are also recorded. [DejaVu Fonts release and license](https://github.com/dejavu-fonts/dejavu-fonts/releases/tag/version_2_37)

```sh
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
test -r "$CUTBACK_V2_CAPTION_FONT"
cd frontend
npx playwright install chromium
cd ..
```

The browser scripts use Playwright's installed Chromium as the macOS default. If an installed browser is needed to supply native H.264/AAC media support, set `CHROMIUM_PATH` to its executable. For Google Chrome installed for all users:

```sh
export CHROMIUM_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
test -x "$CHROMIUM_PATH"
```

## Run Studio and export

From the checkout root, build both frontends with `make build build-v2`. In one terminal run `make api-v2`. In a second run `make web-v2` for development or `make preview-v2` for the production bundle. Open [Studio on loopback](http://127.0.0.1:5173/editor.html). Run `make pair-v2` in another terminal and type the one-use code into Studio. These commands use the same checkout and default SQLite database. If you set `CUTBACK_V2_DB`, use the same absolute DB path for the API and pairing. The V2 workflow uses local analysis and needs no model API key.

1. Select **Create manual project**. Upload authorized reference video and original footage. Upload music if you want a bed.
2. Open **Analysis**, assign reference and original roles, choose optional analysis music, confirm rights, and start analysis. Use an empty project for first-cut generation.
3. In the completed report, choose a reference or blend if pacing differs. Set the requested length, audio, music and optional opening caption. Generate a first cut, review the decisions and approve it to open the saved revision in Studio.
4. Trim or adjust it in Studio. Save, choose **Export MP4**, and download the completed export. The export is bound to the acknowledged revision.

For legacy development, `make api-mock` and `make web` run the mock workflow. These use the same ports as V2 and should be run in a separate session.

## Run the qualification suites

Stop the app before the browser suites so their disposable instances can bind ports 8000 and 5173. Use the same font and optional browser executable exports as above. Run from the checkout root, sequentially:

```sh
make test
make timeline-contract test-editor test-commands
node --test frontend/scripts/check-export-save.mjs
.venv/bin/python -m pytest backend/tests/test_analysis.py::test_serialized_contract backend/tests/test_first_cut.py::test_wire_and_example
make lint build build-v2
shasum -a 256 contracts/timeline-v1/schema.json
git diff --check
node frontend/scripts/check-media-browser.cjs
node frontend/scripts/check-editor-browser.cjs
node frontend/scripts/check-render-browser.cjs
node frontend/scripts/check-render-browser.cjs --commands
node frontend/scripts/check-render-browser.cjs --analysis
node frontend/scripts/check-render-browser.cjs --first-cut
```

The schema digest is `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. The harnesses build synthetic input clips with FFmpeg. Render harness output goes to a temporary directory unless `CP2B_EVIDENCE` names an existing directory. To retain it privately, create `evidence-local` and use `CP2B_EVIDENCE="$PWD/evidence-local"` before the render suite command. The editor harness recognizes `CP1A_EVIDENCE`. Keep test media separate from real uploaded footage.

## Troubleshoot local setup

| Symptom | What to check |
|---|---|
| Missing Python wheel, import error or native Node module reports the wrong architecture | Check `uname -m`, `node -p process.arch` and `.venv/bin/python -c 'import platform; print(platform.machine())'`. Recreate the virtual environment and reinstall packages with a native shell. OpenCV, NumPy, SciPy, llvmlite, SoundFile and the Vite/Tailwind native packages are architecture-sensitive. |
| FFmpeg/ffprobe missing, H.264 encoder error | Check PATH inside the terminal starting Uvicorn. The V2 conform and renderer require libx264 and AAC. Some FFmpeg packages expose VideoToolbox only. |
| `RENDER_FONT_UNAVAILABLE` | Check the DejaVu file and export `CUTBACK_V2_CAPTION_FONT` before restarting the API or rerunning a test. Legacy code already checks standard macOS paths. |
| Browser executable missing or native video cannot play | Run `npx playwright install chromium` from `frontend`, or point `CHROMIUM_PATH` to a Chromium or Chrome executable with the required codecs. Rendering and audio comparisons depend on browser and FFmpeg versions. |
| Node reports an unsupported ESM or TypeScript import | Switch the active PATH to Node 24, then reinstall with `npm ci --prefix frontend`. |
| API origin rejected or pairing fails | Open the exact loopback URL printed above. Confirm API port 8000, editor port 5173, and the same `CUTBACK_V2_DB` in the API and pairing terminals. |
| Database lock, permissions or disk problems | Keep the private store on a writable local APFS volume. SQLite uses WAL and requires SQLite 3.35 or newer for `RETURNING`. The worker uses POSIX `flock`, process groups, atomic renames and directory syncing. Keep media and render directories beside the database. Disable cloud-sync on this live store. |
| Linux paths and cache settings in earlier handovers | Those paths identify past runs. Use `$TMPDIR` or the harness's default temporary directory on macOS. XDG cache overrides are optional. Use `shasum -a 256` for SHA-256. |

The Make targets use standard shell recipes under macOS Make. The V2 API expects POSIX filesystem semantics and Python SQLite support. The qualification has not been executed on a physical Mac. Tamil glyph shaping and Apple-specific browser behavior remain open qualifications.
