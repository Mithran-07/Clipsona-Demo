import { useRef, useState, type DragEvent } from "react";

function DropZone({ title, hint, min, max, files, onChange, disabled }: {
  title: string; hint: string; min: number; max: number; files: File[];
  onChange: (f: File[]) => void; disabled: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const add = (list: FileList | null) => {
    if (!list) return;
    const vids = Array.from(list).filter((f) => f.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv)$/i.test(f.name));
    const names = new Set(files.map((f) => f.name));
    onChange([...files, ...vids.filter((f) => !names.has(f.name))].slice(0, max));
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setOver(false); if (!disabled) add(e.dataTransfer.files); };
  const ok = files.length >= min && files.length <= max;

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={`flex min-h-44 flex-col rounded-2xl border-2 border-dashed p-5 transition ${
        over ? "border-accent bg-accent/5" : "border-edge bg-panel"} ${disabled ? "opacity-60" : ""}`}
    >
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <h2 className="font-semibold tracking-tight">{title}</h2>
          <p className="text-xs text-muted">{hint}</p>
        </div>
        <span className={`text-sm tabular-nums ${ok ? "text-good" : "text-muted"}`}>
          {files.length} / {min === max ? max : `${min}–${max}`}
        </span>
      </div>
      <div className="mt-3 flex flex-1 flex-wrap content-start gap-2">
        {files.map((f) => (
          <span key={f.name} className="flex max-w-full items-center gap-1.5 rounded-full border border-edge bg-ink px-3 py-1 text-xs">
            <span className="truncate">{f.name}</span>
            <span className="text-muted">{(f.size / 1e6).toFixed(1)} MB</span>
            {!disabled && (
              <button className="ml-1 text-muted hover:text-white" aria-label={`Remove ${f.name}`}
                onClick={() => onChange(files.filter((x) => x !== f))}>×</button>
            )}
          </span>
        ))}
        {files.length < max && !disabled && (
          <button onClick={() => input.current?.click()}
            className="rounded-full border border-edge px-3 py-1 text-xs text-muted hover:border-accent hover:text-white">
            + Add videos or drop them here
          </button>
        )}
      </div>
      <input ref={input} type="file" accept="video/*" multiple hidden
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
    </div>
  );
}

export function UploadRow({ refs, clips, music, setRefs, setClips, setMusic, onGenerate, onDemo, busy, canDemo }: {
  refs: File[]; clips: File[]; music: File | null;
  setRefs: (f: File[]) => void; setClips: (f: File[]) => void; setMusic: (f: File | null) => void;
  onGenerate: () => void; onDemo: () => void; busy: boolean; canDemo: boolean;
}) {
  const musicInput = useRef<HTMLInputElement>(null);
  const valid = refs.length >= 1 && refs.length <= 3 && clips.length >= 5 && clips.length <= 10;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <DropZone title="Reference reels" hint="1–3 reels in the style to copy" min={1} max={3}
          files={refs} onChange={setRefs} disabled={busy} />
        <DropZone title="Raw footage" hint="5–10 clips to edit" min={5} max={10}
          files={clips} onChange={setClips} disabled={busy} />
      </div>
      <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-3">
        <button onClick={onGenerate} disabled={!valid || busy}
          className="rounded-xl bg-accent px-8 py-3 font-semibold text-ink shadow-lg shadow-accent/20 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none">
          {busy ? "Generating…" : "Generate reel"}
        </button>
        <button onClick={() => musicInput.current?.click()} disabled={busy}
          className="text-sm text-muted underline-offset-4 hover:text-white hover:underline disabled:opacity-50">
          {music ? `Music: ${music.name}` : "Add music (optional)"}
        </button>
        {music && !busy && (
          <button className="text-sm text-muted hover:text-white" onClick={() => setMusic(null)}>Clear music</button>
        )}
        {canDemo && (
          <button onClick={onDemo} disabled={busy}
            className="text-sm text-muted underline-offset-4 hover:text-white hover:underline disabled:opacity-50">
            Replay cached demo
          </button>
        )}
        <input ref={musicInput} type="file" accept="audio/*" hidden
          onChange={(e) => { setMusic(e.target.files?.[0] ?? null); e.target.value = ""; }} />
      </div>
    </div>
  );
}
