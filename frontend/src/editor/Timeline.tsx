import { Fragment, useRef, useState } from "react";
import type { SegmentV1, TimelineV1 } from "../timelineV1";
import { clock, NumberField } from "./Monitors";
import { duration } from "./commands";
import type { EditingSession } from "./session";

export function Timeline({session,doc,frame,seek,selected,select,caption,music}:{
  session:EditingSession;doc:TimelineV1;frame:number;seek:(n:number)=>void;selected:string;select:(id:string)=>void;
  caption:(id:string)=>void;music:()=>void;
}) {
  const [zoom,setZoom] = useState(8);
  const dragClip = useRef("");
  const [dropTarget,setDropTarget] = useState("");
  const trimOrigin = useRef(0);
  const [trimGuide,setTrimGuide] = useState<number>();
  const total = duration(doc), span = Math.max(total,Math.ceil(860/zoom));
  const index = doc.sequence.findIndex(s=>s.id===selected);
  const labels = new Map(doc.assets.map(a=>[a.id,a]));
  const rulerStep = zoom > 15 ? 5 : zoom > 6 ? 10 : 30;
  const musicAsset = labels.get(doc.music?.asset_id ?? "");
  function trimHandle(clip: SegmentV1, edge: "in" | "out") {
    const first = edge === "in";
    const position = (first ? clip.start : clip.end) * zoom;
    return <span className="trim-handle" data-trim-edge={edge} aria-hidden="true"
      style={{left:position, transform:first ? "none" : "translateX(-100%)"}}
      onPointerDown={e=>{
        if(e.button!==0)return;
        e.currentTarget.setPointerCapture(e.pointerId);
        trimOrigin.current=e.clientX;
        setTrimGuide(position);
      }}
      onPointerMove={e=>{
        if(e.currentTarget.hasPointerCapture(e.pointerId))setTrimGuide(position+Math.round((e.clientX-trimOrigin.current)/zoom)*zoom);
      }}
      onPointerCancel={()=>setTrimGuide(undefined)}
      onPointerUp={e=>{
        if(!e.currentTarget.hasPointerCapture(e.pointerId))return;
        setTrimGuide(undefined);
        const delta=Math.round((e.clientX-trimOrigin.current)/zoom);
        if(delta)session.edit({type:"trim",id:clip.id,first:clip.src_in+(first?delta:0),last:clip.src_out+(first?0:delta)});
      }}/>;
  }
  return <section className="panel timeline"><h2>Timeline <small>{doc.sequence.length} clips · {total} frames</small></h2>
    <div className="tools">
      <button disabled={!session.history.past.length} onClick={()=>session.step(false)}>Undo</button>
      <button disabled={!session.history.future.length} onClick={()=>session.step(true)}>Redo</button>
      <button disabled={index<0} onClick={()=>session.edit({type:"split",id:selected,frame,newId:crypto.randomUUID()})}>Split at playhead</button>
      <button disabled={index<=0} onClick={()=>session.edit({type:"move",id:selected,to:index-1})}>Move earlier</button>
      <button disabled={index<0 || index===doc.sequence.length-1} onClick={()=>session.edit({type:"move",id:selected,to:index+1})}>Move later</button>
      <button disabled={index<0} onClick={()=>session.edit({type:"delete",id:selected})}>Delete clip</button>
      <NumberField label="Playhead frame" value={frame} onChange={seek}/>
      <label>Zoom<input type="range" min="2" max="32" value={zoom} onChange={e=>setZoom(+e.target.value)}/></label>
    </div><div className="trackbox"><div className="legend">{["Frames","Video","Captions","Linked audio","Music"].map(x=><span key={x}>{x}</span>)}</div>
    <div className="scroll"><div className="tracks" style={{width:span*zoom}}>
      <div className="ruler" aria-label="Scrub timeline" onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);seek(Math.floor((e.clientX-e.currentTarget.getBoundingClientRect().left)/zoom))}}
        onPointerMove={e=>{if(e.buttons===1)seek(Math.floor((e.clientX-e.currentTarget.getBoundingClientRect().left)/zoom))}}>
        {Array.from({length:Math.ceil(span/rulerStep)},(_,i)=><small key={i} style={{left:i*rulerStep*zoom}}>{clock(i*rulerStep)}</small>)}</div>
      <div className="lane video-lane">{doc.sequence.map((s,i)=><Fragment key={s.id}>
        <button data-segment={s.id} className={[selected===s.id?"selected":"",dropTarget===s.id?"drop-target":""].join(" ")}
          style={{left:s.start*zoom,width:(s.end-s.start)*zoom}} onClick={()=>{select(s.id);seek(s.start)}}
          title={labels.get(s.asset_id)?.label + " · frames " + s.start + "–" + (s.end-1)}
          draggable onDragStart={e=>{
            dragClip.current=s.id;
            e.dataTransfer.effectAllowed="move";
            e.dataTransfer.setData("text/plain",s.id);
          }} onDragEnd={()=>{dragClip.current="";setDropTarget("")}} onDragOver={e=>{
            if(dragClip.current && dragClip.current!==s.id){e.preventDefault();setDropTarget(s.id)}
          }} onDrop={e=>{
            e.preventDefault();
            const id=dragClip.current;
            dragClip.current="";
            setDropTarget("");
            if(id && id!==s.id)session.edit({type:"move",id,to:i});
          }}>
          {i+1} · {labels.get(s.asset_id)?.label}</button>
        {selected===s.id && (s.end-s.start)*zoom>=20 && <>{trimHandle(s,"in")}{trimHandle(s,"out")}</>}
      </Fragment>)}</div>
      <div className="lane caption-lane">{doc.captions.map(c=><button key={c.id} style={{left:c.start*zoom,width:(c.end-c.start)*zoom}}
        onClick={()=>{caption(c.id);seek(c.start)}}>{c.text}</button>)}</div>
      <div className="lane audio-lane">{doc.sequence.map(s=><span key={s.id} style={{left:s.start*zoom,width:(s.end-s.start)*zoom}}>
        {labels.get(s.asset_id)?.has_audio ? s.audio.mute ? "Muted" : s.audio.gain_milli/10+"%" : "Silent"}</span>)}</div>
      <div className="lane music-lane">{doc.music && musicAsset && <button style={{width:Math.min(total,musicAsset.frame_count-doc.music.src_in)*zoom}} onClick={music}>{musicAsset.label}</button>}</div>
      <div className="needle" style={{left:frame*zoom}}/>
      {trimGuide!==undefined && <div className="needle trim-guide" style={{left:trimGuide}}/>}</div></div></div></section>;
}
