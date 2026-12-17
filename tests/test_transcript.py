import json
import tempfile
import unittest
from pathlib import Path

from repurposer.transcript import (
    Segment,
    Transcript,
    clean_text,
    load_transcript,
    parse_cues,
    parse_json_transcript,
)

SRT = """1
00:00:00,000 --> 00:00:03,500
أهلاً بيكم في حلقة النهارده.

2
00:00:03,500 --> 00:00:08,000
إحنا هنتكلم عن التسويق
للمتاجر الصغيرة.
"""

VTT = """WEBVTT

00:00:01.000 --> 00:00:04.000
<i>أول جملة</i>

00:00:04.000 --> 00:00:06.000
تاني جملة
"""


class CueParsingTests(unittest.TestCase):
    def test_parses_srt(self):
        segments = parse_cues(SRT)
        self.assertEqual(len(segments), 2)
        self.assertAlmostEqual(segments[0].start, 0.0)
        self.assertAlmostEqual(segments[0].end, 3.5)
        self.assertIn("حلقة", segments[0].text)

    def test_joins_multiline_cue(self):
        segments = parse_cues(SRT)
        self.assertEqual(segments[1].text, "إحنا هنتكلم عن التسويق للمتاجر الصغيرة.")

    def test_parses_vtt_and_strips_tags(self):
        segments = parse_cues(VTT)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0].text, "أول جملة")

    def test_removes_sound_cues(self):
        self.assertEqual(clean_text("[موسيقى] كلام"), "كلام")

    def test_empty_payload(self):
        self.assertEqual(parse_cues(""), [])


class JsonParsingTests(unittest.TestCase):
    def test_reads_whisper_shape(self):
        payload = json.dumps({"segments": [{"start": 1.0, "end": 2.5, "text": "كلام"}]})
        segments = parse_json_transcript(payload)
        self.assertEqual(len(segments), 1)
        self.assertAlmostEqual(segments[0].duration, 1.5)

    def test_reads_plain_list(self):
        segments = parse_json_transcript(json.dumps([{"start": 0, "end": 2, "text": "أ"}]))
        self.assertEqual(segments[0].text, "أ")

    def test_rejects_unknown_shape(self):
        with self.assertRaises(ValueError):
            parse_json_transcript(json.dumps("nope"))


class LoadAndWindowTests(unittest.TestCase):
    def test_load_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.srt"
            path.write_text(SRT, encoding="utf-8")
            self.assertEqual(len(load_transcript(path)), 2)

    def test_txt_without_timings_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.txt"
            path.write_text("كلام", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_transcript(path)

    def test_between_clips_to_window(self):
        transcript = Transcript(segments=[Segment(0, 10, "أ"), Segment(10, 20, "ب")])
        clipped = transcript.between(5, 12)
        self.assertEqual(len(clipped), 2)
        self.assertAlmostEqual(clipped[0].start, 5)
        self.assertAlmostEqual(clipped[1].end, 12)


if __name__ == "__main__":
    unittest.main()
