import subprocess

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cutback import tts
from cutback.media import probe
from cutback.pipeline.voiceover import clean_script, count_words, fit_pace, mix, word_budget


def test_word_budget_scales_with_length():
    assert word_budget(18.0, 2.4) == 41
    assert word_budget(2.0, 2.4) == 6  # never below a usable minimum


def test_fit_pace():
    assert fit_pace(10.0, 12.0) == 1.0
    assert fit_pace(13.0, 12.0) == pytest.approx(1.1, abs=0.01)
    assert fit_pace(30.0, 12.0) == 1.35  # capped: the rest is handled by atempo/trim


def test_split_text_respects_limit_and_sentences():
    sentence = "This is a sentence about the reel. "
    text = sentence * 120  # ~4200 chars
    chunks = tts.split_text(text, limit=2500)
    assert len(chunks) == 2
    assert all(len(c) <= 2500 for c in chunks)
    assert all(c.endswith(".") for c in chunks)
    assert " ".join(chunks) == " ".join(text.split())


def test_split_text_hard_splits_a_giant_sentence():
    chunks = tts.split_text("word " * 1000, limit=500)
    assert all(len(c) <= 500 for c in chunks) and len(chunks) >= 10


def test_clean_script():
    raw = '"Morning rides hit different 🐎 (laughs) #horses [music] Let\'s go."'
    out = clean_script(raw)
    assert out == "Morning rides hit different Let's go."
    assert count_words(out) == 6


def _rms(path, start, dur):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(dur), "-i", str(path),
                          "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
    return float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0


def test_mix_keeps_video_and_adds_voice(media_dir, tmp_path):
    # a 4 s "reel" with a quiet tone as music, and a 2 s louder tone as the "voice"
    reel = tmp_path / "reel.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-af", "volume=0.05",
                    "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(reel)], check=True)
    voice = tmp_path / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=660:sample_rate=44100",
                    "-t", "2", str(voice)], check=True)
    out = mix(reel, voice, tmp_path / "voiced.mp4", total_sec=4.0, start_sec=0.4)
    info = probe(out)
    assert (info.width, info.height) == (360, 640) and info.has_audio
    assert abs(info.duration - 4.0) < 0.15
    # louder while the voice plays (0.6-2.2 s) than after it ends (3.0-4.0 s)
    assert _rms(out, 0.8, 1.2) > 2 * _rms(out, 3.0, 0.9)


@pytest.mark.skipif(not tts.say_available(), reason="macOS `say` not available")
def test_mock_job_gets_a_voiceover(mock_env, media_dir):
    from cutback.api import app
    client = TestClient(app)
    files = [("refs", ("ref_a.mp4", (media_dir / "ref_a.mp4").read_bytes(), "video/mp4"))]
    files += [("clips", (f"clip_{i:02d}.mp4", (media_dir / f"clip_{i:02d}.mp4").read_bytes(), "video/mp4"))
              for i in range(1, 6)]
    job = client.get(f"/api/jobs/{client.post('/api/jobs', files=files).json()['job_id']}").json()
    assert job["status"] == "done", job
    vo = job["voiceover"]
    assert vo["status"] == "ok" and vo["provider"] == "macos-say" and vo["script"]
    assert vo["words"] <= vo["word_budget"]
    assert "voice" in job["timings"]
    assert job["voiced_video_url"] and job["music_video_url"]
    voiced = client.get(job["voiced_video_url"])
    music = client.get(job["music_video_url"])
    assert voiced.status_code == 200 and music.status_code == 200 and voiced.content != music.content


def test_real_mode_without_sarvam_key_skips_cleanly(mock_env, media_dir, monkeypatch):
    """No Sarvam key in real mode: the job still finishes, with a warning and no voiced file."""
    from cutback import gemini
    from cutback.config import get_settings
    monkeypatch.setenv("CUTBACK_MOCK", "0")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("SARVAM_API_KEY", "")
    get_settings.cache_clear()
    monkeypatch.setattr(gemini, "available", lambda: False)  # keep Gemini offline in tests

    from cutback.api import app
    client = TestClient(app)
    files = [("refs", ("ref_a.mp4", (media_dir / "ref_a.mp4").read_bytes(), "video/mp4"))]
    files += [("clips", (f"clip_{i:02d}.mp4", (media_dir / f"clip_{i:02d}.mp4").read_bytes(), "video/mp4"))
              for i in range(1, 6)]
    job = client.get(f"/api/jobs/{client.post('/api/jobs', files=files).json()['job_id']}").json()
    assert job["status"] == "done", job
    assert job["voiceover"]["status"] == "skipped"
    assert any("SARVAM_API_KEY is not set" in w for w in job["warnings"])
    assert job["voiced_video_url"] is None and job["video_url"]
