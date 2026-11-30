import { useEffect, useRef, useState } from "react";
import { ApiError, createRender, getRender, listRenders, type RenderJob, type RenderRequest } from "../mediaApi";
import { EditingSession, explain } from "./session";

const inProgress = (job: RenderJob) => job.state === "queued" || job.state === "running";

function mergeJobs(current: RenderJob[], incoming: RenderJob[]) {
  const jobs = new Map(current.map(job => [job.id, job]));
  for (const job of incoming) {
    const prior = jobs.get(job.id);
    // A slower history request can arrive after a fresher creation or status response.
    if (prior && (!inProgress(prior) || (prior.state === "running" && job.state === "queued"))) continue;
    jobs.set(job.id, job);
  }
  return [...jobs.values()].sort((a,b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id));
}

export function Exports({session, repair}: {session: EditingSession; repair: () => void}) {
  const {workspace_id:w, project_id:p} = session.base.doc;
  const [open, setOpen] = useState(!!session.pendingRender);
  const [jobs, setJobs] = useState<RenderJob[]>([]);
  const [selected, setSelected] = useState("");
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  const [historyError, setHistoryError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(false);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [failedPreview, setFailedPreview] = useState("");
  const job = jobs.find(item => item.id === selected) ?? jobs[0];
  const alive = useRef(true);
  const posting = useRef(false);

  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    if (!open) return;
    let active = true;
    setHistoryError(""); setLoading(true);
    listRenders(w,p).then(result => {
      if (active) setJobs(prior => mergeJobs(prior, result));
    }).catch(e => {
      if (active) { setHistoryError(explain(e)); setSessionExpired(e instanceof ApiError && e.status === 401); }
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [w,p,open,refresh]);

  const pollID = open && job && inProgress(job) ? job.id : "";
  useEffect(() => {
    if (!pollID) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const current = await getRender(w,p,pollID);
        if (!active) return;
        setJobs(prior => mergeJobs(prior,[current]));
        if (inProgress(current)) timer = setTimeout(poll,800);
      } catch (e) {
        if (active) {
          setHistoryError("Could not refresh export status. " + explain(e));
          setSessionExpired(e instanceof ApiError && e.status === 401);
        }
      }
    }
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [w,p,pollID,refresh]);

  async function start(replay?: RenderRequest) {
    if (posting.current) return;
    posting.current = true;
    setOpen(true); setError(""); setSessionExpired(false);
    try {
      let packet = replay;
      if (!packet) {
        setAction("Confirming saved revision…");
        const revision = await session.revisionForExport();
        if (!alive.current) return;
        packet = {revision,key:crypto.randomUUID()};
      }
      session.pendingRender = packet;
      setAction("Requesting export of r" + packet.revision + "…");
      const result = await createRender(w,p,session.token,packet);
      session.pendingRender = undefined;
      if (alive.current) {
        setJobs(prior => mergeJobs(prior,[result]));
        setSelected(result.id);
      }
    } catch (e) {
      const expired = e instanceof ApiError && e.status === 401;
      if (e instanceof ApiError && !expired && e.status < 500 && e.status !== 408) session.pendingRender = undefined;
      if (alive.current) {
        setSessionExpired(expired);
        setError(explain(e));
      }
    } finally {
      posting.current = false;
      if (alive.current) setAction("");
    }
  }

  return <>
    <button aria-expanded={open} aria-controls="exports" onClick={() => setOpen(value => !value)}>Exports</button>
    <button className="accent" disabled={!session.doc.sequence.length || !!session.conflict || !!action || !!session.pendingRender}
      onClick={() => void start()}>Export MP4</button>
    {open && <section id="exports" aria-label="Exports" className="panel exports">
      <h2>Exports<button onClick={() => setRefresh(n => n+1)}>Refresh list</button></h2>
      {action && <p role="status">{action}</p>}
      {error && <p role="alert">{error}</p>}
      {historyError && <p role="alert">{historyError}</p>}
      {sessionExpired && <button onClick={repair}>Pair again</button>}
      {!action && session.pendingRender && <div>
        <p>Receipt for revision r{session.pendingRender.revision} is unconfirmed.</p>
        <button onClick={() => void start(session.pendingRender)}>Retry same request</button>
      </div>}
      {jobs.length === 0 && !action && !historyError && <p>{loading ? "Loading exports…" : "No exports yet."}</p>}
      {jobs.length > 0 && <div className="export-list" aria-label="Export history">
        {jobs.map(item => <button key={item.id} aria-pressed={job?.id === item.id}
          title={item.created_at} onClick={() => setSelected(item.id)}>r{item.revision} · {item.state}</button>)}
      </div>}
      {job && <div key={job.id} className="export-result">
        <p aria-live="polite">Revision r{job.revision} · {job.state}</p>
        {job.state === "failed" && <p role="alert">Export failed · {job.error_code}. Select Export MP4 to try again.</p>}
        {job.state === "completed" && job.output && job.content_url && <>
          <video aria-label="Export preview" controls preload="metadata" src={job.content_url}
            onError={() => setFailedPreview(job.id)} onLoadedMetadata={() => setFailedPreview("")}/>
          {failedPreview === job.id && <p role="alert">The browser could not load this export preview.</p>}
          <div><p>{job.output.width} × {job.output.height} · {job.output.fps} fps · {job.output.frames} frames · {job.output.duration_seconds.toFixed(2)} s</p>
          <p>{job.output.video_codec.toUpperCase()} · {job.output.audio_codec.toUpperCase()} · {job.output.sample_rate.toLocaleString()} Hz</p>
          <a href={job.content_url + "?download=true"} download={"clipsona-r" + job.revision + ".mp4"}>Download MP4</a></div>
        </>}
      </div>}
    </section>}
  </>;
}
