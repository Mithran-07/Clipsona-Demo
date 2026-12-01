import { useEffect, useState } from "react";
import type { AnalysisBundle } from "../analysisV1";
import { analysisBundle, analysisStatus, previousAnalyses, startAnalysis, type AnalysisJob } from "../mediaApi";
import type { MediaRef } from "../timelineV1";

import { FirstCut } from "./FirstCut";
import type { EditingSession } from "./session";

export function Analysis({w,p,token,assets,session,onOpen}:{w:string;p:string;token:string;assets:MediaRef[];session:EditingSession;onOpen:(id:string)=>void}) {
  const [roles,setRoles]=useState<Record<string,string>>({});
  const [music,setMusic]=useState("");
  const [rights,confirm]=useState(false);
  const [job,setJob]=useState<AnalysisJob|null>(null);
  const [bundle,setBundle]=useState<AnalysisBundle|null>(null);
  const [busy,setBusy]=useState(true);
  const [error,setError]=useState("");
  useEffect(()=>{
    let active=true;
    previousAnalyses(w,p).then(rows=>{if(active)setJob(rows[0]??null)})
      .catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setBusy(false)});
    return ()=>{active=false};
  },[w,p]);
  useEffect(()=>{
    let active=true;
    let timer:ReturnType<typeof setTimeout>;
    if(!job)return;
    async function refresh(current:AnalysisJob) {
      try {
        if(current.state==="completed") {
          const result=await analysisBundle(w,p,current.id);
          if(active)setBundle(result);
        } else if(current.state!=="failed") {
          timer=setTimeout(async()=>{
            try {
              const next=await analysisStatus(w,p,current.id);
              if(active)setJob(next);
            } catch(e){if(active)setError(String(e))}
          },400);
        }
      }catch(e){if(active)setError(String(e))}
    }
    void refresh(job);
    return ()=>{active=false;clearTimeout(timer)};
  },[job,w,p]);
  const selected=(role:string)=>assets.filter(a=>roles[a.id]===role).map(a=>a.id);
  const refs=selected("reference"),sources=selected("source");
  const processing=job?.state==="queued"||job?.state==="running";
  async function start() {
    setBusy(true);setError("");setBundle(null);
    try {setJob(await startAnalysis(w,p,token,crypto.randomUUID(),{references:refs,sources,music:music||null,
      rights_confirmed:rights,scene_threshold:40,semantic_provider:"none",speech_provider:"none",creative_brief:""}))}
    catch(e){setError(String(e))}finally{setBusy(false)}
  }
  return <section className="analysis-panel">
    <h3>Analysis inputs</h3>
    {assets.filter(a=>a.kind==="video").map(a=><label key={a.id}>{a.label}
      <select aria-label={"Analysis role for "+a.label} value={roles[a.id]??""}
        onChange={e=>setRoles({...roles,[a.id]:e.target.value})}>
        <option value="">Exclude</option><option value="reference">Reference style</option><option value="source">Original footage</option>
      </select></label>)}
    <label>Analysis music<select aria-label="Analysis music" value={music} onChange={e=>setMusic(e.target.value)}><option value="">None</option>
      {assets.filter(a=>a.kind==="music").map(a=><option key={a.id} value={a.id}>{a.label}</option>)}</select></label>
    <label className="check"><input type="checkbox" checked={rights} onChange={e=>confirm(e.target.checked)}/>I have rights to analyze these assets</label>
    <button disabled={busy||processing||!rights||refs.length<1||refs.length>3||sources.length<1||sources.length>8} onClick={start}>Start analysis</button>
    {job&&<p role="status">Analysis {job.state}{job.state==="running"?" · "+job.stage:""} {job.error_code==="REFERENCE_VISUAL_MATCH"?"A selected original has the same decoded pictures as a reference. Exclude one and run analysis again.":job.error_code}</p>}
    {error&&<p role="alert">{error}</p>}
    {bundle&&<><h3>Measured reference pacing</h3>
      <p>{bundle.profile.pacing.shot_count} shots · {bundle.profile.pacing.cuts_per_10s.toFixed(1)} cuts per 10 s</p>
      {bundle.profile.references.map(r=><p key={r.metadata.id}><strong>{r.metadata.label}</strong> · {r.pacing.shot_count} shots · median {r.pacing.median_frames} frames</p>)}
      <p>Heuristic scene boundaries · mean RGB change ≥ {bundle.inputs.scene_threshold}{bundle.profile.pipeline==="conform-analysis/2"?" · brief uniform exposure returns filtered":""}</p>
      <p>Unknown · {bundle.profile.unknown.join(", ").replaceAll("_"," ")}</p>
      {bundle.warnings.map(v=><p key={v}>{v}</p>)}
      {bundle.music&&<p>Music · {bundle.music.tempo_bpm===null?"tempo unknown":bundle.music.tempo_bpm.toFixed(1)+" estimated BPM"}</p>}
      <h3>Original footage candidates</h3>
      {bundle.profile.pipeline==="conform-analysis/2"&&<p>Review similar takes and partial overlaps manually. Automatic grouping compares complete decoded pictures.</p>}{bundle.sources.map(s=><div key={s.metadata.id}>
        <strong>{s.metadata.label}</strong>{s.candidates.map(c=><p key={c.id}>Frames [{c.src_in}, {c.src_out}) · mean brightness {c.visual.brightness_mean.toFixed(1)}
          {c.semantic.map(n=><span key={n.evidence_id}> · {n.origin} · {n.text}</span>)}</p>)}</div>)}</>}
    {bundle&&job&&<FirstCut key={bundle.bundle_id} bundle={bundle} job={job.id} session={session} onOpen={onOpen}/>}
  </section>
}
