"""Profile the existing synthetic assistant workflow in new local process trees."""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from editorial_evaluation import digest, read_json

REPO = Path(__file__).resolve().parents[1]
HARNESS = "frontend/scripts/check-render-browser.cjs"
SAMPLE_SECONDS = 0.2
FIXTURES = {
    "rapid.mp4": ("reference", "Six-frame authored card cuts."),
    "slow.mp4": ("reference", "Thirty-frame authored card cuts."),
    "tone.mp4": ("original", "Authored numbered frames and 440 Hz source tone."),
    "quiet.mp4": ("original", "Authored numbered frames with silent source."),
    "pulse.wav": ("music", "Four seconds of authored pulses."),
}
FOLDERS = {"reference": "references", "original": "originals", "music": "music"}


def process_rss(root_pid):
    rows = subprocess.check_output(["ps", "-A", "-o", "pid=,ppid=,rss="], text=True)
    processes = [tuple(map(int, line.split())) for line in rows.splitlines() if line.strip()]
    tree = {root_pid}
    while (expanded := tree | {pid for pid, parent, _ in processes if parent in tree}) != tree:
        tree = expanded
    return sum(rss for pid, _, rss in processes if pid in tree) * 1024


def bytes_visible(root):
    total = 0
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder, name)
            try:
                if not path.is_symlink():
                    total += path.stat().st_size
            except FileNotFoundError:
                continue
    return total


def create_manifest(root):
    from cp3b_fixtures import generate

    inputs = root / "fixture"
    inputs.mkdir()
    raw = inputs / "generated"
    generate(raw, frame_markers=True)
    records = []
    for name, (role, description) in FIXTURES.items():
        target = inputs / FOLDERS[role] / name
        target.parent.mkdir(exist_ok=True)
        (raw / name).rename(target)
        records.append(
            {
                "path": target.relative_to(inputs).as_posix(),
                "role": role,
                "sha256": digest(target),
                "permission": {
                    "basis": "synthetic",
                    "evidence_ref": "scripts/cp3b_fixtures.py",
                    "confirmed_for_local_edit_and_review": True,
                },
                "lighting": "Authored luminance." if role != "music" else "Not applicable.",
                "camera_motion": "Synthetic static cards." if role != "music" else "Not applicable.",
                "editing_characteristics": description,
            }
        )
    path = inputs / "manifest.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "dataset_id": "cp4a-fixture-slow",
                "category": "product",
                "media_kind": "synthetic",
                "assets": records,
                "creative_brief": "Open with a dramatic reveal",
                "target_frames": 360,
                "reference_preference": "single",
                "reference_path": "references/slow.mp4",
                "source_audio": "retain",
                "music": {"include": True, "align_pulses": True},
                "opening_caption": "I",
                "expected_characteristics": ["Authored marker and audio behavior only."],
            },
            indent=2,
        )
        + "\n"
    )
    return path


def profile(folder, cache):
    folder.mkdir()
    tmp = folder / "temp"
    evidence = folder / "evidence"
    tmp.mkdir()
    evidence.mkdir()
    env = {
        **os.environ,
        "TMPDIR": str(tmp),
        "CP2B_EVIDENCE": str(evidence),
        "CP4A_PROFILE": "1",
        "NUMBA_CACHE_DIR": str(cache),
        "CUTBACK_MOCK": "1",
        "GEMINI_API_KEY": "",
        "SARVAM_API_KEY": "",
        "HTTP_PROXY": "http://127.0.0.1:9",
        "HTTPS_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
        "NO_PROXY": "127.0.0.1,localhost",
    }
    env.setdefault("CUTBACK_V2_CAPTION_FONT", str(Path.home() / "Library/Fonts/DejaVuSans-Bold.ttf"))
    command = ["node", HARNESS, "--assistant"]
    ram_samples, disk_samples = [], []
    start = time.monotonic()
    with (folder / "browser.log").open("w") as log:
        with subprocess.Popen(command, cwd=REPO, env=env, stdout=log, stderr=log, start_new_session=True) as child:
            try:
                while child.poll() is None:
                    if time.monotonic() - start > 240:
                        raise TimeoutError("fixture run exceeded four minutes")
                    try:
                        ram_samples.append(process_rss(child.pid))
                    except subprocess.SubprocessError:
                        pass
                    disk_samples.append(bytes_visible(tmp))
                    time.sleep(SAMPLE_SECONDS)
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
                    child.wait()
        if child.returncode:
            raise RuntimeError(f"fixture exited {child.returncode}; see {folder / 'browser.log'}")
    (run,) = evidence.glob("cp3c-browser-*")
    browser = read_json(run / "manifest.json")
    return {
        "command": command,
        "exit_code": 0,
        "wall_ms": (time.monotonic() - start) * 1000,
        "chromium": browser["chromium"],
        "sample_sleep_seconds": SAMPLE_SECONDS,
        "process_tree_peak_rss_bytes": max(ram_samples, default=None),
        "sampled_temp_tree_bytes": max(disk_samples, default=None),
        "retained_evidence_bytes": bytes_visible(evidence),
        "evidence_path": run.relative_to(folder.parent).as_posix(),
        "stages": read_json(run / "cp4a-stage-timing.json"),
        "planning_response_ms": {pace: browser["assistant"][pace]["roundtrip_ms"] for pace in ("rapid", "slow")},
        "unavailable": [
            "Upload time includes normalization; normalization alone has no exposed stage clock.",
            "Analysis job timestamps cover reference, source and music together; separate clocks unavailable.",
            "Sampled RSS sums child RSS including shared pages. Preview sampling is headless and idle.",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path, help="new directory outside the reviewed source tree")
    args = p.parse_args()
    target = args.output.resolve()
    if target.is_relative_to(REPO):
        p.error("place benchmark results outside the source checkout")
    os.umask(0o077)
    target.mkdir()
    manifest = create_manifest(target)
    report = {
        "media_kind": "synthetic",
        "condition": "First and repeat local runs with fresh app, browser and registry. System caches were not flushed.",
        "manifest": manifest.relative_to(target).as_posix(),
        "runs": {},
    }
    for name in ("first", "repeat"):
        report["runs"][name] = profile(target / name, target / "numba-cache")
        (target / "profile.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(target / "profile.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
