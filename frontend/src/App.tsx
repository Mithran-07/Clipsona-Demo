import { useEffect, useState } from "react";
import { createJob, getDemo, getHealth, getJob, restyleJob } from "./api";
import { usePollJob } from "./usePollJob";
import type { JobView } from "./types";
import { UploadRow } from "./components/UploadRow";
import { StepTracker } from "./components/StepTracker";
import { WhatItLearned } from "./components/WhatItLearned";
import { HowItEdited } from "./components/HowItEdited";
import { FinalEdit } from "./components/FinalEdit";
import { CompareStyles } from "./components/CompareStyles";
import { Panel, type PanelState } from "./components/ui";

const readHashJob = () => new URLSearchParams(window.location.hash.slice(1)).get("job");

export default function App() {
  const [refs, setRefs] = useState<File[]>([]);
  const [clips, setClips] = useState<File[]>([]);
  const [music, setMusic] = useState<File | null>(null);
  const [jobId, setJobId] = useState<string | null>(readHashJob);
  const [previous, setPrevious] = useState<JobView | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [health, setHealth] = useState<{ gemini_key: boolean; mock: boolean; model: string } | null>(null);
  const [hasDemo, setHasDemo] = useState(false);
  const { job, error: pollError } = usePollJob(jobId);

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
    getDemo().then((id) => setHasDemo(!!id)).catch(() => setHasDemo(false));
  }, []);

  useEffect(() => {
    if (jobId) window.history.replaceState(null, "", `#job=${jobId}`);
  }, [jobId]);

  // Pasting a different #job=<id> into the address bar switches to that job.
  useEffect(() => {
    const onHash = () => { const id = readHashJob(); if (id) { setPrevious(null); setJobId(id); } };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // When a restyled job finishes, load its source so both edits can be compared.
  useEffect(() => {
    if (job?.status === "done" && job.source_job && previous?.job_id !== job.source_job) {
      getJob(job.source_job).then(setPrevious).catch(() => undefined);
    }
  }, [job?.status, job?.source_job, previous?.job_id]);

  const running = !!job && job.status !== "done" && job.status !== "error";
  const busy = submitting || running;

  const start = async (fn: () => Promise<string>, keepPrevious = false) => {
    setSubmitError(null);
    setSubmitting(true);
    if (!keepPrevious) setPrevious(null);
    try {
      setJobId(await fn());
    } catch (e) {
      setSubmitError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const stateOf = (ready: boolean, active: boolean): PanelState => (ready ? "done" : active && running ? "active" : "pending");
  const learned = stateOf(!!job?.style_profile, true);
  const edited = stateOf(!!job?.edit_plan, job?.status === "planning");
  const final = stateOf(!!job?.video_url, job?.status === "rendering" || job?.status === "voicing");
  const clipNames = job?.clips ?? clips.map((c) => c.name);

  return (
    <div className="mx-auto max-w-[1500px] space-y-6 px-4 py-6 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Cut<span className="text-accent">back</span>
          </h1>
          <p className="text-sm text-muted">Learns your editing style from your reels, then edits new footage like you would.</p>
        </div>
        {health && (
          <span className={`rounded-full border px-3 py-1 text-xs ${health.mock ? "border-yellow-500/40 text-yellow-300" : health.gemini_key ? "border-edge text-muted" : "border-bad/50 text-bad"}`}>
            {health.mock ? "Mock mode · no API calls" : health.gemini_key ? `Gemini · ${health.model}` : "GEMINI_API_KEY missing"}
          </span>
        )}
      </header>

      <UploadRow refs={refs} clips={clips} music={music} setRefs={setRefs} setClips={setClips} setMusic={setMusic}
        busy={busy} canDemo={hasDemo}
        onGenerate={() => start(() => createJob(refs, clips, music))}
        onDemo={() => start(async () => {
          const id = await getDemo();
          if (!id) throw new Error("No cached demo job yet (make save-demo JOB=<id>)");
          return id;
        })} />

      {(submitError || pollError || job?.status === "error") && (
        <div className="rounded-xl border border-bad/40 bg-bad/10 px-4 py-3 text-sm text-bad">
          {submitError || job?.error || pollError}
        </div>
      )}

      {job && (
        <>
          <StepTracker job={job} />
          {job.warnings.length > 0 && (
            <ul className="mx-auto max-w-3xl space-y-1 text-center text-xs text-yellow-300/80">
              {job.warnings.map((w, i) => <li key={i}>⚠ {w}</li>)}
            </ul>
          )}
          <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.25fr)_minmax(0,1.1fr)]">
            <Panel step={1} title="What it learned" subtitle="Style profile from the reference reels"
              state={learned} activeLabel="Watching the reference reels…">
              {job.style_profile && <WhatItLearned p={job.style_profile} />}
            </Panel>
            <Panel step={2} title="How it edited" subtitle="Every cut, and why"
              state={edited} activeLabel={job.status === "planning" ? "Planning the edit…" : "Understanding the clips…"}>
              {job.edit_plan && <HowItEdited plan={job.edit_plan} clips={clipNames} clipInfo={job.clip_analysis} />}
            </Panel>
            <Panel step={3} title="Final edit" subtitle="Output next to the reference"
              state={final} activeLabel={job.status === "voicing" ? "Recording the voiceover…" : "Rendering the reel…"}
              className="lg:col-span-2 2xl:col-span-1">
              {job.video_url && job.edit_plan && (
                <FinalEdit videoUrl={job.video_url} voicedUrl={job.voiced_video_url} musicUrl={job.music_video_url}
                  voiceover={job.voiceover} refs={job.refs} plan={job.edit_plan} busy={busy}
                  onRestyle={(files) => { const src = job; start(() => restyleJob(src.job_id, files), true); setPrevious(src); }} />
              )}
            </Panel>
          </div>
          {previous && job.status === "done" && job.source_job === previous.job_id && (
            <CompareStyles a={previous} b={job} />
          )}
        </>
      )}
    </div>
  );
}
