"""Run one pipeline step on an existing job folder, for debugging.

  PYTHONPATH=backend .venv/bin/python scripts/run_step.py learn   <job_id>
  PYTHONPATH=backend .venv/bin/python scripts/run_step.py analyze <job_id>
  PYTHONPATH=backend .venv/bin/python scripts/run_step.py plan    <job_id>
  PYTHONPATH=backend .venv/bin/python scripts/run_step.py render  <job_id>
  PYTHONPATH=backend .venv/bin/python scripts/run_step.py voice   <job_id>   (add/redo the voiceover)
  PYTHONPATH=backend .venv/bin/python scripts/run_step.py all     <job_id>
"""

from __future__ import annotations

import logging
import sys

from cutback import jobs
from cutback.config import get_settings
from cutback.pipeline.analyze_clips import analyze_clips, load_clip_analysis
from cutback.pipeline.learn_style import learn_style
from cutback.pipeline.plan_edit import plan_edit, resolve_music_path
from cutback.pipeline.render import render
from cutback.pipeline.runner import run_job
from cutback.pipeline.voiceover import add_voiceover
from cutback.schemas import EditPlan, StyleProfile


def main(step: str, job_id: str) -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    d = jobs.job_dir(job_id)
    if step == "learn":
        print(learn_style(job_id, s).model_dump_json(indent=2))
    elif step == "analyze":
        for c in analyze_clips(job_id, s):
            print(c.model_dump_json())
    elif step == "plan":
        style = StyleProfile.model_validate(jobs.read_out(job_id, "style_profile"))
        print(plan_edit(job_id, style, load_clip_analysis(job_id), s).model_dump_json(indent=2, by_alias=True))
    elif step == "render":
        plan = EditPlan.model_validate(jobs.read_out(job_id, "edit_plan"))
        print(render(plan, d / "clips", resolve_music_path(job_id, plan.music, s), d / "work", jobs.final_video(job_id), s))
    elif step == "voice":
        style = StyleProfile.model_validate(jobs.read_out(job_id, "style_profile"))
        plan = EditPlan.model_validate(jobs.read_out(job_id, "edit_plan"))
        print(add_voiceover(job_id, style, load_clip_analysis(job_id), plan, s).model_dump_json(indent=2))
    elif step == "all":
        run_job(job_id)
        print(jobs.read_status(job_id))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
