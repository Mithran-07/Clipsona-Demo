// TimelineV1 is independent of the legacy EditPlan. The API validates frame ranges
// and resolves every MediaRef against its private, project-scoped registry.
export type Origin = "manual" | "gemini" | "mock" | "heuristic" | "deterministic";

export interface Audio {
  mute: boolean;
  gain_milli: number;
}

export interface Provenance {
  origin: Origin;
  decision_id: string;
  evidence_ids: string[];
  reason: string;
  modified_fields: string[];
}

export interface SegmentV1 {
  id: string;
  asset_id: string;
  src_in: number;
  src_out: number;
  start: number;
  end: number;
  audio: Audio;
  provenance: Provenance;
}

export interface CaptionV1 {
  id: string;
  text: string;
  start: number;
  end: number;
  x: number;
  y: number;
  font_id: "demo-bold";
  size_px: number;
  origin: Origin;
}

export interface MediaRef {
  id: string;
  kind: "video" | "music";
  label: string;
  registry_version: number;
  frame_count: number;
  has_audio: boolean;
  width: number | null;
  height: number | null;
}

export interface TimelineV1 {
  schema_version: 1;
  workspace_id: string;
  project_id: string;
  revision: number;
  brand_profile_version_id: string | null;
  fps: {num: 30; den: 1};
  canvas: {width: 720; height: 1280};
  assets: MediaRef[];
  sequence: SegmentV1[];
  captions: CaptionV1[];
  music: (Audio & {asset_id: string; src_in: number}) | null;
  render: {format: "mp4"; video_codec: "h264"; audio_codec: "aac"; sample_rate: 48000; fit: "cover"};
  created_at: string;
  updated_at: string;
}
