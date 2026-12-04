# CP3-C · Scoped editing instructions in Studio

**PASS.** A reviewer used typed instructions to trim a generated clip, lower background music, change a caption and mute linked source audio. Studio showed the changes before publishing each revision. Rejecting a proposal left the project untouched. Safe undo recovered a manual edit, and the final saved revision played and exported in production Chromium. The interpreter uses a bounded deterministic grammar. Browser evidence (private cloud evidence)

## Checkout and preflight

Branch `work`, HEAD `4a369f3a58428c35e720869b2941f16f99a469b6`. The existing checkout contained all prior checkpoints, four modified tracked files and 102 untracked files. The implementation and handover are unstaged. The index is empty. The CP0 specification, CP1–CP3-B handovers, V2 revision and media services, analysis contracts and providers, first-cut planner, command executor, Studio reducer, save coordinator and rendering qualifications were reviewed. No applicable AGENTS.md was found. [CP2-A command boundary](CP2-A.md) · [CP3-B verification](CP3-B.md)

Before implementation, the backend passed 241 tests in 114.96 s. The frontend passed 25 editor, 51 command and five export/save tests. Timeline contract checks, lint, the legacy and V2 builds and the six production Chromium suites passed. The known media seek assertion passed at preflight and final qualification.

## Supported instructions

Choose a clip on the timeline, click a caption cue, or click the music lane. Open **Editing assistant** in the inspector. The selected target and the instruction appear together. These examples use the production grammar.

| Target | Accepted example | CP2-A command |
|---|---|---|
| Clip with linked audio | `Mute this clip`, `Unmute this clip` | SetClipMute, with the selected segment ID |
| Clip with linked audio | `Set this clip volume to 50%` | SetClipGain, gain_milli 500 |
| Current music asset | `Set background music volume to 20%` | SetMusicGain, gain_milli 200 |
| Current music asset | `Mute background music`, `Unmute background music` | SetMusicMute |
| Clip | `Shorten this clip by 0.5 seconds` | TrimClip, subtract 15 frames from src_out |
| Clip | `Remove one second from the beginning of this clip` | TrimClip, add 30 frames to src_in |
| Clip | `Remove five frames from the end of this clip` | TrimClip, subtract 5 from src_out |
| Caption | `Change this caption to "New Collection"` | UpdateCaption, replace text and copy saved geometry, timing and font |

The parser accepts case variations, optional “please”, a terminal period, and selected synonyms such as “trim”, “start”, “selected clip”, “gain” and “update the selected caption”. Supply one instruction at a time. Seconds convert at 30 fps with decimal arithmetic, rounding halfway values upward. An explicit frame count must be integral. A trim must remove at least one frame and leave at least one source frame. Numeric percentage × 10 gives linear gain_milli. The range is 0–100% in 0.1% increments. Invalid values are rejected. Quoted caption content uses NFC and the existing 160-character limit.

“Make it better”, “Fix the whole video”, “Make this cinematic” and “Remove the bad parts” return a clarification with supported examples. Missing selection identifies the required target kind. An unavailable target or silent source returns an error. Requests that already match the saved value produce no revision. [Interpreter and mappings](../../backend/cutback/v2/assistant/intents.py)

## Intent, scope and review

The provider boundary takes a closed request containing the base revision, original instruction and target. Its typed result contains the target and one of mute, volume, trim or caption text. The server assigns origin and warnings in the proposal. The production path is deterministic. The fixture adapter for tests must return the same authorized target and understood operation. Its output receives strict structural validation. Forged origins, opaque commands, other targets, JSON Patch, effects, executable instructions and filesystem operations fail validation. Quoted captions are rendered as text. No inference service receives instructions or media.

The server resolves the segment ID, cue ID or registered music asset ID from the authorized saved timeline. It builds one CP2-A command and selection. The shared execution service validates this command against the current catalog and evaluates it. An independent check constructs the expected whole document from the saved state and the interpreted operation, then compares it with the evaluated result before persistence or provenance derivation. A mismatched identity, unrelated source interval, audio value, caption, media record or derived position invalidates the operation. The check runs during both review and approval.

For a trim, the expected document changes exactly one source edge, recomputes downstream positions and clips caption ends to the new duration. A cue starting at or beyond the new end is removed. The scoped assistant trim permits these canonical caption consequences and lists them in the diff. Ordinary CP2-A selected commands retain their existing scope rules. Tests cover both a shortened cue and a removed cue. [Command execution](../../backend/cutback/v2/edit_transactions.py) · [Scope regression tests](../../backend/tests/test_assistant.py)

## Protected API and lifecycle

Routes are relative to `/api/v2/workspaces/{w}/projects/{p}/assistant/proposals`. All operations require a paired session and editor or owner membership. Mutations require the allowed Origin, CSRF token and UUID Idempotency-Key. Creation and approval require a strong `If-Match: "rev-N"`. POST bodies use application/json.

| Operation | Request | Success |
|---|---|---|
| POST collection | `{"base_revision":2,"instruction":"Mute this clip","target":{"kind":"clip","id":"seg_1"}}` | 200, review envelope and base ETag |
| GET `/{id}` | Session cookie | 200, actor-scoped review with private/no-store caching |
| POST `/{id}/approve` | `{}`, approval key and reviewed ETag | 200, saved TimelineV1 and new revision ETag |
| DELETE `/{id}` | CSRF and idempotency key | 200 with `{"discarded":true}`, also safe to repeat |
| POST existing project route `/versions/{base}/restore` | `{}`, fresh key and ETag of the approved head | 200, restored content as a new revision |

The restore route's full path is `/api/v2/workspaces/{w}/projects/{p}/versions/{base}/restore`. Assistant creation changes only the in-memory review cache. The version-1 proposal binds workspace, project, ID, base revision, original instruction, target and typed interpretation, origin, typed command, CP2-A semantic diff, warnings, unsupported aspects and UTC expiry. The diff supplies before/after values for source intervals, derived positions, audio, captions, music and duration. A rejected instruction returns a structured error separately.

Reviews are actor-scoped, expire in ten minutes and occupy at most 64 entries per process. One operation enters the review lock at a time with a 250 ms admission timeout. Request bodies allow 4 KiB for creation and 256 bytes for approval with a five-second read deadline. The parser handles at most 512 characters, compiles one command and traverses a TimelineV1-bounded document. Overload returns 429, missing preconditions 428, stale revision 412, missing/inaccessible/expired review 404, invalid request or clarification 422, invalid media type 415 and oversized request 413.

A repeated creation key with the same live request returns its original review. Different content with that key conflicts. Approval uses only the server-held transaction, validates the live base again, and writes the revision and approval receipt in the same SQLite transaction. The receipt binds actor, workspace, project route, proposal ID, key and ETag. An exact retry can recover a committed revision after a restart or a later edit. Unpublished reviews expire on restart. Discarding or recreating a review cannot rebind an earlier approval URL. Authorization precedes receipt lookup. [Proposal routes and envelope](../../backend/cutback/v2/assistant/http.py)

## Studio reconciliation and undo

Generation waits for the same save coordinator used for export. A manual edit made during generation, or after a review appears, invalidates the displayed proposal. Changing the selected target, instruction or saved base also prevents applying that review. Applying requires its own click. Reject and close discard the pending review. A conflict or HTTP failure leaves the user's editable document intact. Studio shows actionable clarification and lets the user generate a fresh review. A lost approval response can be retried with its original key.

After approval, Studio reads the current project head through the ordinary revision API. Pending manual changes enter the existing conflict flow, and a delayed response cannot rewind a newer local base. The panel identifies the exact approved instruction and revision. Undo restores that proposal's parent only while the approved revision is current, with no intervening local edit or unresolved save. The server compares the ETag inside the write transaction. A later revision produces a 412 or disables the shortcut and directs the reviewer to History. A successful guarded restore recovers the previous manual undo history. Prior revisions and exports stay accessible. [Review UI](../../frontend/src/editor/Assistant.tsx) · [Save coordinator](../../frontend/src/editor/session.ts)

## Browser and export evidence

Chromium 156.0.8078.79 used project `bf800fd0db134802a5e37adfce86fbcb`. The generated timeline was r2, the approved trim r3, the music change r4, the caption update r5 and the manual gain edit r6. Mute was approved at r7, safely undone at r8 and applied again at r9. The final export played to 0.208 s during the native browser playback check at 720 × 1280. Original timeline (private cloud evidence) · Final timeline (private cloud evidence)

| Independently verified result | Generated r2 | Edited r9 |
|---|---:|---:|
| Decoded frames / matching source-frame barcodes | 360 / 360 | 355 / 355 |
| Selected tone clip source interval | [80, 110) | [85, 110) |
| Measured 440 Hz amplitude on that clip | 0.088487 | 0.000000 |
| Measured 240 Hz bed amplitude at the first pulse | 0.064694 | 0.043074 |
| Opening caption / visible frame range / measured half-scale width | “I” / [0, 90) / 4 px | “New Collection” / [0, 90) / 195 px |
| Maximum RGB channel error at source color marker | 4 | 4 |
| Immutable render job | `8317aad6cb2646bdbd7fb30d532057bd` | `df0a086210054a5b9d24f1d4875fdcd7` |
| Downloaded MP4 SHA-256 | `6bcecfe4160c0d27b68b2ee98c03c768aa54cfcbf96bc2c2be1010639634c446` | `f988cd1a1506b267f0b3f70be1a67868eae8c103bfee1c9dceda2eb812a9fdfb` |

The bed gain went from 300 to 200. The measured amplitude ratio was 0.6658, against the requested ratio of 2/3. The selected clip's source trim removed five frames and the other source selections retained their bounds. Generated MP4 (private cloud evidence) · Final MP4 (private cloud evidence) · Export screenshot (private cloud evidence)

Production Chromium paired to the private API, created a project, uploaded authorized synthetic references, two originals and music, ran analysis, compared competing reference pacing, and approved a deterministic first cut. It rejected the first trim and read the identical saved timeline, then posted a new proposal and approved it. It changed music and caption settings, attempted “Make this cinematic”, and verified that the unsupported instruction left the saved document intact. A manual gain change invalidated an existing mute review and disabled stale undo. A new review used the acknowledged manual save. The browser applied mute, used the guarded undo, verified the restored sequence and caption, and applied mute again. It reopened the saved timeline, downloaded both MP4s and played the final export through a native video element. Reviewed instructions (private cloud evidence) · Trim review screenshot (private cloud evidence) · Final approval screenshot (private cloud evidence)

The frame oracle independently decoded eight authored luminance bands that encode the frame number. The existing source-color markers distinguish the two original videos. It checked every decoded frame against its original source and exact expected frame number. Separate assertions checked the requested trim against the original timeline and every unrelated source range and audio setting. PCM checks measured the 440 Hz source signal, mute and silence, and the 240 Hz background bed at an authored pulse and after music exhaustion. White caption ink was measured across all frames. The browser retrieved the historical revision and downloaded its earlier export again to verify its original SHA-256. [Frame-number oracle](../../scripts/assistant_output_check.py) · Media measurements (private cloud evidence)

## Files and regression checks

| Files added or changed in CP3-C | Purpose |
|---|---|
| `backend/cutback/v2/assistant/{__init__,intents,http}.py` | Typed grammar, deterministic and fixture interpreters, closed command mapping, post-evaluation scope checks, protected review endpoints |
| `backend/cutback/v2/{api,edit_commands,edit_transactions,request_body,planning/http}.py` | Register assistant service, share authoritative execution and bounded request reading, support checked trim ripple |
| `frontend/src/editor/{Assistant.tsx,Editor.tsx,session.ts}`, `frontend/src/mediaApi.ts` | Target selection, instruction review, structured diff, stable approval retry, manual-save coordination and guarded undo |
| `backend/tests/test_assistant.py`, `frontend/scripts/check-export-save.mjs` | Grammar, provider, scope, race, expiry, replay, restoration and manual session regressions |
| `scripts/{cp3b_fixtures,assistant_output_check}.py`, `frontend/scripts/{check-render-browser,first-cut-browser,assistant-browser}.cjs` | Marked sources, exact-frame oracle and production browser qualification |
| `docs/handovers/CP3-C.md` | Acceptance and evidence record |

All final commands below ran at the checkout root. Each exited 0. Focused backend tests overlap the full suite.

| Commands | Result |
|---|---|
| `make test` | 296 backend tests passed in 100.09 s, including the 241 preflight tests. |
| `.venv/bin/python -m pytest backend/tests/test_assistant.py backend/tests/test_analysis.py::test_serialized_contract backend/tests/test_first_cut.py::test_wire_and_example` | 57 passed in 3.01 s, including 55 new assistant cases and both prior serialized contract checks. |
| `make timeline-contract test-editor test-commands lint build build-v2` | Frozen schema checks, 25 frontend editor tests, 51 frontend command tests, 62 focused backend cases, Ruff, TypeScript and both production builds passed. |
| `node --test frontend/scripts/check-export-save.mjs` | Seven tests passed, giving 83 frontend tests in total. |
| `node frontend/scripts/check-media-browser.cjs` and `node frontend/scripts/check-editor-browser.cjs` | Protected media/seek/restart and manual Studio regressions passed. |
| `node frontend/scripts/check-render-browser.cjs` and the same command with `--commands`, `--analysis` and `--first-cut` separately | Four project, render, command, analysis and first-cut regressions passed. |
| `node frontend/scripts/check-render-browser.cjs --assistant` | Production assistant qualification, independent media checks and historical download passed. |
| `git diff --check` and `sha256sum contracts/timeline-v1/schema.json` | Frozen digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. |

The first development browser run found that a populated textarea's accessible name changed after rejection. An explicit accessible label fixed it. The qualification then exercised the same field through repeated reviews. The seven final browser suites ran sequentially using Chromium's native sandbox.

## Limits and CP4 qualification

The verified workflow uses bounded English instructions and synthetic media. Open-ended creative direction, multiple commands per utterance, speech understanding, multilingual intent accuracy, real provider output and Tamil glyph shaping remain unverified. The browser measurements cover one local Chromium build and the specified fixtures.

CP4 release qualification still needs rights-cleared real footage and scripts, representative browsers and devices, extended load and expiry behavior, and human review of editing intent and accessibility. Any future inference provider needs independent eligibility, consent, retention and accuracy review before media transmission.
