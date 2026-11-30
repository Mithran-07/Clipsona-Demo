import { useRef, useState } from "react";
import { uploadAsset } from "../mediaApi";
import type { MediaRef } from "../timelineV1";
import { explain } from "./session";

export function Library({assets,selected,choose,ready,w,p,token}:{
  assets:MediaRef[];selected:string;choose:(a:MediaRef)=>void;ready:(a:MediaRef)=>void;w:string;p:string;token:string;
}) {
  const [busy,setBusy] = useState(false), [error,setError] = useState("");
  const key = useRef(crypto.randomUUID());
  return <section className="panel library"><h2>Media library <small>{assets.length} assets</small></h2>
    <ul>{assets.map(a=><li key={a.id}><button data-asset={a.id} aria-pressed={a.id===selected} onClick={()=>choose(a)}>
      <b>{a.label}</b><small>{a.kind} · {a.frame_count}f · {a.id.slice(0,8)}</small></button></li>)}</ul>
    <form onChange={()=>{key.current=crypto.randomUUID();setError("")}} onSubmit={async e=>{
      e.preventDefault(); if(busy)return;
      const form = e.currentTarget, data = new FormData(form);
      const file = data.get("file") as File;
      setBusy(true);setError("");
      try { const result = await uploadAsset(w,p,file,data.get("kind") as MediaRef["kind"],data.has("rights"),token,key.current);
        ready(result.asset); form.reset();key.current=crypto.randomUUID();
      } catch(err){setError(explain(err))} finally{setBusy(false)}
    }}><fieldset disabled={busy}><label>Media file<input type="file" name="file" required/></label>
      <label>Media kind<select name="kind"><option value="video">Video</option><option value="music">Music</option></select></label>
      <small>H.264 MP4/MOV · AAC or PCM music · 200 MiB</small>
      <label className="check"><input type="checkbox" name="rights" required/>I have rights to use this file</label>
      <button>{busy?"Preparing media…":error?"Retry upload":"Upload asset"}</button>
    </fieldset></form>{error && <p role="alert">{error}</p>}</section>;
}
