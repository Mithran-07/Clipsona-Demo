import {useState} from "react";
import type {AnalysisBundle} from "../analysisV1";
import type {Preferences,Proposal} from "../firstCutV1";
import {approveFirstCut,discardFirstCut,firstCut,getTimeline} from "../mediaApi";
import {EditingSession,explain} from "./session";

export function FirstCut({bundle,job,session,onOpen}:{bundle:AnalysisBundle;job:string;session:EditingSession;onOpen:(id:string)=>void}) {
  const [prefs,setPrefs]=useState<Preferences>({duration_frames:360,reference_id:null,blend:false,pace:"reference",preferred_hold_frames:null,
    include_music:false,music_offset:0,music_gain:300,align_pulses:false,source_audio:"retain",source_gain:1000,caption:"",creative_brief:""});
  const [draft,setDraft]=useState<Proposal|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const [approvalKey,setApprovalKey]=useState("");
  const w=bundle.workspace_id,p=bundle.project_id;
  function change(patch:Partial<Preferences>){setPrefs({...prefs,...patch});setDraft(null);setError("")}
  async function generate(){
    setBusy(true);setError("");setDraft(null);
    try{setDraft(await firstCut(w,p,session.token,session.base,job,bundle.bundle_id,prefs));setApprovalKey(crypto.randomUUID())}
    catch(e){setError(explain(e))}finally{setBusy(false)}
  }
  async function discard(){
    if(!draft)return;
    setBusy(true);setError("");
    try{await discardFirstCut(w,p,session.token,draft.proposal_id);setDraft(null)}
    catch(e){setError(explain(e))}finally{setBusy(false)}
  }
  async function approve(){
    if(!draft||session.pending)return;
    setBusy(true);setError("");
    try{
      const accepted=await approveFirstCut(w,p,session.token,draft.proposal_id,draft.base_revision,approvalKey);
      const head=await getTimeline(w,p);
      session.openPublished(head);
      if(head.etag===accepted.etag && !session.conflict)onOpen(head.doc.sequence[0].id);
      setDraft(null);
    }catch(e){setError(explain(e))}finally{setBusy(false)}
  }
  if(session.base.doc.revision!==1 || session.pending)return <p>First cuts require an empty project. Use Projects to create a separate project and register its media.</p>;
  const num=(label:string,value:number,set:(n:number)=>void,min:number,max:number)=><label>{label}
    <input type="number" value={value} min={min} max={max} onChange={e=>set(Number(e.target.value))}/></label>;
  const lengths=draft?.decisions.map(d=>d.end-d.start).sort((a,b)=>a-b)??[];
  const median=(lengths[Math.floor((lengths.length-1)/2)]+lengths[Math.floor(lengths.length/2)])/2;
  return <section><h3>First cut</h3><fieldset disabled={busy}>
    <label>Reference pacing<select aria-label="Reference pacing" value={prefs.blend?"blend":prefs.reference_id??""}
      onChange={e=>change({blend:e.target.value==="blend",reference_id:["","blend"].includes(e.target.value)?null:e.target.value})}>
      <option value="">{bundle.profile.disagreements.length?"Choose a reference or blend":"Profile pacing"}</option>
      {bundle.profile.references.map(r=><option key={r.metadata.id} value={r.metadata.id}>{r.metadata.label}</option>)}
      <option value="blend">Blend all shot lengths</option></select></label>
    {num("Requested frames",prefs.duration_frames,v=>change({duration_frames:v}),1,900)}
    <label>Pace<select aria-label="Editing pace" value={prefs.pace} onChange={e=>change({pace:e.target.value as Preferences["pace"]})}>
      <option value="reference">Follow reference</option><option value="faster">Faster</option><option value="slower">Slower</option></select></label>
    <label className="check"><input type="checkbox" checked={prefs.preferred_hold_frames!=null}
      onChange={e=>change({preferred_hold_frames:e.target.checked?24:null})}/>Prefer longer holds</label>
    {prefs.preferred_hold_frames!=null&&num("Preferred hold (frames)",prefs.preferred_hold_frames,v=>change({preferred_hold_frames:v}),1,900)}
    <label className="check"><input type="checkbox" checked={prefs.source_audio==="mute"} onChange={e=>change({source_audio:e.target.checked?"mute":"retain"})}/>Mute source audio</label>
    {num("Source gain",prefs.source_gain,v=>change({source_gain:v}),0,1000)}
    {bundle.music&&<><label className="check"><input type="checkbox" checked={prefs.include_music} onChange={e=>change({include_music:e.target.checked,align_pulses:false,music_offset:0})}/>Include analyzed music</label>
      {prefs.include_music&&<>{num("Music source offset",prefs.music_offset,v=>change({music_offset:v}),0,Math.ceil(bundle.music.duration_seconds*30)-1)}
        {num("Bed gain",prefs.music_gain,v=>change({music_gain:v}),0,1000)}
        <label className="check"><input type="checkbox" checked={prefs.align_pulses} onChange={e=>change({align_pulses:e.target.checked})}/>Align nearby cuts to detected pulses</label></>}</>}
    <label>Opening caption<input maxLength={160} value={prefs.caption} onChange={e=>change({caption:e.target.value})}/></label>
    <label>Creative brief (for review)<textarea maxLength={1000} value={prefs.creative_brief}
      onChange={e=>change({creative_brief:e.target.value})}/></label>
    <button onClick={generate} disabled={!!bundle.profile.disagreements.length&&!prefs.reference_id&&!prefs.blend}>Generate first cut</button></fieldset>
    {busy&&<p role="status">Processing first cut…</p>}{error&&<p role="alert">{error}</p>}
    {draft&&<><h3>Review first cut</h3><p>{draft.planner} planner · {draft.decisions.length} shots · {draft.actual_frames} of {draft.preferences.duration_frames} requested frames</p>
      <p>{bundle.profile.references.filter(r=>!draft.preferences.reference_id||r.metadata.id===draft.preferences.reference_id).map(r=>r.metadata.label).join(" + ")} · median hold {median} frames</p>
      <p>{draft.preferences.preferred_hold_frames ? `Preferred hold: ${draft.preferences.preferred_hold_frames} frames` : "Reference holds"} · {draft.decisions.reduce((n,d)=>n+1+Number(d.audio.mute)+Number(d.audio.gain_milli!==1000),Number(!!draft.caption)+Number(!!draft.music))} of 64 commands · {draft.available_frames-draft.actual_frames} unused unique frames</p>
      {draft.aligned_cuts!==null&&<p>{draft.aligned_cuts} of {draft.decisions.slice(0,-1).filter(s=>bundle.music && draft.music && s.end+draft.music.src_in < bundle.music.duration_seconds*30).length} active-music cuts within two frames of a detected pulse.</p>}
      {draft.caption&&<p>Opening caption “{draft.caption.text}” · frames [{draft.caption.start}, {draft.caption.end})</p>}
      {draft.warnings.concat(draft.unsupported).map(v=><p key={v}>{v}</p>)}
      <button onClick={approve} disabled={busy}>Approve first cut</button><button onClick={discard} disabled={busy}>Reject first cut</button>
      <ol>{draft.decisions.map(d=><li key={d.id}><strong>{bundle.sources.find(s=>s.metadata.id===d.asset_id)?.metadata.label}</strong> [{d.src_in}, {d.src_out})
        <details><summary>Decision evidence</summary><p>{d.reason}</p>{d.evidence_ids.map(id=>{
          const e=bundle.evidence.find(x=>x.id===id);return e&&<p key={id}>{e.origin} · {e.observation} [{e.src_in}, {e.src_out}) · {id.slice(0,12)}</p>})}</details></li>)}</ol></>}
  </section>
}
