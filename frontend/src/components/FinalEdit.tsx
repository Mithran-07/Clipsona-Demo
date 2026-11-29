import { useRef, useState } from "react";
import type { EditPlan, Voiceover } from "../types";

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

const PROVIDER = { sarvam: "Sarvam", "macos-say": "macOS say (mock)", none: "" } as const;

function VoiceoverScript({ vo }: { vo: Voiceover }) {
  return (
    <div className="rounded-xl border border-edge p-3">
      <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold">Voiceover script</h3>
        {vo.status === "ok" ? (
          <span className="text-xs tabular-nums text-muted">
            {vo.words}/{vo.word_budget} words · {vo.duration_sec.toFixed(1)}s · {PROVIDER[vo.provider]}{vo.speaker ? ` · ${vo.speaker}` : ""}
          </span>
        ) : (
          <span className="text-xs text-yellow-300/80">Not spoken: {vo.note}</span>
        )}
      </div>
      {vo.script ? <p className="text-sm leading-relaxed text-white/90">“{vo.script}”</p>
        : <p className="text-sm text-muted">No script was written.</p>}
    </div>
  );
}

export function FinalEdit({ videoUrl, voicedUrl, musicUrl, voiceover, refs, plan, onRestyle, busy }: {
  videoUrl: string; voicedUrl: string | null; musicUrl: string | null; voiceover: Voiceover | null;
  refs: string[]; plan: EditPlan; onRestyle: (files: File[]) => void; busy: boolean;
}) {
  const [refIdx, setRefIdx] = useState(0);
  const [withVoice, setWithVoice] = useState(true);
  const src = voicedUrl && withVoice ? voicedUrl : (musicUrl ?? videoUrl);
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
        <VideoCard label={voicedUrl && withVoice ? "Cutback edit · with voiceover" : "Cutback edit"} src={src} videoRef={out} accent />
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
        {voicedUrl && (
          <div className="flex overflow-hidden rounded-lg border border-edge text-xs" role="group" aria-label="Audio track">
            {[{ on: true, label: "Voice on" }, { on: false, label: "Music only" }].map((o) => (
              <button key={o.label} onClick={() => setWithVoice(o.on)} aria-pressed={withVoice === o.on}
                className={`px-3 py-2 ${withVoice === o.on ? "bg-accent/15 text-white" : "text-muted hover:text-white"}`}>
                {o.label}
              </button>
            ))}
          </div>
        )}
        <a href={src} download className="ml-auto text-xs text-muted underline-offset-4 hover:text-white hover:underline">Download</a>
      </div>

      {voiceover && <VoiceoverScript vo={voiceover} />}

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
