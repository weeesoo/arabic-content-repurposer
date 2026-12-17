"""Transcript loading and the three transcription backends.

- ``file``          read a transcript the user already has (SRT, VTT or JSON)
- ``whisper-api``   send the audio to an OpenAI-compatible /audio/transcriptions endpoint
- ``local-whisper`` run the open-source ``whisper`` CLI on this machine
- ``mock``          no network, no key: use a bundled or supplied script

The mock backend exists so the whole pipeline can be demonstrated end to end
without a paid key. It never pretends to understand new audio: it replays a
timed script, and the report says so.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from repurposer.arabic import collapse_whitespace, strip_diacritics
from repurposer.audio import MediaError, require_binary
from repurposer.config import Settings

_TIMESTAMP = re.compile(r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})")
_TAG = re.compile(r"<[^>]+>")
_BRACKET_CUE = re.compile(r"^\s*[\[(](?:موسيقى|موسيقا|ضحك|تصفيق|music|laughter|applause)[\])]\s*", re.IGNORECASE)


@dataclass
class Segment:
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(self.end - self.start, 0.0)


@dataclass
class Transcript:
    segments: list[Segment] = field(default_factory=list)
    mode: str = "file"
    note: str = ""

    def __len__(self) -> int:
        return len(self.segments)

    def between(self, start: float, end: float) -> list[Segment]:
        """Segments that overlap [start, end), clipped to that window."""
        picked: list[Segment] = []
        for segment in self.segments:
            if segment.end <= start or segment.start >= end:
                continue
            picked.append(
                Segment(
                    start=max(segment.start, start),
                    end=min(segment.end, end),
                    text=segment.text,
                )
            )
        return picked


def _timestamp_seconds(text: str) -> float:
    match = _TIMESTAMP.search(text)
    if not match:
        raise ValueError(f"not a timestamp: {text!r}")
    hours = int(match.group("h"))
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    millis = int(match.group("ms").ljust(3, "0"))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def clean_text(text: str) -> str:
    text = _TAG.sub("", text)
    text = _BRACKET_CUE.sub("", text)
    text = text.replace("\u200f", "").replace("\u200e", "")
    return collapse_whitespace(text)


def parse_cues(payload: str) -> list[Segment]:
    """Parse SRT or WebVTT. Both are blank-line separated cue blocks."""
    segments: list[Segment] = []
    for block in re.split(r"\n\s*\n", payload.replace("\r\n", "\n").replace("\r", "\n")):
        block = block.strip()
        if not block or block.upper().startswith(("WEBVTT", "NOTE")):
            continue
        lines = block.split("\n")
        arrow_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if arrow_index is None:
            continue
        left, _, right = lines[arrow_index].partition("-->")
        try:
            start = _timestamp_seconds(left)
            end = _timestamp_seconds(right)
        except ValueError:
            continue
        body = clean_text(" ".join(lines[arrow_index + 1:]))
        if not body:
            continue
        if segments and segments[-1].end > start:
            start = segments[-1].end
        segments.append(Segment(start=start, end=max(end, start + 0.4), text=body))
    return segments


def parse_json_transcript(payload: str) -> list[Segment]:
    data = json.loads(payload)
    if isinstance(data, dict):
        raw = data.get("segments") or data.get("lines") or data.get("cues") or []
    elif isinstance(data, list):
        raw = data
    else:
        raise ValueError("transcript JSON must be an object with 'segments' or a list of lines")
    segments: list[Segment] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            start = float(item.get("start", 0.0))
            end = float(item.get("end", start + 2.0))
        except (TypeError, ValueError):
            continue
        text = clean_text(str(item.get("text", "")))
        if text:
            segments.append(Segment(start=start, end=max(end, start + 0.4), text=text))
    segments.sort(key=lambda s: s.start)
    return segments


def load_transcript(path: Path) -> list[Segment]:
    payload = path.read_text(encoding="utf-8-sig")
    suffix = path.suffix.lower()
    if suffix == ".json":
        return parse_json_transcript(payload)
    if suffix in (".srt", ".vtt", ".txt"):
        segments = parse_cues(payload)
        if segments:
            return segments
        if suffix == ".txt":
            raise ValueError(f"{path.name}: a .txt transcript has no timings. Use .srt, .vtt or .json.")
        return segments
    raise ValueError(f"{path.name}: unsupported transcript format. Use .srt, .vtt or .json.")


def _multipart(fields: dict[str, str], filename: str, content: bytes) -> tuple[bytes, str]:
    boundary = f"----repurposer{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for key, value in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _extract_audio(settings: Settings, media: Path, destination: Path) -> Path:
    """Whisper endpoints take small files; 16 kHz mono mp3 keeps uploads light."""
    ffmpeg = require_binary(settings.ffmpeg)
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-y",
        "-i", str(media),
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
        str(destination),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        tail = "\n".join((result.stderr or "").strip().splitlines()[-5:])
        raise MediaError(f"could not extract audio for transcription: {tail}")
    return destination


def transcribe_with_api(settings: Settings, media: Path) -> list[Segment]:
    if not settings.openai_api_key:
        raise MediaError("whisper-api mode needs OPENAI_API_KEY. Leave it empty to stay in mock mode.")
    with tempfile.TemporaryDirectory(prefix="repurposer-") as tmp:
        audio = _extract_audio(settings, media, Path(tmp) / "audio.mp3")
        content = audio.read_bytes()
    body, content_type = _multipart(
        {"model": settings.openai_transcribe_model, "language": settings.whisper_language, "response_format": "verbose_json"},
        "audio.mp3",
        content,
    )
    request = urllib.request.Request(
        f"{settings.openai_base_url}/audio/transcriptions",
        data=body,
        headers={"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": content_type},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=900) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return parse_json_transcript(json.dumps(payload))


def transcribe_with_local_whisper(settings: Settings, media: Path) -> list[Segment]:
    binary = require_binary(settings.whisper_bin)
    with tempfile.TemporaryDirectory(prefix="repurposer-") as tmp:
        cmd = [
            binary, str(media),
            "--model", "small",
            "--language", settings.whisper_language,
            "--output_format", "json",
            "--output_dir", tmp,
            "--fp16", "False",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            tail = "\n".join((result.stderr or "").strip().splitlines()[-5:])
            raise MediaError(f"local whisper failed: {tail}")
        produced = sorted(Path(tmp).glob("*.json"))
        if not produced:
            raise MediaError("local whisper produced no JSON transcript")
        return parse_json_transcript(produced[0].read_text(encoding="utf-8"))


def mock_transcript(settings: Settings, media_duration: float) -> tuple[list[Segment], str]:
    """Replay a bundled Egyptian-Arabic script, trimmed to the real duration."""
    from repurposer import demo

    segments = demo.script_segments()
    trimmed = [s for s in segments if s.start < media_duration]
    if trimmed:
        trimmed[-1] = Segment(trimmed[-1].start, min(trimmed[-1].end, media_duration), trimmed[-1].text)
    note = (
        "mock transcript: captions come from the bundled Egyptian-Arabic demo script, "
        "not from the audio. Set OPENAI_API_KEY (or install the whisper CLI) for real transcription."
    )
    return trimmed, note


def get_transcript(settings: Settings, media: Path, duration: float, transcript_path: Path | None) -> Transcript:
    if transcript_path is not None:
        return Transcript(segments=load_transcript(transcript_path), mode="file", note="")
    mode = settings.resolved_transcriber(transcript_supplied=False)
    if mode == "whisper-api":
        return Transcript(segments=transcribe_with_api(settings, media), mode=mode, note="")
    if mode == "local-whisper":
        return Transcript(segments=transcribe_with_local_whisper(settings, media), mode=mode, note="")
    if mode == "file":
        raise MediaError("REPURPOSER_TRANSCRIBER=file needs --transcript with a real file.")
    segments, note = mock_transcript(settings, duration)
    return Transcript(segments=segments, mode="mock", note=note)


def words_per_minute(segments: list[Segment]) -> float:
    words = sum(len(strip_diacritics(s.text).split()) for s in segments)
    minutes = sum(s.duration for s in segments) / 60.0
    return round(words / minutes, 1) if minutes else 0.0
