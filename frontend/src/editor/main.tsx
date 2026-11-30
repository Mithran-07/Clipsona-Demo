import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, createProject, getTimeline, listAssets, listProjects, listWorkspaces, logout, pair, recoverSession,
  type Project, type Session, type Workspace } from "../mediaApi";
import type { MediaRef } from "../timelineV1";
import { Editor } from "./Editor";
import { EditingSession, explain } from "./session";
import "./studio.css";

type OpenProject = {project:Project; session:EditingSession; assets:MediaRef[]};
function Studio() {
  const [auth,setAuth]=useState<Session|null>(null),[workspaces,setWorkspaces]=useState<Workspace[]>([]);
  const [w,setW]=useState(""),[projects,setProjects]=useState<Project[]>([]),[open,setOpen]=useState<OpenProject|null>(null);
  const [loading,setLoading]=useState(true),[error,setError]=useState(""),[repair,setRepair]=useState(false);
  const generation=useRef(0);
  async function loadProject(project:Project,token:string) {
    const ticket=++generation.current;
    setLoading(true);setError("");
    try {
      const [base,assets]=await Promise.all([getTimeline(project.workspace_id,project.id),listAssets(project.workspace_id,project.id)]);
      if(ticket!==generation.current)return;
      setOpen({project,assets,session:new EditingSession(base,token)});
      window.history.replaceState(null,"","#"+new URLSearchParams({workspace:project.workspace_id,project:project.id}));
    } catch(e){if(ticket===generation.current)setError(explain(e))}
    finally{if(ticket===generation.current)setLoading(false)}
  }
  async function connect(s:Session) {
    const ws=await listWorkspaces();
    setAuth(s);setWorkspaces(ws);
    const hash=new URLSearchParams(location.hash.slice(1));
    const workspace=ws.find(x=>x.id===hash.get("workspace")) ?? ws[0];
    setW(workspace?.id ?? "");
    if(workspace){
      const list=await listProjects(workspace.id);setProjects(list);
      const project=list.find(p=>p.id===hash.get("project"));
      if(project)await loadProject(project,s.csrf_token);
      else if(hash.has("project"))setError("This project is unavailable in the selected workspace.");
    }
  }
  useEffect(()=>{
    recoverSession().then(connect).catch(e=>{if(!(e instanceof ApiError && e.status===401))setError(explain(e))}).finally(()=>setLoading(false));
  },[]);
  useEffect(()=>()=>open?.session.dispose(),[open]);
  async function leave() {
    setOpen(null); window.history.replaceState(null,"",location.pathname);
    try{setProjects(await listProjects(w))}catch(e){setError(explain(e))}
  }
  async function signOut() {
    if(!auth)return;
    ++generation.current;
    try {
      await logout(auth.csrf_token);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        setLoading(false);
        setError(explain(error));
        return;
      }
    }
    setOpen(null);
    setAuth(null);
    setProjects([]);
    setWorkspaces([]);
    setError("");
    setLoading(false);
    window.history.replaceState(null,"",location.pathname);
  }
  if ((!auth && !loading) || repair) return <main className="gate"><div className="brand">Brand Cut <i>Studio</i></div>
    <form className="card" onSubmit={async e=>{e.preventDefault();setError("");const data=new FormData(e.currentTarget);
      try{setLoading(true);const s=await pair(String(data.get("code")));
        if(repair && open){open.session.token=s.csrf_token;setAuth(s);setRepair(false);void open.session.save()}
        else await connect(s);
      }catch(err){setError(explain(err))}finally{setLoading(false)}
    }}><h1>Pair this browser</h1><p>Enter the one-time code from <code>make pair-v2</code> in your local terminal.</p>
    <label>Pairing code<input name="code" type="password" autoComplete="off" required autoFocus/></label>
    <button className="accent" disabled={loading}>Pair browser</button>{error && <p role="alert">{error}</p>}</form></main>;
  if(open && !repair)return <>{error && <p role="alert">{error}</p>}<Editor key={open.project.id} session={open.session} project={open.project} initialAssets={open.assets}
    leave={()=>void leave()} logout={()=>void signOut()} repair={()=>setRepair(true)}/></>;
  return <main className="dashboard"><header className="bar"><div className="brand">Brand Cut <i>Studio</i></div>{auth && <button onClick={signOut}>Sign out</button>}</header>
    {loading ? <p role="status">Opening workspace…</p> : <><h1>Projects</h1>
    <label>Workspace<select value={w} onChange={async e=>{const id=e.target.value;setW(id);setProjects([]);setLoading(true);
      try{setProjects(await listProjects(id))}catch(err){setError(explain(err))}finally{setLoading(false)}}}>
      {workspaces.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
    <form className="row" onSubmit={async e=>{e.preventDefault();if(!auth || !w)return;const data=new FormData(e.currentTarget);setLoading(true);
      try{const p=await createProject(w,String(data.get("name")),auth.csrf_token,crypto.randomUUID());await loadProject(p,auth.csrf_token)}
      catch(err){setError(explain(err));setLoading(false)}}}>
      <label>Project name<input name="name" required maxLength={120} placeholder="Untitled project"/></label>
      <button className="accent" disabled={!w}>Create manual project</button></form>
    <div className="project-list">{projects.length===0 && <p>No projects in this workspace.</p>}
      {projects.map(p=><button key={p.id} onClick={()=>auth && void loadProject(p,auth.csrf_token)}>{p.name}<small>Revision {p.head_revision}</small></button>)}</div></>}
    {error && <p role="alert">{error} {error.includes("Session expired") && <button onClick={()=>setAuth(null)}>Pair browser again</button>}</p>}</main>;
}
createRoot(document.getElementById("root")!).render(<Studio/>);
