# CP1-C platform handover

**Verdict: PASS for CP1-C.** The local platform can persist and reopen an editable timeline. It checks source bounds against the project registry, serializes competing saves, and stores each accepted response alongside its write. The two-asset fixture and its manual edit survive TypeScript execution, Python validation and SQLite retrieval without a field changing. This is the contract for CP1-A and CP1-B. Human review of the unstaged changes is next.

Starting and verification HEAD: `4a369f3a58428c35e720869b2941f16f99a469b6`, branch `work`. Preflight found a clean tree, no applicable AGENTS.md, the approved CP0 spec in the shared workspace, and the same eleven legacy tests. The original EditPlan, media processing and rendered outputs retain their v1 contracts.

## Contract and ownership

| Artifact | Purpose |
|---|---|
| [timeline.py](../backend/cutback/v2/timeline.py) | Authoritative strict Pydantic models, cross-field constraints and empty-project/renderability rules |
| [timelineV1.ts](../frontend/src/timelineV1.ts) | Editor wire types, separately named from legacy frontend types |
| [schema.json](../contracts/timeline-v1/schema.json) | Generated JSON Schema 2020-12 for structural constraints; interval, provenance and ownership checks also require the server |
| [golden.json](../contracts/timeline-v1/golden.json) / [modified.json](../contracts/timeline-v1/modified.json) | Complete API response examples for revisions 2 and 3. The six-frame first asset is deliberately shorter than one beat. The second segment changes from source [15,45) to [15,39); the project drops from 36 to 30 frames, and the caption changes. |
| [invalid.json](../contracts/timeline-v1/invalid.json) | Named negative vectors applied to golden.json. Walk each path to the parent (decimal component indexes a list), then set the last key to value. Each resulting document must be refused. |

Version: `schema_version=1`. SHA-256 of the checked-in schema bytes: `7dca72c8b3aa041ee96a7b4984480cd8008690b25e9b376b759aa6ac7940859f`. Regenerate with `PYTHONPATH=backend .venv/bin/python scripts/timeline_schema.py`. Treat a wire change as a shared-contract review: update Pydantic, generated JSON, TS, fixtures and digest together. Backend tests also compare the published schema with the model.

- **Editor-owned:** order, stable edit IDs, registered asset selection, source in/out, linked source audio, caption text/timing/position/size, music selection/offset/mute/gain. Sources use integer frames of the 30 fps conform; all intervals are half-open. Send derived start/end prefix sums. The API independently computes them and rejects disagreement. A positive span is at least one frame. Maximum project duration is 900 frames, with 120 segments, 60 captions and 64 asset descriptors.
- **Registry-owned:** every field of MediaRef. Copy the complete descriptor from the project asset list, including decoded frame count and registry version. The snapshot stores these descriptors. Registry metadata cannot be created or extended by PUT. An asset mentioned only in a segment is invalid; an unreferenced descriptor is still checked.
- **Server-owned:** workspace and project IDs, revision, UTC creation/update times, profile pin, provenance and future billing lineage. Echo the last acknowledged server envelope when saving. CP1 creates manual projects with a null profile pin. A new manual segment uses `{origin:"manual",decision_id:<segment id>,evidence_ids:[],reason:"",modified_fields:[]}`. Echo existing provenance on edit. The server records changed source/gain fields itself. New captions have manual origin. Non-null invented profile pins, origin/evidence changes and draft-lineage headers are rejected.
- **Media conventions:** 720×1280, 30/1, H.264/AAC, cover, 48 kHz. Gain is 0–1000 linear, position is 0–1000 on each axis, caption text is NFC, and the one allowed font ID is demo-bold. No overlapping cues. Music has its own asset and source offset in project frames. Empty documents save normally; `require_renderable()` raises for an empty sequence. Future render code must call it after authorization and registry validation on the pinned revision.

## Private launch and API examples

Use **one** loopback profile on port 8000. From the repository root run `make api-v2`; in another local terminal run `make pair-v2`. Both must use the same working directory or absolute `CUTBACK_V2_DB`. The default is the ignored `.cutback-v2/projects.sqlite3`. Pairing issues a five-minute, single-use code only to an interactive terminal. Keep that value local. Pairing is limited to ten attempts per minute per process. The seeded actor is local, owner of w_demo. Membership is rechecked on every operation including replay. The session lasts eight hours.

Use the returned HttpOnly, SameSite=Strict cookie and X-CSRF-Token for subsequent writes. Send Origin matching an approved local API/UI origin (localhost or 127.0.0.1 on port 8000 or 5173). V2 accepts loopback peers and approved hosts only. The launch target disables proxy headers. The V2 factory has no static mount, legacy router or media HTTP handler. Existing `make api-mock` / `make api` select the separate loopback legacy application, including its built UI; `make web` is the optional local legacy frontend. Use these loopback targets instead of older onboarding examples that specify a wildcard host. The two wildcard listeners started during onboarding were stopped. No server needs to stay running after this checkpoint.

Example exchange (IDs/tokens abbreviated; use a fresh UUID for each indicated key):

```http
POST /api/v2/session
Origin: http://127.0.0.1:8000
Content-Type: application/json

{"code":"<one-time terminal code>"}
```

Response 200 sets the session cookie and returns `{user:{id,display_name},csrf_token,expires_at}`. GET the same route to recover the token after refresh. DELETE logs out. The remaining examples assume the session cookie; for writes include the approved Origin, CSRF token and Idempotency-Key. Prefix workspace routes with `/api/v2/workspaces/{w}`.

| Method and workspace path | Request | Successful response |
|---|---|---|
| POST /projects | `{"name":"November reel","mode":"manual"}` | 201, ETag `"rev-1"`, e.g. `{"id":"p1","name":"November reel","workspace_id":"w_demo","mode":"manual","head_revision":1,"updated_at":"2026-11-29T00:00:00Z"}` |
| GET /projects, GET /projects/{p} | No body | Paginated summaries, or one summary with current ETag |
| GET /projects/{p}/timeline | No body | Full TimelineV1 plus strong ETag |
| PUT /projects/{p}/timeline | Full base document with edited fields, Idempotency-Key and If-Match, e.g. `"rev-2"` | 200, full accepted timeline with ETag `"rev-3"`; valid identical content returns the existing revision |
| GET /projects/{p}/versions | No body | items with revision, parent_revision, source, author_id and created_at |
| GET /projects/{p}/versions/{n} | No body | Immutable full TimelineV1, ETag for n |
| POST /projects/{p}/versions/{n}/restore | Empty body or {}, key and If-Match for **current head** | Copies n into a fresh head, records restore:n and returns it. Retrying the original request returns the original restoration. |
| GET /projects/{p}/assets, GET /assets/{a} | No body | List or one registry descriptor. No storage paths in the response. |
| GET /api/v2/workspaces (absolute path) | No body | Current actor's workspace IDs, names and roles |

Lists use `{items,next_cursor}`, limit 1–50. Send next_cursor back as cursor. Project/asset/workspace lists sort by opaque ID; revisions sort by revision number. For an executable **full PUT request example**, read golden.json as the last accepted response, change only sequence[1].src_out to 39, sequence[1].end to 30 and captions[0].text to "Aru Glow Studio". Send this full document with base revision 2 and its ETag. modified.json illustrates the response, including the server-derived modified_fields. In a real project use its issued IDs and timestamps.

**Autosave for CP1-A.** Hold the server response and ETag as the acknowledged base. Debounce edits (~750 ms), serialize saves, keep live edits made during the request in a separate pending buffer, and allocate one UUID per logical save. On timeout resend exactly the frozen body, verb/path, key and precondition. A replay returns the original response and original ETag even after head advances. Never blindly assign a replay as the latest head; reload if uncertain. Before sending pending edits, reconcile them onto the acknowledged response and use a new key/ETag. Missing If-Match → 428, stale head → 412 with current_revision, reused key with changed payload/precondition → 409. On 412 pause autosave, preserve local work, fetch current head and resolve explicitly. On 422 keep local edits and show field or object error. A registry/foreign resource lookup returns 404; missing session returns 401, a visible workspace with insufficient write role returns 403. The service checks access before reading idempotency records.

## Storage and CP1-B integration

Migration 001 creates users, sessions, pairing, workspaces, memberships, projects, assets, revisions, requests and migrations. One transaction initializes and seeds a new local file. Unknown versions fail closed. Each connection enables foreign keys; WAL and a five-second busy timeout are used. A composite deferred FK binds a project head to a real revision in that project. Update/delete triggers protect history. BEGIN IMMEDIATE serializes head checks, immutable insert, head movement and idempotency record. Exceptions roll back the transaction. Reads use a consistent snapshot. Request records store the normalized request fingerprint and the original response/status/ETag, scoped to actor/workspace/operation/key. This private prototype retains revision and retry records for the life of the local DB.

CP1-B owns conforming and probing, which occur outside the write transaction. Allocate server-generated asset IDs, keep original names as labels, verify kind, decoded dimensions, frame count and audio presence on the conform. For music use null dimensions, audio=true and duration expressed in 30 fps frames. After staging verified private media, call `store.register_asset(db, workspace, project, MediaRef(...))` inside an authorized project write transaction. It generates and returns an opaque storage key, independent of every uploaded path/label. Use it as the directory under the private media root for fixed variant names (original/conform/proxy). Publish staged bytes before commit and clean orphaned staging/keys after failures. CP1-C records metadata and private keys only; no ingest, streaming or file-movement endpoints are included. Verified descriptors do not change in place. Allocate a new asset ID for a different conform or replacement. Asset references must belong to the project even if another project belongs to the same workspace.

CP1-A consumes the TypeScript definitions, the registry descriptor list and the current/versions/save routes. It can develop from the golden fixtures until CP1-B supplies ready assets. The future CP2 adapter takes validated legacy EditPlan + trusted asset mapping + pinned workspace/project revision, converts seconds to bounded conform frames, attaches decision evidence through a trusted server path, validates the resulting TimelineV1, and never mutates an old EditPlan. No browser can invoke that path today. CP1-C rejects the CP0 sub-beat overrun row; the legacy planner itself is unchanged.

## Verification record and file inventory

All commands ran from the repository root using the installed Python 3.11 and Node 24 environment. Both preflight and final lint run Ruff over backend and scripts plus the frontend TypeScript no-emit check. Build runs typecheck and Vite production bundling.

| Check | Command and result |
|---|---|
| Preflight | `git status --short --branch`, `git rev-parse HEAD`, source/manifests/CP0 inspection; `XDG_CACHE_HOME=/workspace/.cache make test` → 11 passed in 19.86 s, exit 0. `make lint && make build` → exit 0. |
| Schema | `PYTHONPATH=backend .venv/bin/python scripts/timeline_schema.py`, `sha256sum contracts/timeline-v1/schema.json` → digest above, exit 0. |
| Executable TypeScript contract | `make timeline-contract` → exit 0. The pinned compiler checks both literal fixtures against TimelineV1, then Node executes the typed consumer, verifies source-frame arithmetic, detects an invalid fixture, and serializes the two documents. An initial probe of the legacy TypeScript compiler JS API failed on TS7; the shipped check uses the installed compiler CLI. No new dependencies. |
| Focused development run | `.venv/bin/python -m pytest -q backend/tests/test_platform_v2.py` → exit 0 on the initial 23-case suite. Two further cases covering rollback/same-workspace asset scope and the legacy launch boundary were included in the final suite. |
| Final backend suite | `XDG_CACHE_HOME=/workspace/.cache make test` → **36 passed in 18.62 s**, exit 0 (11 existing, 25 new). Includes actual TS output → strict Pydantic → registered assets + SQLite saves and reopened historical reads, exact JSON equality for both fixtures. |
| Database and API | Same suite: migration rerun retains one version, PRAGMA foreign_keys=1, invalid FK rejected, foreign_key_check empty; direct historical UPDATE rejected. Concurrent separate connections get 200/412. Tests also exercise no-op, immutable historical read, restore, restart, key conflict, rollback, cross-workspace access, same-workspace foreign asset injection, revoked membership on replay, forged envelope/lineage, invalid fixture set, music/caption/length limits, and profile isolation. |
| Frontend and lint | `make lint && make build` → exit 0. |
| Process restart | `PYTHONPATH=backend .venv/bin/python /tmp/cp1-restart.py` → exit 0. One-time local smoke with a temporary DB: start Uvicorn on 127.0.0.1:8000, pair, create, read timeline; stop process, start a second Uvicorn process, reuse cookie, GET exact saved revision and ETag (200), GET legacy health (404), stop. Persistent reproducible app-reopen test is test_save_retry_history_restore_and_restart in the suite. |
| Working tree | `git diff --check` → exit 0. All changes unstaged. No new migration run against user data was needed for verification. |

**Modified tracked files:** .gitignore, Makefile, backend/cutback/api.py. **New files:** backend/cutback/v2/{__init__.py,access.py,api.py,migration_001.sql,pair.py,projects.py,store.py,timeline.py}; backend/tests/test_platform_v2.py; contracts/timeline-v1/{schema.json,golden.json,modified.json,invalid.json}; frontend/src/timelineV1.ts; frontend/scripts/{check-timeline.mjs,roundtrip.ts}; scripts/timeline_schema.py; this document.

**Review boundary.** The local seeded session and two-workspace test data demonstrate access control for these endpoints. They do not establish production tenancy, remote identity, brand approval, rendering, or end-user editor behavior. Non-null pinned profile IDs are representable on the wire; no profile can be assigned through this manual-only API. CP1-A and CP1-B can consume this version after human review and their own checkpoint authorization. No dependency, lockfile, billing, model or deployment changes are required.
