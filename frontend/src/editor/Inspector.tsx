import { useState } from "react";
import type { CaptionV1, MediaRef, SegmentV1, TimelineV1 } from "../timelineV1";
import type { EditingSession } from "./session";
import { duration, unity } from "./commands";
import { NumberField } from "./Monitors";

export function Clip({s,asset,session,replace}: {s:SegmentV1;asset:MediaRef;session:EditingSession;replace:()=>void}) {
  const [first,setFirst] = useState(s.src_in), [last,setLast] = useState(s.src_out);
  return <><h3>{asset.label}</h3><small>Source {asset.id.slice(0,8)} · {asset.frame_count} frames</small>
    <div className="fields"><NumberField label="Clip in" value={first} onChange={setFirst}/>
    <NumberField label="Clip out" value={last} onChange={setLast}/></div>
    <button onClick={()=>session.edit({type:"trim",id:s.id,first,last})}>Apply trim</button>
    <button onClick={replace}>Replace with selected source</button>
    <h3>Linked audio</h3><small>{asset.has_audio ? "Source audio present" : "Silent source"}</small>
    <fieldset disabled={!asset.has_audio}>
      <label className="check"><input type="checkbox" checked={s.audio.mute} onChange={e=>session.edit({type:"audio",id:s.id,value:{...s.audio,mute:e.target.checked}})}/>Mute clip</label>
      <NumberField label="Clip gain (0–1000)" value={s.audio.gain_milli} onChange={n=>session.edit({type:"audio",id:s.id,value:{...s.audio,gain_milli:n}})}/>
    </fieldset><h3>Provenance</h3><p>{s.provenance.origin} · {s.provenance.decision_id.slice(0,8)}</p>
    {s.provenance.reason && <p>{s.provenance.reason}</p>}
    {s.provenance.modified_fields.length > 0 && <small>Edited {s.provenance.modified_fields.join(", ")}</small>}</>;
}
export function Captions({doc,session,id,select,frame}: {doc:TimelineV1;session:EditingSession;id:string;select:(v:string)=>void;frame:number}) {
  const initial = doc.captions.find(c=>c.id===id);
  const [cue,set] = useState<CaptionV1>(()=>initial ?? {id:crypto.randomUUID(),text:"",start:frame,end:Math.min(frame+30,duration(doc)),
    x:500,y:750,font_id:"demo-bold",size_px:48,origin:"manual"});
  return <><label>Caption cue<select value={initial?.id ?? ""} onChange={e=>select(e.target.value)}>
    <option value="">New caption</option>{doc.captions.map(c=><option key={c.id} value={c.id}>{c.text}</option>)}</select></label>
    <label htmlFor="caption-text">Caption text</label>
    <textarea id="caption-text" value={cue.text} onChange={e=>set({...cue,text:e.target.value})}/>
    <div className="fields">{([["start","Start frame"],["end","End frame"],["x","Position X"],["y","Position Y"],["size_px","Size (px)"]] as const).map(([key,label])=>
      <NumberField key={key} label={label} value={cue[key]} onChange={n=>set({...cue,[key]:n})}/>)}</div>
    <p><small>Demo Bold · Browser approximation</small></p>
    <button onClick={()=>{if(session.edit({type:"caption",value:cue})) select(cue.id)}}>{initial ? "Update caption" : "Add caption"}</button>
    {initial && <button onClick={()=>{session.edit({type:"removeCaption",id}); select("")}}>Remove caption</button>}</>;
}
export function Music({doc,assets,session}:{doc:TimelineV1;assets:MediaRef[];session:EditingSession}) {
  const m = doc.music;
  const asset = assets.find(a=>a.id===m?.asset_id) ?? null;
  const set = (first:number, gain:number, mute:boolean) => session.edit({type:"music",asset,first,audio:{gain_milli:gain,mute}});
  return <><label>Music asset<select value={m?.asset_id ?? ""} onChange={e=>session.edit({type:"music",
    asset:assets.find(a=>a.id===e.target.value) ?? null, first:0,audio:unity()})}>
    <option value="">None</option>{assets.filter(a=>a.kind==="music").map(a=><option key={a.id} value={a.id}>{a.label} · {a.id.slice(0,8)}</option>)}</select></label>
    {m && <><NumberField label="Music offset (frames)" value={m.src_in} onChange={n=>set(n,m.gain_milli,m.mute)}/>
      <NumberField label="Music gain (0–1000)" value={m.gain_milli} onChange={n=>set(m.src_in,n,m.mute)}/>
      <label className="check"><input type="checkbox" checked={m.mute} onChange={e=>set(m.src_in,m.gain_milli,e.target.checked)}/>Mute music</label></>}</>;
}
