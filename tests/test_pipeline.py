import shutil
import tempfile
import unittest
from pathlib import Path

from repurposer import audio, demo, pipeline
from repurposer.config import Settings

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg and ffprobe are required for the end-to-end test")
class EndToEndTests(unittest.TestCase):
    """The claim in the README: one command, no keys, real files out."""

    def _settings(self) -> Settings:
        settings = Settings()
        settings.ffmpeg = FFMPEG or "ffmpeg"
        settings.ffprobe = FFPROBE or "ffprobe"
        settings.width, settings.height = 360, 640
        settings.preset = "ultrafast"
        settings.crf = 32
        settings.transcriber = "mock"
        return settings

    def test_mock_mode_produces_a_vertical_short_with_arabic_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = self._settings()
            out_dir = Path(tmp) / "out"
            video = demo.build_demo(settings, Path(tmp) / "demo", quick=True)
            result = pipeline.run(
                settings,
                input_path=video,
                out_dir=out_dir,
                top=1,
                duration=4,
                min_gap=2,
                log=lambda *_args, **_kwargs: None,
            )
            self.assertEqual(len(result.shorts), 1)
            self.assertTrue(result.shorts[0].is_file())
            self.assertGreater(result.shorts[0].stat().st_size, 1000)

            info = audio.probe(settings, result.shorts[0])
            self.assertEqual((info.width, info.height), (360, 640))

            ass = (out_dir / "captions" / "short_01.ass").read_text(encoding="utf-8")
            self.assertIn("Dialogue:", ass)
            self.assertTrue(any("\u0600" <= char <= "\u06ff" for char in ass))

            self.assertTrue((out_dir / "report.md").is_file())
            self.assertTrue((out_dir / "moments.json").is_file())
            self.assertEqual(result.transcript.mode, "mock")


if __name__ == "__main__":
    unittest.main()
