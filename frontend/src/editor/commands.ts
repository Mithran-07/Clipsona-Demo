import type { Audio, CaptionV1, MediaRef, SegmentV1, TimelineV1 } from "../timelineV1";

export type Command =
  | { type: "add"; asset: MediaRef; at: number; first: number; last: number; id: string }
  | { type: "trim"; id: string; first: number; last: number }
  | { type: "split"; id: string; frame: number; newId: string }
  | { type: "move"; id: string; to: number }
  | { type: "delete"; id: string }
  | { type: "replace"; id: string; asset: MediaRef; first: number }
  | { type: "audio"; id: string; value: Audio }
  | { type: "caption"; value: CaptionV1 }
  | { type: "removeCaption"; id: string }
  | { type: "music"; asset: MediaRef | null; first: number; audio: Audio };

export const duration = (doc: TimelineV1) => doc.sequence.at(-1)?.end ?? 0;
export const activeSegment = (doc: TimelineV1, frame: number) => doc.sequence.find(s => s.start <= frame && frame < s.end);
export const sourceFrame = (s: SegmentV1, frame: number) => s.src_in + frame - s.start;
export const manual = (id: string) => ({ origin: "manual" as const, decision_id: id, evidence_ids: [], reason: "", modified_fields: [] });
export const unity = () => ({ mute: false, gain_milli: 1000 });

function check(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}
function integer(value: number, min: number, max: number, label: string) {
  check(Number.isInteger(value) && value >= min && value <= max, label + " must be a whole number from " + min + " to " + max + ".");
}
function audio(value: Audio) {
  integer(value.gain_milli, 0, 1000, "Gain");
  check(typeof value.mute === "boolean", "Choose a mute setting.");
}
function register(doc: TimelineV1, asset: MediaRef, kind: MediaRef["kind"]) {
  check(asset.kind === kind, "Select a registered " + kind + " asset.");
  if (!doc.assets.some(a => a.id === asset.id)) doc.assets.push(asset);
}
export function validate(doc: TimelineV1) {
  check(doc.assets.length <= 64 && doc.sequence.length <= 120 && doc.captions.length <= 60, "Timeline item limit reached.");
  const ids = [...doc.assets, ...doc.sequence, ...doc.captions].map(item => item.id);
  check(ids.every(id => /^[A-Za-z0-9_-]{1,96}$/.test(id)) && new Set(ids).size === ids.length, "Timeline IDs must be distinct.");
  let end = 0;
  for (const s of doc.sequence) {
    const asset = doc.assets.find(a => a.id === s.asset_id && a.kind === "video");
    check(asset, "Video asset is unavailable.");
    integer(s.src_in, 0, asset.frame_count - 1, "Source in");
    integer(s.src_out, s.src_in + 1, asset.frame_count, "Source out");
    check(s.start === end, "Sequence must be contiguous.");
    end += s.src_out - s.src_in;
    check(s.end === end && end <= 900, "Project length must fit within 900 frames.");
    audio(s.audio);
  }
  let previous = 0;
  for (const c of [...doc.captions].sort((a,b) => a.start - b.start)) {
    integer(c.start, 0, end - 1, "Caption start");
    integer(c.end, c.start + 1, end, "Caption end");
    check(c.start >= previous, "Captions must not overlap.");
    previous = c.end;
    check(c.text.trim() && [...c.text].length <= 160 && c.text === c.text.normalize("NFC"), "Enter 1–160 characters of caption text.");
    integer(c.x, 0, 1000, "Horizontal position");
    integer(c.y, 0, 1000, "Vertical position");
    integer(c.size_px, 12, 100, "Font size");
    check(c.font_id === "demo-bold", "Choose the approved caption font.");
  }
  if (doc.music) {
    const asset = doc.assets.find(a => a.id === doc.music!.asset_id && a.kind === "music");
    check(asset, "Select a registered music asset.");
    integer(doc.music.src_in, 0, asset.frame_count - 1, "Music offset");
    audio(doc.music);
  }
}

export function apply(previous: TimelineV1, cmd: Command) {
  const doc = structuredClone(previous);
  const seq = doc.sequence;
  const index = "id" in cmd ? seq.findIndex(s => s.id === cmd.id) : -1;
  const segment = seq[index];
  if ("id" in cmd && cmd.type !== "add" && cmd.type !== "removeCaption") check(segment, "Select a clip in the timeline.");
  switch (cmd.type) {
    case "add":
      integer(cmd.at, 0, seq.length, "Insert position");
      register(doc, cmd.asset, "video");
      seq.splice(cmd.at, 0, { id: cmd.id, asset_id: cmd.asset.id, src_in: cmd.first, src_out: cmd.last,
        start: 0, end: 0, audio: unity(), provenance: manual(cmd.id) });
      break;
    case "trim":
      segment.src_in = cmd.first;
      segment.src_out = cmd.last;
      break;
    case "split": {
      integer(cmd.frame, segment.start + 1, segment.end - 1, "Split frame inside the clip");
      const cut = sourceFrame(segment, cmd.frame);
      seq.splice(index + 1, 0, { ...segment, id: cmd.newId, src_in: cut, provenance: manual(cmd.newId) });
      segment.src_out = cut;
      break;
    }
    case "move":
      integer(cmd.to, 0, seq.length - 1, "Clip position");
      seq.splice(index, 1);
      seq.splice(cmd.to, 0, segment);
      break;
    case "delete":
      seq.splice(index, 1);
      break;
    case "replace": {
      const length = segment.end - segment.start;
      register(doc, cmd.asset, "video");
      check(cmd.first + length <= cmd.asset.frame_count, "Replacement is too short. Choose a longer source or an earlier in-point.");
      Object.assign(segment, {asset_id: cmd.asset.id, src_in: cmd.first, src_out: cmd.first + length});
      break;
    }
    case "audio":
      check(doc.assets.find(a => a.id === segment.asset_id)?.has_audio, "This clip has no source audio.");
      segment.audio = {...cmd.value};
      break;
    case "caption": {
      const index = doc.captions.findIndex(c => c.id === cmd.value.id);
      const cue = { ...cmd.value, text: cmd.value.text.normalize("NFC"), origin: index < 0 ? "manual" as const : doc.captions[index].origin };
      if (index < 0) doc.captions.push(cue);
      else doc.captions[index] = cue;
      break;
    }
    case "removeCaption":
      check(doc.captions.some(c => c.id === cmd.id), "Select a caption.");
      doc.captions = doc.captions.filter(c => c.id !== cmd.id);
      break;
    case "music":
      if (cmd.asset) register(doc, cmd.asset, "music");
      doc.music = cmd.asset ? { asset_id: cmd.asset.id, src_in: cmd.first, ...cmd.audio } : null;
      break;
  }
  let cursor = 0;
  for (const s of seq) {
    s.start = cursor;
    cursor += s.src_out - s.src_in;
    s.end = cursor;
  }
  let affected = 0;
  if (cursor < duration(previous)) {
    for (const c of doc.captions) {
      if (c.end > cursor) { affected++; c.end = cursor; }
    }
    doc.captions = doc.captions.filter(c => c.start < c.end);
  }
  validate(doc);
  return { doc, warning: affected ? affected + " caption cue(s) clipped or removed at the new end. Undo to restore." : "" };
}

// Only editable fields travel from a local snapshot into the last acknowledged envelope.
// This also handles undo of a deletion after the deletion was saved.
export function reconcile(base: TimelineV1, local: TimelineV1): TimelineV1 {
  return { ...base, assets: local.assets.map(a => base.assets.find(b => b.id === a.id) ?? a),
    sequence: local.sequence.map(s => ({...s, provenance: base.sequence.find(b => b.id === s.id)?.provenance ?? manual(s.id)})),
    captions: local.captions.map(c => ({...c, origin: base.captions.find(b => b.id === c.id)?.origin ?? "manual"})),
    music: local.music };
}

export class EditHistory {
  past: TimelineV1[] = [];
  future: TimelineV1[] = [];
  push(prior: TimelineV1) {
    this.past = [...this.past.slice(-49), prior];
    this.future = [];
  }
  step(current: TimelineV1, redo: boolean) {
    const from = redo ? this.future : this.past;
    const next = from.pop();
    if (next) (redo ? this.past : this.future).push(current);
    return next;
  }
}
