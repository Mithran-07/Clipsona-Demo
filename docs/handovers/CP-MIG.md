# CP-MIG · Cloud to Apple Silicon migration

**PASS.** GitHub accepted the reviewed CP3-B source on `migration/cp3b-complete`. An independent GitHub clone matched the published source commit and all 164 SHA-256 file hashes. The source-only Git bundle provides a second copy for offline recovery. [GitHub migration branch](https://github.com/Mithran-07/Clipsona-Demo/tree/migration/cp3b-complete)

## Repository and inventory

| Item | Observed state |
|---|---|
| Original branch and HEAD | `work` at `4a369f3a58428c35e720869b2941f16f99a469b6` |
| Original working tree | 4 modified tracked files, 111 untracked files and an empty index. The original checkout passed a byte-for-byte check of those 115 files after creating the migration copy. |
| GitHub remote | `https://github.com/Mithran-07/Clipsona-Demo.git` |
| GitHub main | `de969578deed68bce5f002dfe06cc0686ea776a9`. It includes a separate legacy voiceover commit descended from the original cloud HEAD. The migration branch uses the original cloud HEAD as its parent. |
| Reviewed source commit | `62a4b885db00cf8ff5cc105835675d31c0f5805b`, parent `4a369f3a58428c35e720869b2941f16f99a469b6`, with 110 changed files and 164 files in the full tree |
| Source manifest | `reviewed-source.sha256`, digest `bb2ddb996d3038ebff50c2fa6848355647635ecdcea12ebfa0b9d9c30b0c9474` |
| Remote verification | `git ls-remote --heads origin` matched the intended branch and source SHA. The independent clone verified every file, including all handovers through CP3-B, backend V2, Studio, commands, analysis, planning, migration SQL, contracts, tests and lockfiles. This handover is recorded in a subsequent documentation commit. |

Before migration, GitHub main lacked 111 files from the local working tree and differed on four tracked files. The original checkout had one local history entry, the legacy MVP. CP0 and CP1 through CP3-B were represented by workspace files rather than commits on main. The separate inventory `cloud-source-inventory.md` lists every changed or missing path. The local quote of `origin` in this report is the credential-free repository URL. No applicable AGENTS.md was found.

The published scope includes the CP0 engineering architecture, CP1-C platform, CP1-B ingestion, CP1-I protected browser integration, CP1-A Studio, CP2-B rendering, CP2-A commands, CP3-A analysis and CP3-B editable first cuts. The workspace also contained CP3-C. The authorized range ended at CP3-B. Nine CP3-C-only paths and the CP3-C edits to shared files stayed in the original checkout. The migration checkout passed the CP3-B baseline after that isolation. [CP0 architecture](../decisions/CP0.md) · [CP1-C platform](../CP1-C.md) · [CP3-B handover](CP3-B.md)

## Public source review

The staging list was built from explicit reviewed paths. The audit checked the entire prospective tree and the staged bytes for private key blocks, known service-token formats, authentication values, credential-bearing URLs, long credential assignments and email addresses. It also checked file types and forbidden paths. There were no matches in the reviewed source. The only binary files were the two already tracked synthetic legacy drum loops, reproducible with the repository's music generator. The V2 caption font is installed separately under its upstream license. Both migration commits use a role address for commit metadata.

The source archive excludes credentials and session material, temporary or ignored files, SQLite databases and companion storage, uploaded source materials, sample builds, browser installations, evidence, caches, generated videos, dependencies and virtual environments. Browser evidence links in older handovers were converted to private evidence references in the published copy. The original documents and files stay in the cloud. CP0's full commercial and research document also stays there. The migration guide adds only the macOS font override, platform-specific Chromium lookup, pinned Playwright dependency and its lock entries, and an ignored local evidence directory.

## Qualification

| Command | Exit | Observed result |
|---|---:|---|
| `XDG_CACHE_HOME=/workspace/.cache make test` | 0 | 241 backend tests in 123.53 s |
| `make timeline-contract test-editor test-commands lint build build-v2` | 0 | Timeline round trip, 25 editor tests, 51 command frontend tests, 62 focused backend command cases, lint, typecheck and both builds |
| `node --test frontend/scripts/check-export-save.mjs` | 0 | 5 tests, for 81 frontend tests total |
| `.venv/bin/python -m pytest backend/tests/test_analysis.py::test_serialized_contract backend/tests/test_first_cut.py::test_wire_and_example` | 0 | 2 serialized contract checks |
| `node frontend/scripts/check-media-browser.cjs` | 0 | Media upload, isolated playback, seek, process restart and logout |
| `node frontend/scripts/check-editor-browser.cjs` | 0 | Production editor, native preview and revision recovery |
| `node frontend/scripts/check-render-browser.cjs` with no flag, then with `--commands`, `--analysis`, and `--first-cut` separately | 0 each | Four production browser regressions with independently verified exports |
| `git diff --check`, `git diff --cached --check`, `sha256sum contracts/timeline-v1/schema.json` | 0 each | Staged whitespace check and frozen schema digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f` |
| `MACOSX_DEPLOYMENT_TARGET=15.0 uv pip install --dry-run --python-platform aarch64-apple-darwin --python-version 3.11 --target /tmp/clipsona-macos-resolution --only-binary :all: --constraint requirements.lock.txt -r requirements-dev.txt` | 0 | 70 packages resolved as wheel candidates for macOS 15 arm64 |

Linux qualification used Python 3.11.18, SQLite 3.53.1, uv 0.13.9, Node 24.22.3, npm 11.19.1, FFmpeg 7.1.5, native Chromium 156.0.8078.79 and Playwright 1.62.1. The Apple Silicon wheel resolution with the older default deployment target failed because the pinned OpenCV wheels start at macOS 15. The lock contains macOS arm64 Node binaries. The migration guide documents codec, font, shell, SQLite and filesystem requirements. Runtime installation, rendering and browser behavior on the Mac itself remain unverified. [Apple Silicon setup](../LOCAL_SETUP_MACOS.md)

## Clone and launch on the Mac

Install uv, Node 24 and FFmpeg with Homebrew. Install and configure DejaVu Sans Bold as described in the setup guide.

```sh
git clone --single-branch --branch migration/cp3b-complete https://github.com/Mithran-07/Clipsona-Demo.git
cd Clipsona-Demo
uv venv --python 3.11 .venv
VIRTUAL_ENV=.venv uv pip install --constraint requirements.lock.txt -r requirements-dev.txt
npm ci --prefix frontend
make build build-v2
```

Run `make api-v2` and `make preview-v2` in separate terminals. Use `make pair-v2` to issue a one-use pairing code and open the editor. For development use `make web-v2` in place of the preview process. [Editor on loopback](http://127.0.0.1:5173/editor.html)

## Private evidence and offline recovery

The private inventory `private-evidence-inventory.tsv` lists 199 workspace evidence items, including a synthetic SQLite registry, registered media, media samples, exports, screenshots and JSON manifests. Use the file download feature to save the evidence you need privately. For a real project store, stop V2 and its workers before copying the directory containing the SQLite database, sidecars and same-named media and renders directories. Preserve their relative layout and owner-only permissions. Use the inventory to copy selected browser evidence separately. This evidence stays outside Git and the source bundle.

The source bundle can be checked with `git bundle verify Clipsona-CP3B.bundle` from a Git repository and cloned with `git clone --branch migration/cp3b-complete Clipsona-CP3B.bundle Clipsona-Demo`. The downloadable verification record identifies the published tip and the bundle checksum. No GitHub migration blockers remained after remote verification.
