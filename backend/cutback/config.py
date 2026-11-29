"""Typed settings loaded from .env.local (then .env) at the project root."""

from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "samples"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ROOT / ".env.local"),  # later file wins
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API key + models
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_planner_model: str = ""
    gemini_fallback_model: str = ""
    gemini_max_retries: int = 1
    gemini_timeout_sec: float = 120

    # Voiceover (step 5): Gemini writes the script, Sarvam speaks it
    sarvam_api_key: str = ""
    sarvam_model: str = "bulbul:v4-flash"
    sarvam_speaker: str = "simran_en_customer"
    sarvam_timeout_sec: float = 60
    voiceover_language: str = "en-IN"
    voiceover_wps: float = 2.4
    mock_tts_voice: str = "Aman"

    # Runtime
    cutback_mock: bool = False
    jobs_dir: Path = Path("./assets/projects")  # one folder per upload
    music_dir: Path = Path("./assets/music")
    demo_job_id: str = "demo"
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # Upload limits
    min_refs: int = 1
    max_refs: int = 3
    min_clips: int = 5
    max_clips: int = 10
    max_upload_mb: int = 200

    # Analysis tuning
    scene_threshold: float = 27.0
    beat_tolerance_ms: int = 80
    gemini_inline_max_mb: int = 20
    proxy_height: int = 640

    # Render
    render_width: int = 720
    render_height: int = 1280
    render_fps: int = 30
    target_min_sec: float = 12
    target_max_sec: float = 30
    caption_font: str = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

    @property
    def planner_model(self) -> str:
        return self.gemini_planner_model or self.gemini_model

    def abs(self, p: Path) -> Path:
        return p if p.is_absolute() else (ROOT / p).resolve()

    @property
    def jobs_path(self) -> Path:
        return self.abs(self.jobs_dir)

    @property
    def music_path(self) -> Path:
        return self.abs(self.music_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ffmpeg_available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
