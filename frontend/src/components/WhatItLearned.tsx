import type { StyleProfile } from "../types";
import { Stat, fmt } from "./ui";

export function WhatItLearned({ p }: { p: StyleProfile }) {
  return (
    <div className="space-y-4">
      <p className="rounded-xl bg-accent/10 px-4 py-3 text-[15px] font-medium leading-snug text-white">
        “{p.summary}”
      </p>
      <div className="grid grid-cols-2 gap-2">
        <Stat label="Avg shot" value={fmt(p.avg_shot_sec, 2)} unit="s" />
        <Stat label="Cuts / 10s" value={fmt(p.cuts_per_10s)} />
        <Stat label="Tempo" value={fmt(p.bpm, 0)} unit="BPM"
          hint={p.bpm_source === "music_track" ? "No music in the reference; taken from the chosen track" : "Detected in the reference audio"} />
        <Stat label="Cuts on beat" value={fmt(p.cuts_on_beat_pct, 0)} unit="%" />
      </div>
      <dl className="space-y-3 text-sm">
        <div>
          <dt className="text-[11px] uppercase tracking-wider text-muted">Hook</dt>
          <dd className="mt-0.5">{p.hook}</dd>
        </div>
        <div>
          <dt className="text-[11px] uppercase tracking-wider text-muted">Captions</dt>
          <dd className="mt-0.5">
            {p.captions.style} · {p.captions.position} · {fmt(p.captions.per_10s)} per 10s
          </dd>
        </div>
      </dl>
      {p.per_reference.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer select-none hover:text-white">
            Measured from {p.per_reference.length} reference reel{p.per_reference.length > 1 ? "s" : ""}
          </summary>
          <table className="mt-2 w-full tabular-nums">
            <thead><tr className="text-left"><th className="font-normal">Reel</th><th>Shots</th><th>Avg</th><th>BPM</th><th>On beat</th></tr></thead>
            <tbody>
              {p.per_reference.map((r) => (
                <tr key={r.name} className="text-white/80">
                  <td className="max-w-28 truncate py-0.5">{r.name}</td><td>{r.shots}</td>
                  <td>{fmt(r.avg_shot_sec, 2)}s</td><td>{fmt(r.bpm, 0)}</td><td>{fmt(r.cuts_on_beat_pct, 0)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}
