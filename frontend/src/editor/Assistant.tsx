import {useState} from "react";
import {ApiError,approveInstruction,discardInstruction,getTimeline,proposeInstruction,
  type AssistantDelta,type AssistantProposal,type AssistantTarget} from "../mediaApi";
import type {EditHistory} from "./commands";
import {EditingSession,explain} from "./session";

function Changes({proposal}:{proposal:AssistantProposal}) {
  const d=proposal.diff;
  const rows:{label:string;field:string;before:string;after:string}[]=[];
  function add(label:string,delta:AssistantDelta) {
    const keys=new Set([...Object.keys(delta.before??{}),...Object.keys(delta.after??{})]);
    for(const field of keys) {
      const before=delta.before?.[field],after=delta.after?.[field];
      if(before!==after) rows.push({label,field,before:String(before??"—"),after:String(after??"Removed")});
    }
  }
  for(const [label,changes] of [["Source interval",d.source_ranges],["Sequence position",d.positions],
    ["Clip audio",d.clip_audio],["Caption",d.captions]] as const)
    for(const [id,delta] of Object.entries(changes)) add(label+" "+id,delta);
  if(d.music)add("Music",d.music);
  return <><p>{proposal.origin} · {proposal.commands.map(c=>c.type).join(", ")} · r{proposal.base_revision}</p>
    {d.duration.before!==d.duration.after&&<p>Duration {d.duration.before} → {d.duration.after} frames</p>}
    {proposal.warnings.concat(proposal.unsupported).map(v=><p key={v}>{v}</p>)}
    <table><thead><tr><th>Change</th><th>Before</th><th>Proposed</th></tr></thead>
      <tbody>{rows.map(r=><tr key={r.label+r.field}><th scope="row" style={{overflowWrap:"anywhere"}}>{r.label} · {r.field}</th>
        <td>{r.before}</td><td>{r.after}</td></tr>)}</tbody></table></>;
}

type Review = {proposal:AssistantProposal; generation:number; key:string};
type Approval = {proposal:AssistantProposal; revision:number; generation:number; previousHistory:EditHistory};

export function Assistant({session,target,label}:{session:EditingSession;target:AssistantTarget|null;label:string}) {
  const [instruction,setInstruction]=useState(""),[review,setReview]=useState<Review|null>(null);
  const [last,setLast]=useState<Approval|null>(null),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
  const [open,setOpen]=useState(false);
  const {workspace_id:w,project_id:p}=session.base.doc;
  const proposal=review?.proposal;
  const stale=!!review&&(session.pending||!!session.conflict||session.base.doc.revision!==proposal?.base_revision||
    review.generation!==session.editGeneration||proposal?.instruction!==instruction||target?.id!==proposal.intent.target.id||
    target?.kind!==proposal.intent.target.kind);
  const canUndo=last&&session.base.doc.revision===last.revision&&session.editGeneration===last.generation&&!session.pending&&!session.conflict;
  async function run(action:()=>Promise<void>) {
    setBusy(true);setMessage("");
    try {await action();}
    catch(e) {
      if(e instanceof ApiError && e.status===412) {
        try {session.openPublished(await getTimeline(w,p));}catch{/* Keep the original conflict visible. */}
      }
      setMessage(e instanceof ApiError && e.detail ? e.detail : explain(e));
    } finally {setBusy(false);}
  }
  async function discard() {
    if(review)await discardInstruction(review.proposal,session.token);
    setReview(null);
  }
  async function generate() {
    await discard();
    const captured=session.editGeneration;
    const revision=await session.savedRevision("reviewing an instruction");
    if(captured!==session.editGeneration||session.pending)throw new Error("The selection changed while saving. Review your current edit.");
    const proposal=await proposeInstruction(w,p,session.token,revision,instruction,target);
    setReview({proposal,generation:captured,key:crypto.randomUUID()});
  }
  async function apply() {
    if(!review||stale)return;
    const previousHistory=session.history;
    const accepted=await approveInstruction(review.proposal,session.token,review.key);
    const head=await getTimeline(w,p);
    session.openPublished(head);
    setLast({proposal:review.proposal,revision:accepted.doc.revision,generation:review.generation,previousHistory});
    setReview(null);
    setMessage("Approved as revision "+accepted.doc.revision+".");
  }
  async function undo() {
    if(!last||!canUndo)return;
    await session.save(last.proposal.base_revision);
    if(session.conflict||session.pending||session.paused)throw new Error(session.notice||"Review the current revision before restoring.");
    // The guarded restore recovered exactly the manual baseline that owned these snapshots.
    session.history=last.previousHistory;
    session.notify();
    setMessage("Restored revision "+last.proposal.base_revision+" as revision "+session.base.doc.revision+".");setLast(null);
  }
  return <section><button aria-expanded={open} disabled={busy} onClick={()=>void run(async()=>{
    if(open)await discard();setOpen(!open);
  })}>Editing assistant</button>
    {open&&<><h3>Instruction-based editing</h3><p>Selected target · {label}</p>
      <p>Try “Mute this clip”, “Remove five frames from the end of this clip”, “Set background music volume to 20%” or ‘Change this caption to "New Collection"’.</p>
      <label>Editing instruction<textarea aria-label="Editing instruction" maxLength={512} value={instruction} disabled={busy} onChange={e=>setInstruction(e.target.value)}/></label>
      <button disabled={busy||!instruction.trim()||!!session.conflict} onClick={()=>void run(generate)}>Generate proposal</button>
      {busy&&<p role="status">Processing instruction…</p>}
      {proposal&&<section><h3>Review instruction</h3><p>{proposal.instruction}</p><Changes proposal={proposal}/>
        <p>Review expires at <time dateTime={proposal.expires_at}>{new Date(proposal.expires_at).toLocaleTimeString()}</time>.</p>
        {stale&&<p role="status">The edit or selection changed. Generate a fresh proposal.</p>}
        <button disabled={busy||stale} onClick={()=>void run(apply)}>Apply proposal</button>
        <button disabled={busy} onClick={()=>void run(async()=>{await discard();setMessage("Proposal rejected.");})}>Reject proposal</button></section>}
      {last&&<><p>Approved in r{last.revision} · {last.proposal.instruction}</p>
        <button disabled={busy||!canUndo} onClick={()=>void run(undo)}>Undo approved change</button>
        {!canUndo&&<p>Review the later edits in History before restoring a revision.</p>}</>}
    </>}
    {message&&<p role="status">{message}</p>}
  </section>;
}
