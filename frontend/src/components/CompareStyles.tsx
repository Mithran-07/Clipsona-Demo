import type { JobView } from "../types";

function Column({ job, title }: { job: JobView; title: string }) {
  return (
    <div className="min-w-0 max-w-[300px] flex-1">
      <div className="mb-1 text-xs font-semibold text-accent">{title}</div>
      <p className="mb-2 line-clamp-2 min-h-10 text-sm text-white/80">“{job.style_profile?.summary}”</p>
      {job.video_url && (
        <video src={job.video_url} controls playsInline preload="metadata"
          className="aspect-[9/16] w-full rounded-xl border border-edge bg-black object-cover" />
      )}
      <div className="mt-2 text-xs tabular-nums text-muted">
        {job.edit_plan?.segments.length} cuts · {job.edit_plan?.style_match.avg_shot_sec.toFixed(2)}s avg shot · {job.edit_plan?.bpm.toFixed(0)} BPM
      </div>
    </div>
  );
}

/** The "wow moment": the same raw clips edited against two different references. */
export function CompareStyles({ a, b }: { a: JobView; b: JobView }) {
  return (
    <section className="rise rounded-2xl border border-edge bg-panel p-5">
      <h2 className="mb-1 font-semibold tracking-tight">Same clips, two styles</h2>
      <p className="mb-4 text-xs text-muted">Identical raw footage, edited against two different reference reels.</p>
      <div className="flex justify-center gap-4">
        <Column job={a} title="Style A" />
        <Column job={b} title="Style B" />
      </div>
    </section>
  );
}
