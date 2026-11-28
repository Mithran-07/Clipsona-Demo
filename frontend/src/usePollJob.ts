import { useEffect, useState } from "react";
import { getJob } from "./api";
import type { JobView } from "./types";

/** Poll a job every `ms` until it is done or failed. */
export function usePollJob(jobId: string | null, ms = 1500) {
  const [job, setJob] = useState<JobView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setJob(null);
    setError(null);
    if (!jobId) return;
    let stop = false;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const j = await getJob(jobId);
        if (stop) return;
        setJob(j);
        setError(null);
        if (j.status === "done" || j.status === "error") return;
      } catch (e) {
        if (stop) return;
        setError((e as Error).message);
      }
      timer = window.setTimeout(tick, ms);
    };
    tick();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [jobId, ms]);

  return { job, error };
}
