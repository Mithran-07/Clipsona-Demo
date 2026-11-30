# CP2-A · Editing commands and revision publication

## Decision before implementation

Studio keeps pointer, playback, selection and working history in memory. Its 750 ms debounced full-document PUT remains the manual publication path. A closed, versioned command vocabulary addresses registered assets and timeline objects by ID. The TypeScript adapter delegates transformations to Studio's existing apply function. Python evaluates the same operations against an immutable base, with project-owned asset descriptors supplied by the caller. Each intermediate timeline must be valid. Shared positive and negative fixtures exercise both implementations.

Preview evaluates in an authorized snapshot and returns a semantic diff. Commit binds the same body to a strong head precondition under the existing SQLite write transaction. Stateless proposal references bind actor, project, payload, key and base. The existing revision service owns provenance, immutable history, no-op detection and replay. A separate in-process entry point can initialize a pristine project using deterministic server IDs and source-linked synthetic provenance. Public requests have no origin override.

## Compatibility matrix from the local engine

All rows run through apply(previous, cmd) on a clone, then recompute sequence start/end by prefix sums of src_out minus src_in, clip absolute captions at a shortened project tail, remove zero-length cues, and validate the entire document. Failure leaves the original untouched. Registered descriptors persist after their final use. Music retains its global start and nonlooping source offset across video edits.

| Studio command and input | Wire command | Mutation, checks and identity |
|---|---|---|
| add(asset, at, first, last, id) | AddClip | Insert at boundary 0…length, register video once, assign ID, unity/unmuted linked audio and manual provenance. Source interval must have at least one frame. |
| delete(id) | DeleteClip | Remove existing segment. Last deletion permits an empty sequence. |
| trim(id, first, last) | TrimClip | Replace source interval within decoded frames. Keep ID, audio and lineage. Ripple following positions. |
| split(id, frame, newId) | SplitClip | Interior project frame maps to src_in + frame − start. Left keeps ID and lineage. Right gets new ID and manual provenance, same asset and audio. |
| move(id, to) | ReorderClip | Remove then insert at final index 0…length−1. Preserve source and creative fields. |
| replace(id, asset, first) | ReplaceClip | Register video, preserve segment duration/ID/audio/provenance. Reject negative in or insufficient remaining frames. |
| audio(id, value) | SetClipGain, SetClipMute | Require linked source audio. Replace designated field only. Gain uses linear integer thousandths. |
| caption(value) | AddCaption, UpdateCaption | Explicit create/update precondition. Full editable cue, NFC text, nonblank, 1–160 code points, absolute nonoverlapping half-open range, x/y 0…1000, demo-bold, size 12…100. Create manual, update retains origin. |
| removeCaption(id) | RemoveCaption | Remove existing cue only. |
| music(asset, first, audio) | SetMusic, SetMusicGain, SetMusicMute, RemoveMusic | Register music once, set track, offset and audio, or clear lane. Individual controls preserve other fields. Offset within source, playback pads silence after source end. |

validate checks distinct asset/segment/cue IDs, 64 assets, 120 clips, 60 cues and 900 frames. activeSegment uses half-open boundaries. EditHistory.push retains 50 snapshots and clears redo. EditHistory.step restores a working snapshot. reconcile overlays editable content on the last accepted envelope and recovers server-owned provenance by ID. Server publication derives modified_fields for source/asset/audio edits. Derived positions do not mark a creative change. Reopening clears local history. Committed undo and redo explicitly restore a chosen immutable revision against the reviewed head, creating a new revision.
