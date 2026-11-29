import type { JobView } from "../types";
import { Spinner } from "./ui";

const STEPS = [
  { key: "learn", label: "Learn style", active: ["queued", "learning"] },
  { key: "analyze", label: "Understand clips", active: ["queued", "learning", "analyzing"] },
  { key: "plan", label: "Plan the edit", active: ["planning"] },
  { key: "render", label: "Render", active: ["rendering"] },
  { key: "voice", label: "Voiceover", active: ["voicing"] },
] as const;

export function StepTracker({ job }: { job: JobView }) {
  const doneKeys = new Set(Object.keys(job.timings));
  const reused = job.source_job !== null;
  return (
    <ol className="flex flex-wrap items-center justify-center gap-2 text-sm">
      {STEPS.map((s, i) => {
        const skipped = s.key === "analyze" && reused;
        const done = doneKeys.has(s.key) || skipped;
        const active = !done && job.status !== "error" && (s.active as readonly string[]).includes(job.status);
        return (
          <li key={s.key} className="flex items-center gap-2">
            <span className={`flex items-center gap-2 rounded-full border px-3 py-1 ${
              done ? "border-accent/40 bg-accent/10 text-white" : active ? "border-accent text-white" : "border-edge text-muted"}`}>
              {active ? <Spinner className="h-3 w-3" /> : done ? <span className="text-accent">✓</span> : null}
              {s.label}
              {done && (
                <span className="tabular-nums text-xs text-muted">
                  {skipped ? "reused" : `${job.timings[s.key].toFixed(1)}s`}
                </span>
              )}
            </span>
            {i < STEPS.length - 1 && <span className="text-edge">→</span>}
          </li>
        );
      })}
      {job.status === "done" && job.timings.total !== undefined && (
        <li className="ml-2 text-xs text-muted">Total {job.timings.total.toFixed(1)}s</li>
      )}
    </ol>
  );
}
