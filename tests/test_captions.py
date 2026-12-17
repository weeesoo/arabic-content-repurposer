import unittest

from repurposer.captions import build_ass, build_events, plain_captions
from repurposer.config import Settings
from repurposer.transcript import Segment


class EventTests(unittest.TestCase):
    def test_events_are_relative_to_the_clip(self):
        segments = [Segment(30, 34, "أهلاً بيكم في الحلقة النهارده")]
        events = build_events(segments, clip_start=30, clip_end=50, max_chars=30)
        self.assertTrue(events)
        self.assertGreaterEqual(events[0].start, 0.0)
        self.assertLessEqual(events[-1].end, 20.0)

    def test_long_segment_is_split(self):
        text = "أكبر غلطة بشوفها إن المتجر بيصرف كل الميزانية على الإعلانات وبيسيب الرسائل من غير رد"
        events = build_events([Segment(0, 10, text)], clip_start=0, clip_end=10, max_chars=28)
        self.assertGreater(len(events), 1)

    def test_events_never_overlap(self):
        text = "أول جملة. تاني جملة. تالت جملة. رابع جملة."
        events = build_events([Segment(0, 8, text)], clip_start=0, clip_end=8, max_chars=24)
        for earlier, later in zip(events, events[1:]):
            self.assertLessEqual(earlier.end, later.start + 1e-6)

    def test_segment_outside_clip_is_ignored(self):
        self.assertEqual(build_events([Segment(60, 70, "بعيد")], clip_start=0, clip_end=10, max_chars=30), [])

    def test_lines_are_capped(self):
        text = " ".join(["كلمة"] * 30)
        events = build_events([Segment(0, 10, text)], clip_start=0, clip_end=10, max_chars=20)
        for event in events:
            self.assertLessEqual(len(event.lines), 2)


class AssTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.events = build_events(
            [Segment(0, 4, "أهلاً بيكم في حلقة النهارده عن التسويق")],
            clip_start=0,
            clip_end=10,
            max_chars=30,
        )

    def test_header_is_valid(self):
        payload = build_ass(self.events, self.settings)
        self.assertIn("[Script Info]", payload)
        self.assertIn(f"PlayResX: {self.settings.width}", payload)
        self.assertIn("Style: Short,", payload)
        self.assertIn("[Events]", payload)

    def test_every_event_becomes_a_dialogue_line(self):
        payload = build_ass(self.events, self.settings)
        self.assertEqual(payload.count("Dialogue:"), len(self.events))

    def test_timestamps_are_ordered(self):
        payload = build_ass(self.events, self.settings)
        stamps = [line.split(",")[1] for line in payload.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(stamps, sorted(stamps))

    def test_rtl_mark_is_present(self):
        payload = build_ass(self.events, self.settings)
        self.assertIn("\u200f", payload)

    def test_plain_captions_are_readable(self):
        self.assertIn("[", plain_captions(self.events))


if __name__ == "__main__":
    unittest.main()
