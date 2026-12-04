import { useEffect, useRef, useState } from "react";
import type { MediaRef, TimelineV1 } from "../timelineV1";
import { previewURL } from "../mediaApi";
import { activeSegment, duration, sourceFrame } from "./commands";

export const clock = (f: number) => [Math.floor(f / 1800), Math.floor(f / 30) % 60, f % 30].map(n => String(n).padStart(2, "0")).join(":");
export function NumberField({label,value,onChange}: {label:string; value:number; onChange:(n:number)=>void}) {
  return <label>{label}<input type="number" step="1" value={Number.isNaN(value) ? "" : value}
    onChange={e => onChange(e.target.valueAsNumber)} /></label>;
}
export function Source({asset,url,first,last,setFirst,setLast,insert,add}: {
  asset?:MediaRef; url:string; first:number; last:number; setFirst:(n:number)=>void; setLast:(n:number)=>void;
  insert:React.ReactNode; add:()=>void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [frame,setFrame] = useState(0);
  const [status,setStatus] = useState("");
  const [reload,setReload] = useState(0);
  function seek(n:number) {
    if (!asset || !video.current || !Number.isInteger(n)) return;
    const f = Math.max(0,Math.min(asset.frame_count-1,n));
    video.current.pause(); video.current.currentTime = f / 30; setFrame(f);
  }
  return <section className="panel monitor"><h2>Source monitor <small>{asset?.label}</small></h2>
    <div className="screen source">{asset ? asset.kind === "music" ? <audio key={reload} controls src={url} onError={()=>setStatus("Music preview unavailable.")}/> :
      <video ref={video} key={reload} src={url} controls preload="auto" onLoadStart={()=>setStatus("Loading source…")}
        onLoadedData={()=>setStatus("")} onTimeUpdate={e=>setFrame(Math.min(asset.frame_count-1, Math.floor(e.currentTarget.currentTime*30)))}
        onError={()=>setStatus("Source preview unavailable.")}/> : <span>Select an asset to preview</span>}</div>
    {status && <p role="status">{status} {status.includes("unavailable") && <button onClick={()=>setReload(reload+1)}>Retry source</button>}</p>}
    {asset?.kind === "video" && <><div className="fields"><NumberField label="Source frame" value={frame} onChange={seek}/>
      <NumberField label="Source in" value={first} onChange={setFirst}/><NumberField label="Source out (exclusive)" value={last} onChange={setLast}/></div>
      <div className="row">{insert}<button className="accent" onClick={add}>Add to sequence</button></div></>}
  </section>;
}

export function Program({doc,frame,playing,setPlaying,setFrame,seekID,toggle}:{
  doc:TimelineV1;frame:number;playing:boolean;setPlaying:(v:boolean)=>void;setFrame:(n:number)=>void;seekID:number;toggle:()=>void;
}) {
  const segment = activeSegment(doc, frame);
  const video = useRef<HTMLVideoElement>(null);
  const music = useRef<HTMLAudioElement>(null);
  const current = useRef({frame,doc});
  current.current = {frame,doc};
  const [state,setState] = useState("");
  const [retry,setRetry] = useState(0);
  const url = (id:string) => previewURL(doc.workspace_id,doc.project_id,id);
  const cue = doc.captions.find(c => c.start <= frame && frame < c.end);
  const total = duration(doc);
  useEffect(() => {
    const v = video.current;
    if (!v || !segment) return;
    v.volume = segment.audio.gain_milli / 1000;
    v.muted = segment.audio.mute;
  },[segment, retry]);
  useEffect(() => {
    const v = video.current, a = music.current;
    if (!v || !segment) { a?.pause(); return; }
    let live = true, raf = 0, started = false;
    let requestedMusic = false;
    const s = segment;
    function syncMusic(f:number, play:boolean) {
      const m = current.current.doc.music;
      if (!m || !a) return;
      const asset = current.current.doc.assets.find(x => x.id === m.asset_id);
      const time = (f + m.src_in) / 30;
      a.volume = m.gain_milli / 1000; a.muted = m.mute;
      if (!asset || f + m.src_in >= asset.frame_count || !play) { a.pause(); requestedMusic = false; return; }
      if (!requestedMusic && a.paused) {
        requestedMusic = true;
        a.currentTime = time;
        a.play().catch(() => { if (live) { setState("Music playback unavailable."); setPlaying(false); } });
      } else if (a.readyState && !a.seeking && Math.abs(a.currentTime-time) > 0.075) {
        a.currentTime = time;
      }
    }
    function finish() {
      if (!live || !playing) return;
      if (s.end >= duration(current.current.doc)) { setPlaying(false); setFrame(s.end-1); }
      else setFrame(s.end);
      v!.pause(); a?.pause();
    }
    function tick() {
      if (!live || !playing || !started) return;
      const f = s.start + Math.floor(v!.currentTime * 30 + 0.00001) - s.src_in;
      if (f >= s.end || v!.ended) { finish(); return; }
      if (!v!.seeking && v!.readyState >= 2) { setFrame(Math.max(s.start,f)); syncMusic(Math.max(s.start,f), !v!.paused); }
      raf = requestAnimationFrame(tick);
    }
    const ready = async () => {
      if (!live || started || !v.readyState || v.seeking) return;
      started = true; setState("");
      if (playing) {
        try { await v.play(); if (live) tick(); }
        catch { if (live) { setState("Playback unavailable. Retry preview."); setPlaying(false); } }
      }
    };
    const position = () => {
      if (!live) return;
      const target = sourceFrame(s, current.current.frame) / 30;
      if (Math.abs(v.currentTime-target) > 0.0001) v.currentTime = target;
      if (v.readyState >= 2 && !v.seeking) void ready();
    };
    const wait = () => { if (live) { setState("Buffering…"); a?.pause(); requestedMusic=false; } };
    const canPlay = () => { if (live) { setState(""); void ready(); } };
    const fail = () => { if (live) { setState("Program media unavailable. Retry preview."); setPlaying(false); } };
    v.pause(); a?.pause(); setState("Loading preview…");
    v.addEventListener("loadedmetadata",position); v.addEventListener("seeked",ready);
    v.addEventListener("canplay",canPlay); v.addEventListener("waiting",wait);
    v.addEventListener("error",fail); v.addEventListener("ended",finish);
    if (v.error) fail(); else if (v.readyState) position();
    return () => { live=false; cancelAnimationFrame(raf); v.pause(); a?.pause();
      v.removeEventListener("loadedmetadata",position); v.removeEventListener("seeked",ready);
      v.removeEventListener("canplay",canPlay); v.removeEventListener("waiting",wait);
      v.removeEventListener("error",fail); v.removeEventListener("ended",finish); };
  },[segment?.id,segment?.asset_id,segment?.src_in,segment?.src_out,segment?.start,playing,seekID,retry,doc.music?.asset_id,setFrame,setPlaying]);
  return <section className="panel monitor"><h2>Program monitor <small>720 × 1280</small></h2>
    <div className="screen program">{segment ? <div className="canvas">
      <video key={segment.asset_id + "/" + retry} ref={video} src={url(segment.asset_id)} playsInline preload="auto"/>
      {cue && <span className="cue" style={{left:cue.x/10+"%",top:cue.y/10+"%",fontSize:cue.size_px/7.2+"cqw"}}>{cue.text}</span>}
    </div> : <span>Add a video to preview the sequence</span>}</div>
    {doc.music && <audio key={doc.music.asset_id} ref={music} src={url(doc.music.asset_id)} preload="auto" onError={()=>setState("Music preview unavailable.")}/>}
    <div className="transport"><button disabled={!total} onClick={toggle}>{playing ? "Pause program" : "Play program"}</button>
      <output>{clock(frame)}</output><small>/ {clock(total)}</small></div>
    {segment && state && <div role="status">{state} {state.includes("unavailable") && <button onClick={()=>setRetry(n=>n+1)}>Retry preview</button>}</div>}
  </section>;
}
