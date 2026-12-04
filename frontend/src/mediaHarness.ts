import {ApiError,createProject,listAssets,logout,pair,previewURL,recoverSession,uploadAsset} from "./mediaApi";
import type {MediaRef} from "./timelineV1";

const el = <T extends HTMLElement>(id:string) => document.getElementById(id) as T;
const form = (id:string) => el<HTMLFormElement>(id);
const status = (text:string) => {el("status").textContent=text};
const workspace="w_demo";
let csrf="", project="", uploadKey=crypto.randomUUID();
function signedIn(token:string) {
  csrf=token;
  form("pair").hidden=!!token;
  el("session").hidden=!token;
}
async function library() {
  project = new URLSearchParams(location.hash.slice(1)).get("project") ?? "";
  el("library").hidden=!project;
  if(!project) return;
  const items=await listAssets(workspace,project);
  el("title").textContent="Project assets";
  el("assets").replaceChildren(...items.map(asset=>{
    const li=document.createElement("li"), button=document.createElement("button");
    button.textContent=asset.label;
    button.dataset.assetId=asset.id;
    button.onclick=()=>{
      const player=document.createElement(asset.kind==="video"?"video":"audio");
      player.controls=true;
      player.src=previewURL(workspace,project,asset.id);
      el("monitor").replaceChildren(player);
    };
    li.append(button, " · "+asset.kind+" · "+asset.frame_count+" frames");
    return li;
  }));
}
function submit(id:string,fn:(data:FormData)=>Promise<void>) {
  const f=form(id);
  f.onsubmit=async e=>{
    e.preventDefault();
    const button=f.querySelector("button")!;
    if(button.disabled) return;
    button.disabled=true;
    try {await fn(new FormData(f));}
    catch(error){status(String(error));}
    finally {button.disabled=false;}
  };
}
submit("pair",async data=>{
  signedIn((await pair(String(data.get("code")))).csrf_token);
  form("pair").reset();await library();status("Paired");
});
submit("project",async data=>{
  const p=await createProject(workspace,String(data.get("name")),csrf,crypto.randomUUID());
  location.hash=new URLSearchParams({project:p.id}).toString();
  uploadKey=crypto.randomUUID();el("monitor").replaceChildren();await library();status("Project created");
});
form("upload").onchange=()=>{uploadKey=crypto.randomUUID()};
submit("upload",async data=>{
  status("Uploading and preparing preview…");
  await uploadAsset(workspace,project,data.get("file") as File,data.get("kind") as MediaRef["kind"],data.has("rights"),csrf,uploadKey);
  uploadKey=crypto.randomUUID();form("upload").reset();await library();status("Asset ready");
});
el("logout").onclick=async ()=>{
  try {await logout(csrf); signedIn("");el("monitor").replaceChildren();el("assets").replaceChildren();
    form("upload").reset();location.hash="";status("Signed out");}
  catch(error){status(String(error))}
};
recoverSession().then(async s=>{signedIn(s.csrf_token);await library()}).catch(e=>{
  if(!(e instanceof ApiError && e.status===401)) status(String(e));
});
