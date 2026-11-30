import { useEffect, useState, useSyncExternalStore } from "react";
import { getTimeline, listVersions, previewURL, type Project, type Version, type Revision } from "../mediaApi";
import type { MediaRef } from "../timelineV1";
import { EditingSession, explain } from "./session";
import { duration } from "./commands";
import { Program, Source } from "./Monitors";
import { Captions, Clip, Music } from "./Inspector";
import { Assistant } from "./Assistant";
import { Analysis } from "./Analysis";
import { Library } from "./Library";
import { Exports } from "./Exports";
import { Timeline } from "./Timeline";

export function Editor({session,project,initialAssets,leave,logout,repair}:{
  session:EditingSession;project:Project;initialAssets:MediaRef[];leave:()=>void;logout:()=>void;repair:()=>void;
}) {
  useSyncExternalStore(session.subscribe,session.snapshot);
  const {doc}=session;
  const [assets,setAssets]=useState(initialAssets), [source,setSource]=useState(initialAssets[0]?.id ?? "");
  const asset=assets.find(a=>a.id===source);
  const [first,setFirst]=useState(0),[last,setLast]=useState(asset?.frame_count ?? 0);
  const [boundary,setBoundary]=useState("end"), [selected,setSelected]=useState(doc.sequence[0]?.id ?? "");
  const s=doc.sequence.find(x=>x.id===selected);
  const [tab,setTab]=useState("Clip"), [cue,setCue]=useState("");
  const [head,setFrame]=useState(0), [playing,setPlaying]=useState(false), [seekID,seekChange]=useState(0);
  const total=duration(doc), frame=Math.min(head,Math.max(0,total-1));
  const [history,setHistory]=useState<Version[]|null>(null),[view,setView]=useState<Revision|null>(null);
  const [historyError,setHistoryError]=useState("");
  const [compact,setCompact]=useState("Program");
  const w=doc.workspace_id,p=doc.project_id;
  useEffect(()=>{setFrame(f=>Math.min(f,Math.max(total-1,0)));if(!total)setPlaying(false)},[total]);
  useEffect(()=>{
    const before=(e:BeforeUnloadEvent)=>{if(session.pending){e.preventDefault();e.returnValue=""}};
    window.addEventListener("beforeunload",before);
    return ()=>window.removeEventListener("beforeunload",before);
  },[session]);
  function choose(a:MediaRef){setSource(a.id);setFirst(0);setLast(Math.min(a.frame_count,900));setCompact("Source")}
  function seek(n:number){if(Number.isFinite(n)){setPlaying(false);setFrame(Math.max(0,Math.min(total-1,Math.floor(n))));seekChange(i=>i+1)}}
  function toggle(){if(!total)return;if(!playing && frame===total-1){setFrame(0);seekChange(i=>i+1)}setPlaying(!playing)}
  useEffect(()=>{
    const handler=(e:KeyboardEvent)=>{
      if(e.target instanceof HTMLElement && e.target.closest("input,textarea,select,button,[contenteditable=true],dialog"))return;
      if((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="z"){e.preventDefault();session.step(e.shiftKey);return}
      if(e.altKey || e.ctrlKey || e.metaKey)return;
      if(e.key===" "){e.preventDefault();toggle()}
      else if(["ArrowLeft","ArrowRight","Home","End"].includes(e.key)){e.preventDefault();seek(e.key==="Home"?0:e.key==="End"?total-1:frame+(e.key==="ArrowLeft"?-1:1))}
    };
    window.addEventListener("keydown",handler);return ()=>window.removeEventListener("keydown",handler);
  });
  const showHistory=history!==null;
  useEffect(()=>{
    if(!showHistory)return;
    let live=true;
    listVersions(w,p).then(v=>{if(live)setHistory(v.reverse())}).catch(e=>{if(live)setHistoryError(explain(e))});
    return ()=>{live=false};
  },[showHistory,w,p,doc.revision]);
  function navigate(fn:()=>void){if(!session.pending || window.confirm("Leave this project and discard any unsaved edits?"))fn()}
  function inspect(id:string){setSelected(id);setTab("Clip")}
  const selectedAsset=doc.assets.find(a=>a.id===s?.asset_id);
  const selectCue=(id:string)=>{setCue(id);setTab("Caption")};
  return <main className="studio">
    <header className="bar"><div className="brand">Brand Cut <i>Studio</i></div><button onClick={()=>navigate(leave)}>Projects</button>
      <h1>{project.name}</h1><span className="save-state" role="status">{session.status} · r{session.base.doc.revision}</span>
      <button onClick={()=>void session.save()} disabled={session.busy || !!session.conflict || !session.pending}>Save now</button>
      <button onClick={()=>{setView(null);setHistoryError("");setHistory(showHistory?null:[])}}>History</button>
      <Exports session={session} repair={repair}/>
      <button onClick={()=>navigate(logout)}>Sign out</button></header>
    {session.notice && <div className="notice" role="alert">{session.notice}
      {session.notice.includes("Session expired") && <button onClick={repair}>Pair again</button>}</div>}
    {session.conflict && <section className="conflict"><h2>Resolve revision conflict</h2>
      <details><summary>Compare local and server timelines</summary><div className="compare">
      <pre>{JSON.stringify(doc,null,2)}</pre><pre>{JSON.stringify(session.conflict.doc,null,2)}</pre></div></details>
      <button onClick={()=>session.resolve(false)}>Use server revision</button>
      <button onClick={()=>session.resolve(true)}>Save local edit over reviewed revision</button></section>}
    {showHistory && <section className="panel history"><h2>Revision history</h2>{historyError && <p role="alert">{historyError}</p>}
      <div className="row">{history.map(v=><button key={v.revision} onClick={async()=>{
        try{setView(await getTimeline(w,p,v.revision))}catch(e){setHistoryError(explain(e))}
      }}>Inspect r{v.revision} · {v.source}</button>)}</div>
      {view && <><h3>Revision {view.doc.revision} · {view.doc.sequence.length} clips · {duration(view.doc)} frames</h3>
        <details><summary>Inspect canonical timeline</summary><pre>{JSON.stringify(view.doc,null,2)}</pre></details>
        <button disabled={session.pending || !!session.conflict} onClick={()=>void session.save(view.doc.revision)}>Restore r{view.doc.revision} as new revision</button></>}</section>}
    <div className="workspace">
      <Library assets={assets} selected={source} choose={choose} w={w} p={p} token={session.token}
        ready={a=>{setAssets(list=>[...list.filter(item=>item.id!==a.id),a]);choose(a)}}/>
      <div className="monitors" data-monitor={compact}><div className="monitor-tabs">{["Source","Program"].map(m=><button key={m} onClick={()=>setCompact(m)}>{m}</button>)}</div>
      <Source key={source} asset={asset} url={asset?previewURL(w,p,asset.id):""} first={first} last={last} setFirst={setFirst} setLast={setLast}
        insert={<label>Insert at<select value={boundary} onChange={e=>setBoundary(e.target.value)}><option value="end">End of sequence</option>
        {doc.sequence.map((seg,i)=><option key={seg.id} value={seg.id}>Before clip {i+1}</option>)}</select></label>}
        add={()=>{if(asset){const id=crypto.randomUUID(),at=doc.sequence.findIndex(seg=>seg.id===boundary);
          if(session.edit({type:"add",asset,id,first,last,at:at<0?doc.sequence.length:at}))inspect(id)}}}/>
      <Program doc={doc} frame={frame} playing={playing} setPlaying={setPlaying} setFrame={setFrame} seekID={seekID} toggle={toggle}/></div>
      <aside className="panel inspector"><h2>Inspector</h2><nav>{["Clip","Caption","Music","Analysis"].map(n=><button key={n} aria-pressed={tab===n} onClick={()=>setTab(n)}>{n}</button>)}</nav>
      {tab==="Clip" && (s && selectedAsset ? <Clip key={[s.id,s.src_in,s.src_out].join("/")} s={s} asset={selectedAsset} session={session}
        replace={()=>{if(asset)session.edit({type:"replace",id:s.id,asset,first})}}/> : <p>Select a timeline clip to inspect it.</p>)}
      {tab==="Caption" && <Captions key={cue+JSON.stringify(doc.captions.find(c=>c.id===cue) ?? null)} doc={doc} id={cue} select={selectCue} frame={frame} session={session}/>}
      {tab==="Music" && <Music doc={doc} assets={assets} session={session}/>}
      {tab==="Analysis" && <Analysis session={session} onOpen={inspect} key={p} w={w} p={p} token={session.token} assets={assets}/>}
      <Assistant session={session} target={tab==="Clip"&&s?{kind:"clip",id:s.id}:tab==="Music"&&doc.music?
        {kind:"music",id:doc.music.asset_id}:tab==="Caption"&&doc.captions.some(c=>c.id===cue)?{kind:"caption",id:cue}:null}
        label={tab==="Clip"&&s?"Clip "+(doc.sequence.indexOf(s)+1)+" · "+selectedAsset?.label:tab==="Music"&&doc.music?"Background music":
          tab==="Caption"&&cue?doc.captions.find(c=>c.id===cue)?.text??"None":"None"}/></aside>
    </div><Timeline session={session} doc={doc} frame={frame} seek={seek} selected={selected} select={inspect} caption={selectCue} music={()=>setTab("Music")}/>
    </main>;
}
