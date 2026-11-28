import { useRef, useState } from "react";
import type { EditPlan } from "../types";

function VideoCard({ label, src, videoRef, accent }: {
  label: string; src: string; videoRef: React.RefObject<HTMLVideoElement | null>; accent?: boolean;
}) {
  return (
    <figure className="min-w-0 max-w-[280px] flex-1">
      <figcaption className={`mb-1.5 truncate text-xs ${accent ? "font-semibold text-accent" : "text-muted"}`}>{label}</figcaption>
      <video ref={videoRef} src={src} controls playsInline preload="metadata"
        className="aspect-[9/16] w-full rounded-xl border border-edge bg-black object-cover" />
    </figure>
  );
}

export function FinalEdit({ videoUrl, refs, plan, onRestyle, busy }: {
  videoUrl: string; refs: string[]; plan: EditPlan; onRestyle: (files: File[]) => void; busy: boolean;
}) {
  const [refIdx, setRefIdx] = useState(0);
  const out = useRef<HTMLVideoElement>(null);
  const ref = useRef<HTMLVideoElement>(null);
  const restyleInput = useRef<HTMLInputElement>(null);
  const refName = (u: string) => decodeURIComponent(u.split("/").pop() ?? "");

  const playBoth = () => {
    for (const v of [out.current, ref.current]) {
      if (!v) continue;
      v.currentTime = 0;
      v.play().catch(() => undefined);
    }
  };
  const checks = plan.style_match.checks;
  const passed = checks.filter((c) => c.pass).length;

  return (
    <div className="space-y-4">
      <div className="flex justify-center gap-3">
        <VideoCard label="Cutback edit" src={videoUrl} videoRef={out} accent />
        {refs.length > 0 && (
          <VideoCard label={`Reference · ${refName(refs[refIdx])}`} src={refs[refIdx]} videoRef={ref} />
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button onClick={playBoth} className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-ink hover:bg-white/90">
          ▶ Play both
        </button>
        {refs.length > 1 && refs.map((u, i) => (
          <button key={u} onClick={() => setRefIdx(i)}
            className={`rounded-lg border px-3 py-2 text-xs ${i === refIdx ? "border-accent text-white" : "border-edge text-muted hover:text-white"}`}>
            Ref {i + 1}
          </button>
        ))}
        <a href={videoUrl} download className="ml-auto text-xs text-muted underline-offset-4 hover:text-white hover:underline">Download</a>
      </div>

      <div>
        <div className="mb-2 flex items-baseline justify-between">
          <h3 className="text-sm font-semibold">Style match</h3>
          <span className="text-xs tabular-nums text-muted">{passed}/{checks.length} checks</span>
        </div>
        <ul className="divide-y divide-edge rounded-xl border border-edge text-sm">
          {checks.map((c) => (
            <li key={c.label} className="flex items-start gap-3 px-3 py-2">
              <span className={`mt-0.5 font-bold ${c.pass ? "text-good" : "text-bad"}`}>{c.pass ? "✓" : "✗"}</span>
              <div className="min-w-0 flex-1">
                <div className="font-medium">{c.label}</div>
                <div className="grid grid-cols-[auto_1fr] gap-x-2 text-xs text-muted">
                  <span>Reference</span><span className="truncate text-white/80" title={c.reference}>{c.reference}</span>
                  <span>Output</span><span className="truncate text-white/80" title={c.output}>{c.output}</span>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="rounded-xl border border-dashed border-edge p-3 text-sm">
        <p className="text-muted">Same clips, different creator: drop in another reference reel to re-edit in its style.</p>
        <button onClick={() => restyleInput.current?.click()} disabled={busy}
          className="mt-2 rounded-lg border border-accent px-3 py-1.5 text-xs font-semibold text-accent hover:bg-accent/10 disabled:opacity-40">
          Try another style
        </button>
        <input ref={restyleInput} type="file" accept="video/*" multiple hidden
          onChange={(e) => { const f = Array.from(e.target.files ?? []).slice(0, 3); e.target.value = ""; if (f.length) onRestyle(f); }} />
      </div>
    </div>
  );
}
