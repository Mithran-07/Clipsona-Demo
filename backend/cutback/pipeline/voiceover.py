"""Step 5: final reel -> spoken voiceover mixed over the music (out/final_voiced.mp4).

Gemini watches the finished reel (plus the edit timeline and the full clip log)
and writes one whole-reel script sized to the reel's length. Sarvam Bulbul
speaks it, the take is fitted to the reel, and ffmpeg mixes it in with the
music ducked under the voice. The video stream is copied, not re-encoded.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .. import gemini, jobs, tts
from ..config import Settings
from ..media import make_proxy, probe, run
from ..schemas import ClipInfo, EditPlan, StyleProfile, Voiceover, VoiceoverDraft

log = logging.getLogger("cutback.voiceover")

LEAD_IN = 0.4      # seconds of music before the voice starts
TAIL = 0.6         # seconds of music after the voice ends
MAX_PACE = 1.35    # fastest Sarvam pace we ask for when a take runs long
MAX_ATEMPO = 1.1   # extra time-stretch allowed after that

SYSTEM = """You write the spoken voiceover for a creator's short vertical reel. You will watch the \
finished reel and get its edit timeline, the captions already on screen, the creator's style profile and \
a log of all the footage they shot.

Rules:
- Speak as the creator, in the first person, in natural spoken English. Short sentences.
- The first sentence is the hook: it must grab attention immediately, in the spirit of the profile's hook.
- Follow the order of the shots so the words roughly match what is on screen.
- Add to the on-screen captions; never read them out word for word.
- Stay within the word budget: a reel this long only fits that many spoken words.
- Output only words to be spoken: no hashtags, emojis, stage directions, speaker labels or quotes.
- Be truthful to the footage: describe only what is actually shown.
"""


def word_budget(total_sec: float, wps: float) -> int:
    return max(6, round((total_sec - LEAD_IN - TAIL) * wps))


def count_words(text: str) -> int:
    return len(text.split())


def fit_pace(voice_sec: float, window_sec: float) -> float:
    """Pace to ask Sarvam for so a take that runs long fits the window."""
    if window_sec <= 0 or voice_sec <= window_sec:
        return 1.0
    return round(min(MAX_PACE, voice_sec / window_sec * 1.02), 2)


def clean_script(text: str) -> str:
    text = re.sub(r"[\[(][^\])]{0,40}[\])]", " ", text)          # (laughs), [music]
    text = re.sub(r"#\w+", " ", text)                             # hashtags
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿]", " ", text)  # emojis
    text = text.replace("“", "").replace("”", "").strip().strip('"').strip()
    return " ".join(text.split())


def _timeline(plan: EditPlan, clips: list[ClipInfo]) -> list[dict]:
    desc = {c.clip: c.description for c in clips}
    return [{"start": round(s.timeline_start, 2), "end": round(s.timeline_start + s.out - s.in_, 2),
             "clip": s.clip, "shows": desc.get(s.clip, ""), "why_this_cut": s.reason} for s in plan.segments]


def _mock_script(plan: EditPlan, clips: list[ClipInfo], budget: int) -> VoiceoverDraft:
    desc = {c.clip: c.description for c in clips}
    seen, beats = set(), []
    for s in plan.segments:
        d = desc.get(s.clip, "").rstrip(".")
        if d and d not in seen:
            seen.add(d)
            beats.append(d[0].lower() + d[1:])
    lines = ["You have to see this."] + [f"{'First' if i == 0 else 'Then'}, {b}." for i, b in enumerate(beats)]
    words: list[str] = []
    for line in lines:
        if len(words) + len(line.split()) > budget:
            break
        words += line.split()
    return VoiceoverDraft(script=" ".join(words) or "You have to see this.", tone="upbeat, casual")


def write_script(job_id: str, style: StyleProfile, clips: list[ClipInfo], plan: EditPlan,
                 budget: int, s: Settings) -> VoiceoverDraft:
    if not gemini.available():
        return _mock_script(plan, clips, budget)
    d = jobs.job_dir(job_id)
    reel = make_proxy(jobs.final_video(job_id), d / "proxies" / "final_reel.mp4", s.proxy_height)
    payload = {
        "reel_length_sec": plan.total_sec,
        "word_budget": budget,
        "style_profile": {"summary": style.summary, "hook": style.hook, "captions": style.captions.model_dump()},
        "edit_timeline": _timeline(plan, clips),
        "captions_on_screen": [c.model_dump() for c in plan.captions],
        "all_footage": [{"clip": c.clip, "shows": c.description, "hook_score": c.hook_score} for c in clips],
    }
    contents = [json.dumps(payload, indent=1), "The finished reel:", gemini.video_part(reel),
                f"Write the voiceover in at most {budget} words."]
    draft = gemini.generate_json(contents, VoiceoverDraft, system=SYSTEM, temperature=0.7)
    draft.script = clean_script(draft.script)
    if count_words(draft.script) > budget * 1.15:
        retry = contents + [f"Your draft had {count_words(draft.script)} words: \"{draft.script}\". "
                            f"Rewrite it in at most {budget} words, keeping the hook."]
        draft = gemini.generate_json(retry, VoiceoverDraft, system=SYSTEM, temperature=0.5, retries=0)
        draft.script = clean_script(draft.script)
    return draft


def _speak(text: str, dst: Path, pace: float, mock: bool) -> Path:
    return tts.macos_say_tts(text, dst, pace) if mock else tts.sarvam_tts(text, dst, pace)


def mix(reel: Path, voice: Path, dst: Path, total_sec: float, start_sec: float,
        atempo: float = 1.0, trim_to: float | None = None) -> Path:
    """Voice over the reel's music, music ducked under the voice, video copied."""
    v = ["aresample=44100", "aformat=channel_layouts=stereo", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    if atempo > 1.001:
        v.append(f"atempo={atempo:.3f}")
    if trim_to:
        v += [f"atrim=0:{trim_to:.3f}", f"afade=t=out:st={max(0.0, trim_to - 0.3):.3f}:d=0.3"]
    delay = int(start_sec * 1000)
    v += [f"adelay={delay}|{delay}", "apad"]
    filters = ";".join([
        f"[1:a]{','.join(v)},asplit=2[vmix][vside]",
        "[0:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.9[music]",
        "[music][vside]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]",
        "[ducked][vmix]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[aout]",
    ])
    tmp = dst.with_suffix(".part.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(reel), "-i", str(voice), "-filter_complex", filters,
         "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
         "-t", f"{total_sec:.3f}", "-movflags", "+faststart", str(tmp)])
    tmp.replace(dst)
    return dst


def _skip(job_id: str, base: dict, note: str, warn: bool = True) -> Voiceover:
    vo = Voiceover(status="skipped", note=note, **base)
    jobs.write_out(job_id, "voiceover", vo)
    if warn:
        jobs.add_warning(job_id, f"Voiceover skipped: {note}")
    return vo


def add_voiceover(job_id: str, style: StyleProfile, clips: list[ClipInfo], plan: EditPlan,
                  s: Settings) -> Voiceover:
    mock = s.cutback_mock
    budget = word_budget(plan.total_sec, s.voiceover_wps)
    base: dict = {"word_budget": budget, "language": s.voiceover_language}
    jobs.voiced_video(job_id).unlink(missing_ok=True)

    try:
        draft = write_script(job_id, style, clips, plan, budget, s)
    except gemini.GeminiError as e:
        return _skip(job_id, base, f"script could not be written ({str(e)[:160]})")
    base |= {"script": draft.script, "tone": draft.tone, "words": count_words(draft.script)}

    if mock and not tts.say_available():
        return _skip(job_id, base, "mock mode needs macOS `say` for a stand-in voice", warn=False)
    if not mock and not s.sarvam_api_key:
        return _skip(job_id, base, "SARVAM_API_KEY is not set")
    base |= ({"provider": "macos-say", "model": "say", "speaker": s.mock_tts_voice} if mock else
             {"provider": "sarvam", "model": s.sarvam_model, "speaker": s.sarvam_speaker})

    work = jobs.job_dir(job_id) / "work"
    voice = work / "voice.wav"
    window = plan.total_sec - LEAD_IN - TAIL
    try:
        _speak(draft.script, voice, 1.0, mock)
        dur, pace = probe(voice).duration, 1.0
        if dur > window:  # ask the voice itself to speak faster first: sounds natural
            pace = fit_pace(dur, window)
            _speak(draft.script, voice, pace, mock)
            dur = probe(voice).duration
    except tts.TTSError as e:
        return _skip(job_id, base, str(e)[:200])

    atempo = min(MAX_ATEMPO, dur / window) if dur > window else 1.0
    fitted = dur / atempo
    trim_to = window if fitted > window + 0.05 else None
    mix(jobs.final_video(job_id), voice, jobs.voiced_video(job_id), plan.total_sec, LEAD_IN, atempo, trim_to)
    if trim_to:
        jobs.add_warning(job_id, "Voiceover ran long; its last words were faded out")

    vo = Voiceover(status="ok", pace=round(pace * atempo, 2), duration_sec=round(min(fitted, window), 2),
                   start_sec=LEAD_IN, **base)
    jobs.write_out(job_id, "voiceover", vo)
    return vo
