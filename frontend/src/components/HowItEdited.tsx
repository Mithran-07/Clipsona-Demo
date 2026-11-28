import { useState } from "react";
import type { ClipInfo, EditPlan } from "../types";
import { clipColor, fmt } from "./ui";

const PLANNER_LABEL = { gemini: "Planned by Gemini", heuristic: "Heuristic fallback", mock: "Mock mode" } as const;

export function HowItEdited({ plan, clips, clipInfo }: { plan: EditPlan; clips: string[]; clipInfo: ClipInfo[] | null }) {
  const [active, setActive] = useState<number | null>(null);
  const total = plan.total_sec;
  const beatPct = (60 / plan.bpm / total) * 100;
  const describe = new Map((clipInfo ?? []).map((c) => [c.clip, c]));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <span>{plan.segments.length} cuts</span>
        <span>{fmt(total)}s</span>
        <span>{fmt(plan.bpm, 0)} BPM{plan.music ? ` · ${plan.music}` : ""}</span>
        <span className="text-accent">{PLANNER_LABEL[plan.planner]}</span>
      </div>

      {/* Timeline: one block per segment, beat grid behind, captions underneath */}
      <div>
        <div className="relative flex h-12 overflow-hidden rounded-lg border border-edge"
          style={{ backgroundImage: `repeating-linear-gradient(90deg, transparent 0, transparent calc(${beatPct}% - 1px), #ffffff22 calc(${beatPct}% - 1px), #ffffff22 ${beatPct}%)` }}>
          {plan.segments.map((s, i) => (
            <button key={s.order} onClick={() => setActive(i)} onMouseEnter={() => setActive(i)}
              title={`${s.clip} · ${s.beats} beats`}
              className={`h-full border-r border-ink/70 transition ${active === i ? "brightness-125" : "opacity-85 hover:opacity-100"}`}
              style={{ width: `${((s.out - s.in) / total) * 100}%`, background: clipColor(s.clip, clips) }} />
          ))}
        </div>
        <div className="relative mt-1 h-5">
          {plan.captions.map((c, i) => (
            <div key={i} className="absolute top-0 truncate rounded bg-white/10 px-1 text-[10px] leading-5 text-white/80"
              style={{ left: `${(c.start / total) * 100}%`, width: `${((c.end - c.start) / total) * 100}%` }}
              title={`${c.text} (${fmt(c.start, 2)}–${fmt(c.end, 2)}s)`}>
              {c.text}
            </div>
          ))}
        </div>
        <div className="flex justify-between text-[10px] tabular-nums text-muted">
          <span>0s</span><span>{fmt(total / 2)}s</span><span>{fmt(total)}s</span>
        </div>
      </div>

      <ol className="max-h-[26rem] space-y-1.5 overflow-y-auto pr-1">
        {plan.segments.map((s, i) => (
          <li key={s.order} onMouseEnter={() => setActive(i)}
            className={`flex gap-3 rounded-lg border px-3 py-2 text-sm transition ${
              active === i ? "border-accent/60 bg-accent/5" : "border-transparent"}`}>
            <span className="mt-1 h-3 w-3 shrink-0 rounded-sm" style={{ background: clipColor(s.clip, clips) }} />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline gap-x-2 text-xs text-muted">
                <span className="font-semibold text-white">#{s.order}</span>
                <span className="truncate">{s.clip}</span>
                <span className="tabular-nums">{fmt(s.in, 2)}→{fmt(s.out, 2)}s</span>
                <span className="tabular-nums">beat {s.on_beat} · {s.beats} beat{s.beats > 1 ? "s" : ""}</span>
              </div>
              <p className="mt-0.5 leading-snug">{s.reason}</p>
              {active === i && describe.get(s.clip) && (
                <p className="mt-1 text-xs text-muted">
                  Clip: {describe.get(s.clip)!.description} · hook {describe.get(s.clip)!.hook_score}/10 · {describe.get(s.clip)!.quality}
                </p>
              )}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
