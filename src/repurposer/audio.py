"""ffmpeg/ffprobe wrappers and the loudness curve used to score moments."""

from __future__ import annotations

import array
import json
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from repurposer.config import Settings

try:  # audioop is deprecated in 3.11 and gone in 3.13; it is only a fast path.
    import audioop  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - depends on the Python build
    audioop = None


class MediaError(RuntimeError):
    """Raised when ffmpeg or ffprobe cannot do what we asked."""


@dataclass
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def require_binary(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise MediaError(
            f"{name!r} was not found on PATH. Install ffmpeg (macOS: brew install ffmpeg, "
            "Ubuntu: sudo apt install ffmpeg) or point FFMPEG_BIN / FFPROBE_BIN at it in .env."
        )
    return found


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)
    if result.returncode != 0:
        tail = (result.stderr or "").strip().splitlines()[-6:]
        raise MediaError(f"{cmd[0]} failed ({result.returncode}):\n" + "\n".join(tail))
    return result


def probe(settings: Settings, path: Path) -> MediaInfo:
    cmd = [
        require_binary(settings.ffprobe),
        "-v", "error",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    data = json.loads(_run(cmd).stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = 0.0
    try:
        duration = float(data.get("format", {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    if not duration and video:
        duration = float(video.get("duration") or 0.0)
    fps = 0.0
    if video:
        rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
        try:
            num, den = rate.split("/")
            fps = float(num) / float(den) if float(den) else 0.0
        except (ValueError, ZeroDivisionError):
            fps = 0.0
    return MediaInfo(
        path=path,
        duration=duration,
        width=int(video.get("width") or 0) if video else 0,
        height=int(video.get("height") or 0) if video else 0,
        fps=fps,
        has_audio=audio is not None,
    )


def _rms(chunk: bytes) -> float:
    if audioop is not None:
        return float(audioop.rms(chunk, 2)) / 32768.0
    samples = array.array("h")
    usable = len(chunk) - (len(chunk) % 2)
    samples.frombytes(chunk[:usable])
    if not samples:
        return 0.0
    # Sub-sample: loudness scoring does not need every single sample.
    stride = 2
    total = 0
    count = 0
    for value in samples[::stride]:
        total += value * value
        count += 1
    return math.sqrt(total / max(count, 1)) / 32768.0


def loudness_curve(
    settings: Settings,
    path: Path,
    frame_ms: int = 200,
    sample_rate: int = 8000,
    start: float | None = None,
    end: float | None = None,
) -> list[float]:
    """Decode the audio to mono PCM and return RMS loudness per frame (0..1)."""
    ffmpeg = require_binary(settings.ffmpeg)
    cmd = [ffmpeg, "-v", "error", "-nostdin"]
    if start is not None:
        cmd += ["-ss", f"{max(start, 0):.3f}"]
    cmd += ["-i", str(path)]
    if end is not None and start is not None:
        cmd += ["-t", f"{max(end - start, 0):.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-"]

    frame_bytes = int(sample_rate * frame_ms / 1000) * 2
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert process.stdout is not None
    curve: list[float] = []
    try:
        while True:
            chunk = process.stdout.read(frame_bytes)
            if not chunk:
                break
            if len(chunk) < frame_bytes // 2:
                break
            curve.append(_rms(chunk))
    finally:
        process.stdout.close()
        stderr = process.stderr.read().decode("utf-8", "replace") if process.stderr else ""
        process.stderr.close()
        code = process.wait()
    if code != 0:
        tail = "\n".join(stderr.strip().splitlines()[-6:])
        raise MediaError(f"could not decode audio from {path.name}: {tail}")
    return curve


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def normalize_curve(curve: list[float], ceiling_percentile: float = 0.95) -> list[float]:
    """Scale the curve to 0..1 against a high percentile, not the peak.

    A single cough or door slam should not flatten the whole episode.
    """
    if not curve:
        return []
    ceiling = percentile(curve, ceiling_percentile)
    if ceiling <= 0:
        ceiling = max(curve) or 1.0
    return [min(1.0, value / ceiling) for value in curve]
