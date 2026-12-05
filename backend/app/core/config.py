"""Settings. Read from environment variables prefixed CLIPPER_ and from config/settings.yaml.

Defaults are the values approved in docs/decisions/0001-week0-settings.md.
"""
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLIPPER_", extra="ignore")

    data_dir: Path = REPO_ROOT / "data"
    # Explicit tool paths: PATH is not trusted (a minimal FFmpeg can shadow the full build). Set the real location
    # with CLIPPER_FFMPEG_PATH / CLIPPER_FFPROBE_PATH or config/settings.yaml; /api/v1/system/status reports a miss.
    ffmpeg_path: Path = Path(r"C:\ffmpeg\bin\ffmpeg.exe")
    ffprobe_path: Path = Path(r"C:\ffmpeg\bin\ffprobe.exe")

    whisper_model: str = "large-v3-turbo"
    whisper_compute: str = "int8_float16"
    whisper_device: str = "cuda"
    whisper_beam_size: int = 5
    low_prob_threshold: float = 0.5

    # Free RAM required before a heavy step starts (decision 0001, revised 2026-11-29).
    min_free_ram_gb: float = 5.0             # default for heavy steps, sized for renders (Remotion ~3.9 GB)
    transcribe_min_free_ram_gb: float = 3.0  # Whisper large-v3-turbo measured ~1.6 GB
    ffmpeg_render_min_free_ram_gb: float = 1.5  # x264 1080x1920 measured < 1 GB (Week 0); 5 GB stays for Remotion
    transcribe_chunk_minutes: float = 10.0   # long sources are transcribed in pieces, checkpointed, RAM re-checked
    transcribe_pause_below_free_gb: float = 1.0  # between chunks (model loaded): pause and unload if free RAM drops below
    low_cpu_priority: bool = True            # run jobs at below-normal CPU priority
    proxy_height: int = 720

    host: str = "127.0.0.1"
    port: int = 8765

    @property
    def db_path(self) -> Path:
        return self.data_dir / "clipper.db"


def _yaml_overrides() -> dict:
    p = REPO_ROOT / "config" / "settings.yaml"
    if p.is_file():
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings(**_yaml_overrides())
    return _settings


def set_settings(settings: Settings) -> None:
    """Replace the active settings (tests, CLI)."""
    global _settings
    _settings = settings
