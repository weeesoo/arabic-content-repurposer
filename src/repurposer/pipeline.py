"""The whole run: probe, listen, choose, cut, caption, report."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from repurposer import audio, captions, moments as moments_module, render, report
from repurposer.audio import MediaInfo
from repurposer.config import Settings
from repurposer.moments import Moment
from repurposer.transcript import Transcript, get_transcript


@dataclass
class RunResult:
    media: MediaInfo
    transcript: Transcript
    moments: list[Moment]
    out_dir: Path
    shorts: list[Path] = field(default_factory=list)
    captions: list[Path] = field(default_factory=list)
    thumbs: list[Path] = field(default_factory=list)
    report_path: Path | None = None
    moments_path: Path | None = None
    transcript_path: Path | None = None

    def summary(self) -> str:
        lines = [
            f"source        {self.media.path.name}  {self.media.duration:.0f}s  {self.media.width}x{self.media.height}",
            f"transcript    {self.transcript.mode}",
            f"clips         {len(self.moments)}",
        ]
        for moment in self.moments:
            lines.append(
                f"  short_{moment.index:02d}   {moment.start:6.1f}s -> {moment.end:6.1f}s   "
                f"score {moment.score:.3f}   {', '.join(moment.reasons)}"
            )
        lines.append(f"output        {self.out_dir}")
        if self.report_path:
            lines.append(f"report        {self.report_path}")
        return "\n".join(lines)


def run(
    settings: Settings,
    input_path: Path,
    transcript_path: Path | None = None,
    out_dir: Path | None = None,
    top: int = 3,
    duration: float = 20.0,
    min_gap: float = 6.0,
    frame_ms: int = 200,
    log=print,
) -> RunResult:
    input_path = Path(input_path).expanduser()
    if not input_path.is_file():
        raise FileNotFoundError(f"input video not found: {input_path}")
    out_dir = Path(out_dir or settings.output_dir)
    for sub in ("shorts", "captions", "thumbs"):
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    log(f"probing {input_path.name}")
    media = audio.probe(settings, input_path)
    if media.duration <= 0:
        raise audio.MediaError(f"{input_path.name}: could not read a duration from the file")

    log("measuring loudness")
    curve = audio.normalize_curve(audio.loudness_curve(settings, input_path, frame_ms=frame_ms))

    log("reading the transcript")
    transcript = get_transcript(settings, input_path, media.duration, Path(transcript_path) if transcript_path else None)
    if transcript.mode == "mock":
        log("  mock transcript in use (no API key needed)")

    log(f"picking the top {top} moments")
    chosen = moments_module.select_moments(
        curve,
        transcript.segments,
        media.duration,
        target_duration=duration,
        count=top,
        min_gap=min_gap,
        frame_ms=frame_ms,
    )
    if not chosen:
        raise audio.MediaError(
            "no moments were selected: the video may be shorter than --duration. Try a smaller --duration."
        )

    result = RunResult(media=media, transcript=transcript, moments=chosen, out_dir=out_dir)
    caption_previews: dict[int, list[str]] = {}

    for moment in chosen:
        stem = f"short_{moment.index:02d}"
        log(f"rendering {stem}  {moment.start:.1f}s -> {moment.end:.1f}s")
        segments = transcript.between(moment.start, moment.end)
        events = captions.build_events(
            segments,
            clip_start=moment.start,
            clip_end=moment.end,
            max_chars=settings.caption_max_chars,
        )
        ass_path = captions.write_ass(out_dir / "captions" / f"{stem}.ass", events, settings)
        clip_path = render.render_clip(
            settings,
            source=input_path,
            info=media,
            start=moment.start,
            duration=moment.duration,
            out_path=out_dir / "shorts" / f"{stem}.mp4",
            ass_path=ass_path,
        )
        thumb_path = render.extract_thumbnail(settings, clip_path, out_dir / "thumbs" / f"{stem}.jpg", at=min(1.0, moment.duration / 2))
        result.shorts.append(clip_path)
        result.captions.append(ass_path)
        result.thumbs.append(thumb_path)
        caption_previews[moment.index] = [event.text for event in events]

    meta = {
        "input": str(input_path),
        "duration": round(media.duration, 3),
        "width": media.width,
        "height": media.height,
        "width_out": settings.width,
        "height_out": settings.height,
        "fps": settings.fps,
        "target_duration": duration,
        "min_gap": min_gap,
    }
    result.moments_path = report.write_moments_json(out_dir / "moments.json", chosen, transcript, meta)
    result.report_path = report.write_report(out_dir / "report.md", chosen, transcript, meta, caption_previews)

    # Keep a copy of the transcript that was actually used, so a run is reproducible.
    if transcript.mode == "mock":
        from repurposer import demo

        copied = out_dir / "demo_transcript.json"
        demo.write_script(copied)
        result.transcript_path = copied
    elif transcript_path:
        copied = out_dir / f"transcript{Path(transcript_path).suffix or '.srt'}"
        shutil.copyfile(transcript_path, copied)
        result.transcript_path = copied

    return result
