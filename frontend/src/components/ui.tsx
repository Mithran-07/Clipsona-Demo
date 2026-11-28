import type { ReactNode } from "react";

export type PanelState = "pending" | "active" | "done";

const CLIP_COLORS = ["#ff6b3d", "#38bdf8", "#a3e635", "#f472b6", "#facc15", "#a78bfa", "#2dd4bf", "#fb923c", "#60a5fa", "#e879f9"];

/** Stable colour per clip, based on its position in the upload list. */
export function clipColor(clip: string, clips: string[]): string {
  const i = clips.indexOf(clip);
  return CLIP_COLORS[(i < 0 ? 0 : i) % CLIP_COLORS.length];
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-accent border-t-transparent ${className}`} />
  );
}

export function Panel({ step, title, subtitle, state, activeLabel, children, className = "" }: {
  step: number; title: string; subtitle?: string; state: PanelState; activeLabel: string;
  children?: ReactNode; className?: string;
}) {
  return (
    <section className={`flex min-w-0 flex-col rounded-2xl border border-edge bg-panel p-5 ${className}`}>
      <header className="mb-4 flex items-start gap-3">
        <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
          state === "done" ? "bg-accent text-ink" : "border border-edge text-muted"}`}>
          {step}
        </span>
        <div className="min-w-0">
          <h2 className="text-base font-semibold tracking-tight">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
      </header>
      {state === "done" ? (
        <div className="rise min-w-0 flex-1">{children}</div>
      ) : (
        <div className="flex flex-1 flex-col gap-3">
          <div className="flex items-center gap-2 text-sm text-muted">
            {state === "active" ? <><Spinner /> {activeLabel}</> : "Waiting for the previous step"}
          </div>
          <div className="skeleton h-16" style={{ opacity: state === "active" ? undefined : 0.25 }} />
          <div className="skeleton h-10" style={{ opacity: state === "active" ? undefined : 0.25 }} />
          <div className="skeleton h-24" style={{ opacity: state === "active" ? undefined : 0.25 }} />
        </div>
      )}
    </section>
  );
}

export function Stat({ label, value, unit, hint }: { label: string; value: string; unit?: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-edge bg-ink/60 px-3 py-2.5" title={hint}>
      <div className="text-[11px] uppercase tracking-wider text-muted">{label}</div>
      <div className="mt-0.5 text-xl font-semibold tabular-nums">
        {value}
        {unit && <span className="ml-1 text-sm font-normal text-muted">{unit}</span>}
      </div>
    </div>
  );
}

export const fmt = (n: number | null | undefined, digits = 1) =>
  n === null || n === undefined ? "–" : Number(n).toFixed(digits).replace(/\.0+$/, "");
