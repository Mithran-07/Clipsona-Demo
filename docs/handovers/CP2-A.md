# CP2-A · Server-authoritative editing transactions

**Verdict: PASS.** All 15 editing commands passed cross-runtime qualification. The final run passed 160 backend tests, 81 frontend tests, both production builds and four Chromium suites. A server-generated synthetic first cut opened in Studio, advanced through approved commands and a manual edit, and produced two independently decoded revision-bound MP4 downloads.

## Checkout and preflight

Starting and final HEAD are `4a369f3a58428c35e720869b2941f16f99a469b6` on `work`. The checkout contained the unstaged CP1-C, CP1-B, CP1-I, CP1-A and CP2-B implementations. Git reported no staged changes. The inventory included prior changes to .gitignore, Makefile, the legacy local access guard and Vite profiles, plus the untracked platform, assets, renderer, Studio, contracts, tests, browser scripts and handovers. CP2-A changes are also unstaged. All work stayed in the local checkout.

Preflight covered CP0, all five implementation handovers, the frozen fixtures, the Studio commands, session, editor, timeline, inspectors and API client, the V2 timeline, access, registry, SQLite revisions, renderer and browser harnesses. No applicable AGENTS.md or standalone Gemini architectural report was found in the checkout or supplied files. The CP0 research and checkpoint briefs supplied architectural context. The actual editor and frozen contracts determined field names and behavior.

| Preflight commands | Observed result |
|---|---|
| `XDG_CACHE_HOME=/workspace/.cache make test` | Exit 0, 98 backend tests in 109.08 s |
| `make timeline-contract test-editor lint build build-v2` | Exit 0, timeline fixture round trip, 25 editor tests, Ruff, TypeScript and both production profiles |
| `node --test frontend/scripts/check-export-save.mjs` | Exit 0, five save/export tests |
| `node frontend/scripts/check-media-browser.cjs && node frontend/scripts/check-editor-browser.cjs && node frontend/scripts/check-render-browser.cjs` | Three Chromium suites passed sequentially. Final baseline manifest at `/tmp/cp2b-browser-EPbkq7/manifest.json` |
| `git diff --check` and `sha256sum contracts/timeline-v1/schema.json` | Exit 0, version 1 digest `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f` |

## Decision and behavioral audit

The browser owns transient state, local working snapshots and the existing serialized full-document save coordinator. Command clients can evaluate the same creative operations locally, preview on the server and explicitly publish against a saved base. Both publication paths use the same project service, asset verification, provenance derivation, immutable revisions and receipt storage. Rendering takes the resulting saved revision ID. The pre-implementation decision records the compatibility matrix for every local operation, including prefix sums, ripple, identity, captions, audio and local history. [Architecture decision and behavioral audit](../decisions/CP2-A.md)

| Files added or extended for CP2-A | Responsibility |
|---|---|
| `backend/cutback/v2/edit_contract.py`, `edit_commands.py`, `edit_diff.py` | Closed Pydantic models, pure transformation, selected targets and structured diff |
| `backend/cutback/v2/edit_transactions.py` | Bounded HTTP intake, stateless preview references, commit and trusted synthetic initialization |
| `backend/cutback/v2/api.py`, `projects.py` | Route registration, read-only snapshots with editor authorization, shared prepare/publish and receipt logic |
| `frontend/src/editor/transaction.ts` | Typed wire commands, structural validation and adapter to Studio's existing apply function |
| `contracts/edit-commands-v1/schema.json`, `cases.json` | Machine-readable transaction contract and shared expected timelines |
| `backend/tests/test_edit_commands.py`, `test_edit_transactions.py`, `frontend/scripts/check-commands.mjs`, `Makefile` | Cross-runtime and database checks, including the test-commands entry point |
| `frontend/scripts/command-browser.cjs`, `check-render-browser.cjs` | Private synthetic initialization, preview/approval and manual-edit-to-download qualification |
| `docs/decisions/CP2-A.md`, `docs/handovers/CP2-A.md` | Architecture, audit, protocol and verification record |

## Command contract v1

All 15 discriminators are enumerated in the machine contract, including RemoveMusic. Command objects and the envelope reject extra fields. IDs use the TimelineV1 alphabet and 96-character limit. All positions are integer conform frames. SetClipGain and SetMusicGain take linear integer gain_milli from 0 through 1000. SetClipMute and SetMusicMute take a JSON boolean. AddCaption and UpdateCaption accept all editable cue fields and enforce distinct creation and update preconditions. SetMusic takes a registry asset ID, source offset, gain and mute. A public AddClip, SplitClip or AddCaption carries an explicit stable allocation so later commands in the same transaction can address it. The internal first-cut allocator supplies its own IDs. [Wire schema](../../contracts/edit-commands-v1/schema.json) · [TypeScript definitions](../../frontend/src/editor/transaction.ts)

This example targets a project with the registered video asset `asset_1` and head r1.

```json
{
  "contract_version": 1,
  "base_revision": 1,
  "operation_id": "first-edit",
  "commands": [
    {"type":"AddClip","id":"left","asset_id":"asset_1","at":0,"src_in":0,"src_out":6},
    {"type":"SplitClip","id":"left","frame":4,"new_id":"right"}
  ]
}
```

Changing the second frame to 6 returns 422 INVALID_SPLIT_FRAME at command_index 1. Adding `"origin":"gemini"` to either command returns 422 INVALID_TRANSACTION. Both failures leave the head, historical versions and receipt count intact. Unknown operations, arbitrary field paths, asset descriptors and client-supplied actor or workspace fields fail structural validation.

Both fixture runners start from named timeline states, the same revision envelope, registry and allocated IDs. They compare the full resulting timeline, including gain, mute, cue origin, provenance and source bounds, the affected identifiers and the untouched input. Each also runs the invalid cases. Expected outcomes are stored in the fixture file. The database service separately tests published timestamps, revision identity and derived modified_fields. Coverage includes the 900-frame boundary, one-frame selection from a six-frame source, NFC and inherited whitespace, invalid second commands, absolute captions, source offset exhaustion and scoped ripple. [Shared inputs and expectations](../../contracts/edit-commands-v1/cases.json)

## HTTP and publication

Both routes are private POST operations under `/api/v2/workspaces/{w}/projects/{p}/commands`. Send the paired session cookie, an approved local Origin, X-CSRF-Token, Content-Type application/json, a UUID Idempotency-Key and the strong If-Match tag for base_revision, for example `"rev-1"`. The transport header carries the idempotency identity. The separate operation_id is a bounded workflow label bound into the preview. Each request permits 1–64 ordered commands, 64 KiB of incoming JSON and five seconds of body intake.

| Suffix | Result on success |
|---|---|
| `/preview` | 200 with the base ETag and `{timeline,diff,proposal_ref}`. The proposed timeline uses the base revision/timestamps and includes projected server provenance. Preview reads a consistent SQLite snapshot and creates zero revision or receipt rows. |
| `/commit` | 200 with the accepted TimelineV1 and its strong ETag. To approve a preview, send the identical envelope, base and headers and add its proposal_ref. A direct authorized command commit can omit the reference. A semantic no-op returns its existing revision and records the successful receipt. |

The optional selection is null or one of `{"kind":"clip","id":"…"}`, `{"kind":"caption","id":"…"}`, `{"kind":"music"}` and `{"kind":"range","start":0,"end":6}`. The optional proposal_ref is 64 lowercase hex digits. The application signs the normalized transaction, actor, workspace, project, idempotency key and base ETag with HMAC-SHA256. There is no proposal table. An uncommitted reference is valid in the issuing application instance while its base is current. After an API restart or routing to another instance, preview again. A committed receipt survives restart and can return the historical result.

The diff identifies added/removed clip IDs, before/after source fields, relative order of surviving clips when it changes, derived start/end positions, changed clip audio, cue records, music and total duration. Inserting a clip before another can move its position without reporting a creative reorder. Added items' complete records are in the proposed timeline. The proposal captures net transaction effects. Every intermediate step must validate.

| Failure | Meaning |
|---|---|
| 401 / 403 / 404 | Missing session, insufficient role/CSRF/origin, or unavailable scoped project/asset |
| 408 / 413 / 415 | Intake timed out, exceeded 64 KiB, or used an unsupported content type |
| 428 IF_MATCH_REQUIRED | Strong precondition missing |
| 412 STALE_REVISION | ETag or body base differs from the current head. Fetch and review the current version. |
| 409 KEY_REUSED | Receipt exists for this actor, workspace, endpoint and key with a different normalized payload or precondition |
| 422 | Invalid envelope, missing UUID key, invalid selection/operation/result, or mismatched proposal reference. Semantic failures carry a zero-based command_index. Structural failures include a path where available. |

Access is checked before intake and again in the project transaction. Commit uses BEGIN IMMEDIATE for receipt lookup, head comparison, evaluation, immutable append, head update and receipt insertion. A failed evaluation or write rolls back. Competing distinct commits and a PUT racing a command commit each produced one 200 and one 412. Two simultaneous exact retries returned the same accepted document. A lost-response replay after API restart and a later restore returned the original r2 while the head was r3. Clients should read the current head before adopting a replay as their working base.

## Restoration, selected targets and generated proposals

Local undo restores validated working snapshots, including removed captions and linked audio. A new accepted edit clears local redo. The existing session has a 50-snapshot history and uses a 750 ms autosave debounce, serialized PUT, frozen ambiguous-response retry and explicit conflict resolution. Reopening resets local history. For committed undo, inspect the version history and POST the chosen prior revision to `/versions/{n}/restore` with the **current** If-Match and a new UUID key. To redo, restore the specific pre-undo version the user selected. Tests restored r1 as r3, rejected stale redo and restored r2 as r4. Historical r2 remained byte-equivalent as JSON. An independent intervening edit requires review of the latest head.

Selected clip operations allow trim, delete, split, replace, gain and mute on that ID. Other clip positions may ripple. A scoped edit that would truncate or remove a caption is rejected. Sequence-wide reorder requires an explicit unscoped transaction. Caption scope allows update or removal of its cue. Music scope allows the four music operations. A project range supports clip audio and caption update/removal for items wholly contained in the range. Updated cue bounds must also fit. Scope checks run per command. The scoped trim test compares all fields on the subsequent clip after accounting for its derived positions.

The internal `synthetic_first_cut(path, scope, payload, idempotency_key)` entry takes an authenticated server principal and rechecks project write access before replay or publication. It accepts AddClip, AddCaption and SetMusic against pristine r1 and requires a renderable sequence. It resolves only project registrations and creates stable server UUIDs from the workspace, project, actor, operation, idempotency key, command index and kind. Segment provenance records deterministic origin and the verified asset ID as source evidence. Registry linkage identifies the source, without making a semantic claim about its contents. Repeated initialization cannot overwrite human edits. A test interrupted publication after the revision insert, verified rollback, retried and recovered identical clip and caption IDs. Public commands cannot supply privileged provenance.

Future conversational editing can move through Created → Validated → Previewed → Approved → Committed or Rejected. CP2-A implements the deterministic checks, selected-target rules, bound preview and atomic commit. The application presenting a proposal owns user approval and rejection. A durable proposal inbox, natural-language interpretation and external provider calls are deferred.

## Studio and render evidence

The paired production browser created project `fe78bd51d0dc4cdea1ebcbf9e3c34de6` and uploaded two generated video sources and a generated music bed through the media API. The private first-cut harness published r2. Studio reopened it and displayed deterministic provenance for server-allocated segment `1d1faea1a3e15543ab31e76db052027a`. A five-command preview split that segment, inserted the second source, adjusted clip gain, added a caption and selected music. Its duration diff was 10 → 22 frames. GET timeline and history still returned r2 and exactly two revisions. Approval published r3, whose contents matched preview apart from the revision number and update time.

Studio rendered r3, then the operator controls muted the first clip and changed the caption from `I` to `WIDE TEXT`. Export waited for the manual save and rendered r4. Both downloads were H.264, 720 × 1280 at 30 fps, with stereo AAC at 48 kHz. The independent decoder checked every frame across red 0,4), green [4,16) and blue [16,22). Caption ink occupied [2,10) and widened from 8 to 294 px. On the red span the measured 440 Hz source amplitude dropped from 0.044107 to 0.000000598 while the 880 Hz bed remained near 0.0309. Both files retained the same digest as their protected render records after r4 was published. [Qualification manifest (private cloud evidence) · Reopened Studio (private cloud evidence)

| Revision | Job | Bytes | Download |
|---|---|---:|---|
| r3 approved commands | `5dd935ad8b5e4af29d0d323887804c9f` | 24,881 | MP4 (private cloud evidence) |
| r4 manual edit | `a49ad6d1d66f419082b7df85510587f2` | 31,350 | MP4 (private cloud evidence) |

## Final regression record

Commands ran from the checkout root. The browser commands ran sequentially on loopback with Chromium 156.0.8078.79 and its native sandbox enabled.

| Command | Exit | Result |
|---|---:|---|
| `XDG_CACHE_HOME=/workspace/.cache make test` | 0 | **160 passed in 95.15 s**. Includes all 98 preceding backend tests and 62 CP2-A tests. |
| `make test-commands` | 0 | 51 TypeScript cases and 62 focused backend tests. Both runners executed the same 50 semantic fixtures. The other backend checks cover the schema, exhaustive interior splits on the short fixture and ten transaction cases. |
| `make timeline-contract test-editor lint build build-v2` | 0 | Frozen TimelineV1 round trip, 25 existing editor tests, Ruff, TypeScript, legacy production build and V2 production build. |
| `node --test frontend/scripts/check-export-save.mjs` | 0 | Five save/export tests. Total frontend tests across the three commands is 81. |
| `node frontend/scripts/check-media-browser.cjs` | 0 | Real pairing, upload, playback, seek, restart, project isolation and logout. |
| `node frontend/scripts/check-editor-browser.cjs` | 0 | Saved r8, restored as r17, tested editing and conflict recovery through the production browser. |
| `CP2B_EVIDENCE=/workspace node frontend/scripts/check-render-browser.cjs` | 0 | Existing export suite and two independently verified downloads. Manifest (private cloud evidence) |
| `CP2B_EVIDENCE=/workspace node frontend/scripts/check-render-browser.cjs --commands` | 0 | Synthetic r2, preview and approved r3, manual r4, protected playback and two independently decoded downloads. |
| `git diff --check`, `sha256sum contracts/timeline-v1/schema.json` | 0 | Clean tracked diff and frozen schema digest confirmed. Command contract v1 schema SHA-256 is `0b0909bd1d842be092ffb5b1a306b4a327feecf8ac5dac3ab8e7b6048ea811ff`. |

## Handover to subsequent owners

- **CP3-A** can bind evidence and correction controls to a selected item and saved revision. Show the semantic diff and affected absolute captions before approval. Preserve local dirty state when an external change advances the head. For brand corrections, display the approved profile/version and revalidate the actual saved edit.
- **CP3-B** can turn structured plans into commands referencing registered assets, and publish a synthetic initialization through the internal boundary. Pin the source evidence, profile and revision for strategy comparisons. Profile authorization, factual reference observations and brand validation belong to their later contracts. The synthetic fixture supplies editing and render evidence only.
- **Conversational editing** should pass the user's explicit selection, retain the reviewed proposal reference and key, and re-preview after a stale base. Unsupported requests need explicit rejection. Persist proposal lifecycle or cross-instance signing only when that workflow is introduced.

Browser frame lock, physical speaker output and Tamil glyph shaping retain their prior unverified status. Live generation, reference analysis and conversational UI are deferred.
