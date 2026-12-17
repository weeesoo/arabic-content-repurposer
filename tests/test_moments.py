import unittest

from repurposer.moments import count_hooks, score_windows, select_moments
from repurposer.transcript import Segment


def flat_curve(duration, loud_ranges, frame_ms=200, quiet=0.05, loud=0.9):
    frames = int(duration * 1000 / frame_ms)
    curve = []
    for index in range(frames):
        t = index * frame_ms / 1000
        curve.append(loud if any(start <= t < end for start, end in loud_ranges) else quiet)
    return curve


class HookTests(unittest.TestCase):
    def test_counts_known_phrases(self):
        self.assertGreaterEqual(count_hooks("أكبر غلطة في المتاجر الصغيرة"), 2)

    def test_counts_question_and_number(self):
        self.assertGreaterEqual(count_hooks("ليه ٤٠ بس؟"), 2)

    def test_plain_sentence_has_no_hooks(self):
        self.assertEqual(count_hooks("النهارده الجو حلو"), 0)


class ScoringTests(unittest.TestCase):
    def test_loud_window_scores_higher_than_quiet(self):
        curve = flat_curve(60, loud_ranges=[(30, 50)])
        candidates = score_windows(curve, [], 60, target_duration=20, step=5)
        loudest = max(candidates, key=lambda c: c.score)
        self.assertGreaterEqual(loudest.start, 25)
        self.assertLessEqual(loudest.start, 35)

    def test_no_curve_returns_no_candidates(self):
        self.assertEqual(score_windows([], [], 0, 10), [])


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.segments = [
            Segment(0, 20, "مقدمة الحلقة"),
            Segment(20, 40, "أكبر غلطة بشوفها إن المتجر بيسيب الرسائل من غير رد"),
            Segment(40, 60, "الحل إنك تكتب الردود مرة واحدة"),
            Segment(60, 80, "متنساش تشترك في القناة"),
        ]
        self.curve = flat_curve(80, loud_ranges=[(20, 40), (40, 60)])

    def test_returns_requested_count(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=20, count=2, min_gap=5)
        self.assertEqual(len(moments), 2)

    def test_never_overlaps_and_respects_gap(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=20, count=3, min_gap=5)
        for earlier, later in zip(moments, moments[1:]):
            self.assertLessEqual(earlier.end + 5, later.start)

    def test_prefers_the_high_energy_stretch(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=20, count=1, min_gap=5)
        self.assertGreaterEqual(moments[0].start, 18)
        self.assertLessEqual(moments[0].start, 42)

    def test_snaps_to_transcript_boundary(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=21, count=1, min_gap=5)
        boundaries = {segment.start for segment in self.segments}
        self.assertIn(round(moments[0].start, 3), {round(b, 3) for b in boundaries})

    def test_indices_are_sequential_after_sorting(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=15, count=3, min_gap=4)
        self.assertEqual([m.index for m in moments], list(range(1, len(moments) + 1)))

    def test_reports_a_reason_for_every_moment(self):
        moments = select_moments(self.curve, self.segments, 80, target_duration=20, count=2, min_gap=5)
        for moment in moments:
            self.assertTrue(moment.reasons)

    def test_video_shorter_than_target_still_yields_one_short(self):
        moments = select_moments(flat_curve(5, []), self.segments, 5, target_duration=20)
        self.assertEqual(len(moments), 1)
        self.assertAlmostEqual(moments[0].end, 5.0, places=2)

    def test_empty_curve_yields_nothing(self):
        self.assertEqual(select_moments([], self.segments, 0, target_duration=20), [])


if __name__ == "__main__":
    unittest.main()
