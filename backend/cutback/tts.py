"""Text-to-speech: Sarvam Bulbul over REST, plus macOS `say` for mock mode."""

from __future__ import annotations

import base64
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx

from .config import get_settings
from .media import run

log = logging.getLogger("cutback.tts")

SARVAM_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_MAX_CHARS = 2500
SAMPLE_RATE = 44100


class TTSError(RuntimeError):
    pass


_FRIENDLY = {
    400: "Sarvam rejected the request (400)",
    401: "SARVAM_API_KEY was rejected (401). Check the key in .env.local",
    402: "Sarvam credits are used up (402). Top up at https://dashboard.sarvam.ai",
    403: "SARVAM_API_KEY has no access to text-to-speech (403)",
    429: "Sarvam rate limit or quota hit (429). Wait a minute and try again",
}


def split_text(text: str, limit: int = SARVAM_MAX_CHARS) -> list[str]:
    """Split on sentence ends so every chunk fits one request."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks, cur = [], ""
    for sent in sentences:
        while len(sent) > limit:  # a single giant sentence: hard-split on a space
            cut = sent.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            chunks.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        trial = f"{cur} {sent}".strip()
        if len(trial) <= limit:
            cur = trial
        else:
            chunks.append(cur)
            cur = sent
    if cur:
        chunks.append(cur)
    return [c for c in chunks if c]


def _sarvam_chunk(client: httpx.Client, text: str, pace: float) -> bytes:
    s = get_settings()
    body = {
        "text": text,
        "language_code": s.voiceover_language,
        "model": s.sarvam_model,
        "speaker": s.sarvam_speaker or None,
        "pace": round(min(2.0, max(0.5, pace)), 2),
        "speech_sample_rate": SAMPLE_RATE,
        "output_audio_codec": "wav",
    }
    try:
        r = client.post(SARVAM_URL, json=body, headers={"api-subscription-key": s.sarvam_api_key})
    except httpx.HTTPError as e:
        raise TTSError(f"Could not reach Sarvam: {e}") from e
    if r.status_code != 200:
        detail = r.text[:200].replace("\n", " ")
        base = _FRIENDLY.get(r.status_code, f"Sarvam error {r.status_code}")
        raise TTSError(f"{base}: {detail}" if r.status_code in (400, 422) or r.status_code not in _FRIENDLY else base)
    audios = r.json().get("audios") or []
    if not audios:
        raise TTSError("Sarvam returned no audio")
    return base64.b64decode(audios[0])


def sarvam_tts(text: str, dst_wav: Path, pace: float = 1.0) -> Path:
    """Speak `text` with Sarvam Bulbul into a WAV file."""
    s = get_settings()
    if not s.sarvam_api_key:
        raise TTSError("SARVAM_API_KEY is not set")
    chunks = split_text(text)
    if not chunks:
        raise TTSError("Nothing to speak")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=s.sarvam_timeout_sec) as client:
        parts = [_sarvam_chunk(client, c, pace) for c in chunks]
    if len(parts) == 1:
        dst_wav.write_bytes(parts[0])
        return dst_wav
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for i, data in enumerate(parts):
            f = Path(tmp) / f"p{i}.wav"
            f.write_bytes(data)
            files.append(f)
        lst = Path(tmp) / "list.txt"
        lst.write_text("".join(f"file '{f}'\n" for f in files))
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-ar", str(SAMPLE_RATE), str(dst_wav)])
    return dst_wav


def say_available() -> bool:
    return shutil.which("say") is not None


def macos_say_tts(text: str, dst_wav: Path, pace: float = 1.0) -> Path:
    """Offline stand-in for mock mode: the macOS `say` voice, converted to WAV."""
    if not say_available():
        raise TTSError("macOS `say` is not available")
    s = get_settings()
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        aiff = Path(tmp) / "voice.aiff"
        cmd = ["say", "-r", str(int(175 * pace)), "-o", str(aiff)]
        if s.mock_tts_voice:
            cmd[1:1] = ["-v", s.mock_tts_voice]
        proc = subprocess.run([*cmd, text], capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:  # voice not installed: fall back to the system default
            proc = subprocess.run(["say", "-r", str(int(175 * pace)), "-o", str(aiff), text],
                                  capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not aiff.exists():
            raise TTSError(f"`say` failed: {proc.stderr.strip()[:200]}")
        run(["ffmpeg", "-y", "-v", "error", "-i", str(aiff), "-ar", str(SAMPLE_RATE), "-ac", "1", str(dst_wav)])
    return dst_wav
