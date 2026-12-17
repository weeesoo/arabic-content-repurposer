"""Cut, crop, caption and encode one vertical short with ffmpeg."""

from __future__ import annotations

import subprocess
from pathlib import Path

from repurposer.audio import MediaError, MediaInfo, require_binary
from repurposer.config import Settings


def video_graph(settings: Settings, ass_name: str, has_audio: bool) -> str:
    """Blurred background behind a fit-width foreground, captions burned in.

    A 16:9 source cropped to 9:16 would cut off the speaker, so the source is
    fitted to the full width and the empty space is filled with a blurred,
    darkened copy of the same frame. This is what the platform-native shorts
    look like.
    """
    width, height = settings.width, settings.height
    parts = [
        "[0:v]split=2[bg][fg]",
        (
            f"[bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},gblur=sigma=28,eq=brightness=-0.07:saturation=0.85[bgz]"
        ),
        f"[fg]scale={width}:-2:force_original_aspect_ratio=decrease[fgs]",
        "[bgz][fgs]overlay=(W-w)/2:(H-h)/2:format=auto[v0]",
        f"[v0]ass={ass_name}[v]",
    ]
    if has_audio and settings.normalize_audio:
        parts.append("[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    return ";".join(parts)


def render_clip(
    settings: Settings,
    source: Path,
    info: MediaInfo,
    start: float,
    duration: float,
    out_path: Path,
    ass_path: Path,
) -> Path:
    ffmpeg = require_binary(settings.ffmpeg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    graph = video_graph(settings, ass_path.name, info.has_audio)
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-y",
        "-ss", f"{start:.3f}",
        "-t", f"{duration:.3f}",
        "-i", str(source.resolve()),
        "-filter_complex", graph,
        "-map", "[v]",
    ]
    if info.has_audio:
        cmd += ["-map", "[a]" if settings.normalize_audio else "0:a:0"]
    cmd += [
        "-c:v", "libx264",
        "-preset", settings.preset,
        "-crf", str(settings.crf),
        "-pix_fmt", "yuv420p",
        "-r", str(settings.fps),
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(out_path.resolve()),
    ]
    # Run inside the caption directory so the ass filter can take a plain filename
    # (an absolute path would need colon and quote escaping inside the filter graph).
    result = subprocess.run(cmd, cwd=str(ass_path.parent), capture_output=True, text=True)
    if result.returncode != 0:
        tail = "\n".join((result.stderr or "").strip().splitlines()[-8:])
        raise MediaError(f"ffmpeg could not render {out_path.name}:\n{tail}")
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise MediaError(f"ffmpeg reported success but {out_path.name} is empty")
    return out_path


def extract_thumbnail(settings: Settings, clip: Path, out_path: Path, at: float = 1.0) -> Path:
    ffmpeg = require_binary(settings.ffmpeg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-y",
        "-ss", f"{at:.2f}",
        "-i", str(clip.resolve()),
        "-frames:v", "1",
        "-q:v", "2",
        str(out_path.resolve()),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return out_path if out_path.exists() else out_path
    return out_path
