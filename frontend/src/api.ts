import type { JobView } from "./types";

async function asJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function createJob(refs: File[], clips: File[], music: File | null): Promise<string> {
  const fd = new FormData();
  refs.forEach((f) => fd.append("refs", f));
  clips.forEach((f) => fd.append("clips", f));
  if (music) fd.append("music", music);
  const { job_id } = await asJson<{ job_id: string }>(await fetch("/api/jobs", { method: "POST", body: fd }));
  return job_id;
}

export async function restyleJob(jobId: string, refs: File[]): Promise<string> {
  const fd = new FormData();
  refs.forEach((f) => fd.append("refs", f));
  const { job_id } = await asJson<{ job_id: string }>(
    await fetch(`/api/jobs/${jobId}/restyle`, { method: "POST", body: fd }),
  );
  return job_id;
}

export const getJob = async (jobId: string) => asJson<JobView>(await fetch(`/api/jobs/${jobId}`));
export const getDemo = async () => (await asJson<{ job_id: string | null }>(await fetch("/api/demo"))).job_id;
export const getHealth = async () =>
  asJson<{ gemini_key: boolean; mock: boolean; model: string; ffmpeg: boolean }>(await fetch("/api/health"));
