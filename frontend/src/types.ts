// Mirrors backend/cutback/schemas.py (the JSON contracts).

export type JobStatus = "queued" | "learning" | "analyzing" | "planning" | "rendering" | "voicing" | "done" | "error";

export interface CaptionStyle { style: string; position: "top" | "center" | "bottom"; per_10s: number }

export interface ReferenceStats {
  name: string; duration_sec: number; shots: number; avg_shot_sec: number;
  cuts_per_10s: number; bpm: number | null; cuts_on_beat_pct: number | null;
}

export interface StyleProfile {
  avg_shot_sec: number; cuts_per_10s: number; bpm: number | null; cuts_on_beat_pct: number | null;
  hook: string; captions: CaptionStyle; summary: string;
  avg_duration_sec: number; bpm_source: string; per_reference: ReferenceStats[];
}

export interface ClipInfo {
  clip: string; duration_sec: number; description: string;
  best_moment: [number, number]; hook_score: number; quality: string;
}

export interface Segment {
  order: number; clip: string; in: number; out: number; on_beat: number;
  reason: string; timeline_start: number; beats: number;
}

export interface Caption { text: string; start: number; end: number }
export interface StyleCheck { label: string; reference: string; output: string; pass: boolean }

export interface EditPlan {
  music: string | null; bpm: number; music_offset: number; total_sec: number;
  segments: Segment[]; captions: Caption[]; caption_style: CaptionStyle | null;
  style_match: { avg_shot_sec: number; cuts_on_beat_pct: number; checks: StyleCheck[] };
  planner: "gemini" | "heuristic" | "mock";
}

export interface Voiceover {
  status: "ok" | "skipped"; script: string; tone: string; words: number; word_budget: number;
  language: string; provider: "sarvam" | "macos-say" | "none"; model: string; speaker: string;
  pace: number; duration_sec: number; start_sec: number; note: string;
}

export interface JobView {
  job_id: string; status: JobStatus; error: string | null; warnings: string[];
  source_job: string | null; timings: Record<string, number>;
  refs: string[]; clips: string[];
  style_profile: StyleProfile | null; clip_analysis: ClipInfo[] | null; edit_plan: EditPlan | null;
  voiceover: Voiceover | null;
  video_url: string | null; voiced_video_url: string | null; music_video_url: string | null;
}
