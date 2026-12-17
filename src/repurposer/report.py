"""The artifacts a client actually looks at: a markdown report and moments.json."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from repurposer.moments import Moment
from repurposer.transcript import Transcript


def _clock(seconds: float) -> str:
    minutes, rest = divmod(max(seconds, 0), 60)
    return f"{int(minutes):d}:{int(rest):02d}"


def write_moments_json(path: Path, moments: list[Moment], transcript: Transcript, meta: dict) -> Path:
    payload = {
        "meta": meta,
        "transcript_mode": transcript.mode,
        "transcript_note": transcript.note,
        "moments": [asdict(moment) for moment in moments],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_report(path: Path, moments: list[Moment], transcript: Transcript, meta: dict, captions: dict[int, list[str]]) -> Path:
    lines: list[str] = []
    lines.append("# Shorts report")
    lines.append("")
    lines.append(f"- Source: `{meta['input']}` ({_clock(meta['duration'])}, {meta['width']}x{meta['height']})")
    lines.append(f"- Vertical output: {meta['width_out']}x{meta['height_out']}, {meta['fps']} fps")
    lines.append(f"- Transcript: {transcript.mode}" + (f" - {transcript.note}" if transcript.note else ""))
    lines.append(f"- Clips produced: {len(moments)}")
    lines.append("")
    lines.append("## Selected moments")
    lines.append("")
    lines.append("| # | Start | Length | Score | Why it was picked |")
    lines.append("|---|-------|--------|-------|-------------------|")
    for moment in moments:
        why = "; ".join(moment.reasons)
        lines.append(
            f"| {moment.index} | {_clock(moment.start)} | {moment.duration:.0f}s | {moment.score:.3f} | {why} |"
        )
    lines.append("")
    lines.append("## Captions")
    for moment in moments:
        lines.append("")
        lines.append(f"### short_{moment.index:02d}")
        preview = captions.get(moment.index, [])
        if not preview:
            lines.append("_No speech in this window._")
        for line in preview[:6]:
            lines.append(f"- {line}")
        if len(preview) > 6:
            lines.append(f"- ... {len(preview) - 6} more caption events")
    lines.append("")
    lines.append("## Files")
    lines.append("")
    for moment in moments:
        lines.append(f"- `shorts/short_{moment.index:02d}.mp4` - `captions/short_{moment.index:02d}.ass` - `thumbs/short_{moment.index:02d}.jpg`")
    lines.append("")
    if transcript.mode == "mock":
        lines.append("> Captions in this run come from the bundled demo script, not from the audio. "
                     "Set `OPENAI_API_KEY` or install the `whisper` CLI for real transcription.")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
