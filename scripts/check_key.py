"""Check that GEMINI_API_KEY (and SARVAM_API_KEY, if set) work. Run: make check-key"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel

from cutback import gemini, tts
from cutback.config import get_settings
from cutback.media import probe


class Pong(BaseModel):
    ok: bool


def check_sarvam() -> int:
    """One tiny text-to-speech call (about 10 characters)."""
    s = get_settings()
    if not s.sarvam_api_key:
        print("SKIP  Sarvam  ->  SARVAM_API_KEY is empty (voiceovers will be skipped)")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        try:
            wav = tts.sarvam_tts("Testing one.", Path(tmp) / "t.wav")
            print(f"OK    Sarvam {s.sarvam_model} / {s.sarvam_speaker}  ->  {probe(wav).duration:.1f}s of audio")
            return 0
        except tts.TTSError as e:
            print(f"FAIL  Sarvam {s.sarvam_model} / {s.sarvam_speaker}  ->  {e}")
            return 1


def main() -> int:
    s = get_settings()
    status = check_sarvam()
    if not s.gemini_api_key:
        print("FAIL  Gemini  ->  GEMINI_API_KEY is empty. Add it to .env.local")
        return 1
    for model in dict.fromkeys([s.gemini_model, s.planner_model]):
        try:
            r = gemini.generate_json(['Return {"ok": true}'], Pong, model=model, retries=0)
            print(f"OK    {model}  ->  {r}")
        except gemini.GeminiError as e:
            print(f"FAIL  {model}  ->  {e}")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
