"""Settings, read from the environment (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def load_dotenv(path: str | Path = ".env") -> None:
    """Load KEY=VALUE pairs from .env without overriding real environment variables."""
    env_path = Path(path)
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    """Everything the pipeline needs to run."""

    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    crf: int = 20
    preset: str = "veryfast"
    caption_font: str = "Noto Kufi Arabic"
    caption_size: int = 74
    caption_max_chars: int = 30
    caption_margin_v: int = 340
    normalize_audio: bool = True
    output_dir: Path = field(default_factory=lambda: Path("out"))
    transcriber: str = "auto"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_transcribe_model: str = "whisper-1"
    whisper_bin: str = "whisper"
    whisper_language: str = "ar"

    @classmethod
    def from_env(cls, dotenv: str | Path = ".env") -> "Settings":
        load_dotenv(dotenv)
        settings = cls()
        settings.ffmpeg = os.environ.get("FFMPEG_BIN", settings.ffmpeg) or settings.ffmpeg
        settings.ffprobe = os.environ.get("FFPROBE_BIN", settings.ffprobe) or settings.ffprobe
        settings.width = _env_int("SHORTS_WIDTH", settings.width)
        settings.height = _env_int("SHORTS_HEIGHT", settings.height)
        settings.fps = _env_int("SHORTS_FPS", settings.fps)
        settings.crf = _env_int("SHORTS_CRF", settings.crf)
        settings.preset = os.environ.get("SHORTS_PRESET", settings.preset) or settings.preset
        settings.caption_font = os.environ.get("CAPTION_FONT", settings.caption_font) or settings.caption_font
        settings.caption_size = _env_int("CAPTION_SIZE", settings.caption_size)
        settings.caption_max_chars = _env_int("CAPTION_MAX_CHARS", settings.caption_max_chars)
        settings.caption_margin_v = _env_int("CAPTION_MARGIN_V", settings.caption_margin_v)
        settings.normalize_audio = (os.environ.get("NORMALIZE_AUDIO", "1") or "1") not in ("0", "false", "no")
        output_dir = os.environ.get("OUTPUT_DIR", "").strip()
        if output_dir:
            settings.output_dir = Path(output_dir)
        settings.transcriber = (os.environ.get("REPURPOSER_TRANSCRIBER", "auto") or "auto").strip().lower()
        settings.openai_api_key = (os.environ.get("OPENAI_API_KEY", "") or "").strip()
        settings.openai_base_url = (os.environ.get("OPENAI_BASE_URL", settings.openai_base_url) or "").strip().rstrip("/")
        settings.openai_transcribe_model = os.environ.get("OPENAI_TRANSCRIBE_MODEL", settings.openai_transcribe_model)
        settings.whisper_bin = os.environ.get("WHISPER_BIN", settings.whisper_bin) or settings.whisper_bin
        settings.whisper_language = os.environ.get("WHISPER_LANGUAGE", settings.whisper_language) or settings.whisper_language
        return settings

    def resolved_transcriber(self, transcript_supplied: bool) -> str:
        """Decide which transcriber to use.

        A transcript the caller supplied always wins, so the demo and the tests
        never need a key. Otherwise: an explicit setting wins, then a real key,
        then a local whisper binary, and finally mock mode.
        """
        if transcript_supplied:
            return "file"
        choice = self.transcriber
        if choice in ("file", "whisper-api", "local-whisper", "mock"):
            return choice
        if self.openai_api_key:
            return "whisper-api"
        import shutil

        if shutil.which(self.whisper_bin):
            return "local-whisper"
        return "mock"
