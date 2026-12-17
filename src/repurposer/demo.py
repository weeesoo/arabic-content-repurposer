"""Build a synthetic long video so the pipeline can be shown with no input file.

The demo is a 90-second "episode" of seven scenes. Each scene has a different
colour and a different audio level, so the moment detector has a real signal
to work with and the cuts are visible when you play the result.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from repurposer.audio import MediaError, require_binary
from repurposer.config import Settings
from repurposer.transcript import Segment

# (duration, Arabic text, audio volume, scene colour, tone frequency)
SCENES: list[tuple[float, str, float, str, int]] = [
    (13.0, "أهلاً بيكم في حلقة النهارده، إحنا هنتكلم عن التسويق للمتاجر الصغيرة في مصر.", 0.10, "0x14213d", 196),
    (16.0, "أكبر غلطة بشوفها إن المتجر بيصرف كل الميزانية على الإعلانات وبيسيب الرسائل من غير رد.", 0.85, "0x1b3a5c", 262),
    (14.0, "يعني لو جالك ١٠٠ رسالة في اليوم وردّيت على ٤٠ بس، يبقى إنت خسرت ٦٠ عميل كل يوم.", 0.90, "0x2d1b3d", 294),
    (15.0, "جربنا حاجة بسيطة: رد آلي في أول ٣٠ ثانية. النتيجة كانت زيادة ٢٧٪ في الطلبات المقفولة.", 0.88, "0x3d1b2a", 330),
    (12.0, "طيب إيه اللي بيوقف الناس؟ الخوف إن الرد يطلع بارد أو غلط، فيخلي العميل يمشي.", 0.12, "0x1b3d33", 220),
    (12.0, "الحل إنك تكتب الردود مرة واحدة، وتخلي النظام يبعتها بلهجتك إنت، مش بلهجة روبوت.", 0.80, "0x3d3a1b", 277),
    (8.0, "متنساش تشترك في القناة، وكل اللينكات تحت في الوصف.", 0.10, "0x1b1b1b", 175),
]


def script_segments(scale: float = 1.0) -> list[Segment]:
    """The demo transcript with timings that match the demo video."""
    segments: list[Segment] = []
    cursor = 0.0
    for duration, text, _volume, _colour, _frequency in SCENES:
        length = duration * scale
        segments.append(Segment(start=round(cursor, 3), end=round(cursor + length, 3), text=text))
        cursor += length
    return segments


def write_script(path: Path, scale: float = 1.0) -> Path:
    payload = {
        "language": "ar-EG",
        "note": "Demo transcript. Timings match the synthetic demo video built by repurposer.demo.",
        "segments": [
            {"start": segment.start, "end": segment.end, "text": segment.text}
            for segment in script_segments(scale)
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_demo(settings: Settings, workdir: Path, quick: bool = False) -> Path:
    """Render the synthetic episode and return its path."""
    ffmpeg = require_binary(settings.ffmpeg)
    workdir.mkdir(parents=True, exist_ok=True)
    scale = 0.25 if quick else 1.0
    width, height = (640, 360) if quick else (1280, 720)
    preset = "ultrafast" if quick else "veryfast"
    parts: list[Path] = []
    for index, (duration, _text, volume, colour, frequency) in enumerate(SCENES, start=1):
        length = round(duration * scale, 3)
        part = workdir / f"scene_{index:02d}.mp4"
        cmd = [
            ffmpeg, "-v", "error", "-nostdin", "-y",
            "-f", "lavfi", "-i", f"color=c={colour}:s={width}x{height}:r=30:d={length}",
            "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=44100:duration={length}",
            "-filter_complex", f"[1:a]volume={volume},afade=t=in:st=0:d=0.3[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "libx264", "-preset", preset, "-crf", "30",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-ar", "44100",
            "-t", f"{length:.3f}",
            str(part),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            tail = "\n".join((result.stderr or "").strip().splitlines()[-6:])
            raise MediaError(f"could not build demo scene {index}:\n{tail}")
        parts.append(part)

    listing = workdir / "scenes.txt"
    listing.write_text("".join(f"file '{part.name}'\n" for part in parts), encoding="utf-8")
    demo_path = workdir / "demo_episode.mp4"
    # Use names relative to cwd; passing workdir-prefixed paths here repeats
    # the relative output path when the CLI uses its default `out` folder.
    cmd = [
        ffmpeg, "-v", "error", "-nostdin", "-y",
        "-f", "concat", "-safe", "0", "-i", listing.name,
        "-c", "copy", demo_path.name,
    ]
    result = subprocess.run(cmd, cwd=str(workdir), capture_output=True, text=True)
    if result.returncode != 0:
        tail = "\n".join((result.stderr or "").strip().splitlines()[-6:])
        raise MediaError(f"could not concatenate the demo scenes:\n{tail}")
    for part in parts:
        part.unlink(missing_ok=True)
    listing.unlink(missing_ok=True)
    return demo_path
