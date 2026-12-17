"""Command line entry point.

    python -m repurposer demo
    python -m repurposer repurpose --input episode.mp4 --top 4
    python -m repurposer info --input episode.mp4
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from repurposer import __version__, audio, demo, pipeline
from repurposer.config import Settings


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    if getattr(args, "width", None):
        settings.width = int(args.width)
    if getattr(args, "height", None):
        settings.height = int(args.height)
    if getattr(args, "crf", None):
        settings.crf = int(args.crf)
    if getattr(args, "preset", None):
        settings.preset = args.preset
    if getattr(args, "mock", False):
        settings.transcriber = "mock"
    return settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repurpose",
        description="Turn a long video into vertical shorts with burned-in Arabic captions.",
    )
    parser.add_argument("--version", action="version", version=f"arabic-content-repurposer {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser("demo", help="build a synthetic episode and repurpose it (no keys, no input file)")
    demo_parser.add_argument("--out", default="out", help="output directory (default: out)")
    demo_parser.add_argument("--top", type=int, default=3, help="how many shorts to cut (default: 3)")
    demo_parser.add_argument("--duration", type=float, default=20.0, help="target length per short, seconds (default: 20)")
    demo_parser.add_argument("--quick", action="store_true", help="quarter-length demo, faster render")
    demo_parser.add_argument("--width", type=int, help="output width (default 1080)")
    demo_parser.add_argument("--height", type=int, help="output height (default 1920)")
    demo_parser.add_argument("--crf", type=int, help="x264 quality, lower is better (default 20)")
    demo_parser.add_argument("--preset", help="x264 preset (default veryfast)")

    repurpose_parser = subparsers.add_parser("repurpose", help="cut shorts from your own video")
    repurpose_parser.add_argument("--input", required=True, help="path to the long video")
    repurpose_parser.add_argument("--transcript", help="SRT, VTT or JSON transcript (optional)")
    repurpose_parser.add_argument("--out", default="out", help="output directory (default: out)")
    repurpose_parser.add_argument("--top", type=int, default=3, help="how many shorts to cut (default: 3)")
    repurpose_parser.add_argument("--duration", type=float, default=20.0, help="target length per short, seconds")
    repurpose_parser.add_argument("--min-gap", type=float, default=6.0, help="minimum gap between clips, seconds")
    repurpose_parser.add_argument("--width", type=int, help="output width (default 1080)")
    repurpose_parser.add_argument("--height", type=int, help="output height (default 1920)")
    repurpose_parser.add_argument("--crf", type=int, help="x264 quality, lower is better (default 20)")
    repurpose_parser.add_argument("--preset", help="x264 preset (default veryfast)")
    repurpose_parser.add_argument("--mock", action="store_true", help="force mock transcription")

    info_parser = subparsers.add_parser("info", help="print what ffprobe sees in a file")
    info_parser.add_argument("--input", required=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = _apply_overrides(Settings.from_env(), args)

    try:
        if args.command == "info":
            media = audio.probe(settings, Path(args.input).expanduser())
            print(f"file      {media.path}")
            print(f"duration  {media.duration:.2f}s")
            print(f"video     {media.width}x{media.height} @ {media.fps:.2f} fps")
            print(f"audio     {'yes' if media.has_audio else 'no'}")
            return 0

        if args.command == "demo":
            out_dir = Path(args.out)
            workdir = out_dir / "demo"
            print(f"building the demo episode in {workdir}")
            video = demo.build_demo(settings, workdir, quick=args.quick)
            demo.write_script(out_dir / "demo_transcript.json", scale=0.25 if args.quick else 1.0)
            result = pipeline.run(
                settings,
                input_path=video,
                out_dir=out_dir,
                top=args.top,
                duration=args.duration,
            )
            print()
            print(result.summary())
            print()
            print(f"open {result.out_dir / 'report.md'} for the full write-up")
            return 0

        if args.command == "repurpose":
            result = pipeline.run(
                settings,
                input_path=Path(args.input),
                transcript_path=Path(args.transcript) if args.transcript else None,
                out_dir=Path(args.out),
                top=args.top,
                duration=args.duration,
                min_gap=args.min_gap,
            )
            print()
            print(result.summary())
            return 0
    except (audio.MediaError, FileNotFoundError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
