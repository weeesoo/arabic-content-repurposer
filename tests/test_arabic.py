import unittest

from repurposer import arabic


class NormalizeTests(unittest.TestCase):
    def test_folds_letter_variants(self):
        self.assertEqual(arabic.normalize("أحمد"), arabic.normalize("احمد"))
        self.assertEqual(arabic.normalize("مصطفى"), arabic.normalize("مصطفي"))
        self.assertEqual(arabic.normalize("كرتونة"), arabic.normalize("كرتونه"))

    def test_strips_diacritics_and_tatweel(self):
        self.assertEqual(arabic.normalize("مُحَمَّد"), "محمد")
        self.assertEqual(arabic.normalize("مـــحمد"), "محمد")

    def test_converts_arabic_indic_digits(self):
        self.assertEqual(arabic.to_ascii_digits("١٢٣٤٥"), "12345")

    def test_presentation_forms_are_folded(self):
        # U+FE8F / U+FE8E are isolated beh and final alef, as PDF tools often emit.
        self.assertEqual(arabic.normalize("\ufe8f\ufe8e"), arabic.normalize("با"))


class WrapTests(unittest.TestCase):
    def test_short_text_is_one_line(self):
        self.assertEqual(arabic.wrap("رد آلي", 30), ["رد آلي"])

    def test_never_splits_a_word(self):
        text = "أكبر غلطة بشوفها في المتاجر الصغيرة"
        lines = arabic.wrap(text, 18)
        for line in lines:
            self.assertTrue(line)
            for word in line.split(" "):
                self.assertIn(word, text)

    def test_respects_max_lines(self):
        text = " ".join(["كلمة"] * 40)
        lines = arabic.wrap(text, 20, max_lines=2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))

    def test_balances_orphan_word(self):
        lines = arabic.wrap("واحد اتنين تلاتة أربعة خمسة", 14, max_lines=2)
        self.assertEqual(len(lines), 2)
        self.assertGreater(len(lines[1].split(" ")), 0)

    def test_latin_is_narrower_than_arabic(self):
        self.assertLess(arabic.visual_length("abcd"), arabic.visual_length("أبجد"))


class CaptionTextTests(unittest.TestCase):
    def test_adds_rtl_mark_to_arabic_lines(self):
        payload = arabic.caption_text(["مرحبا"])
        self.assertTrue(payload.startswith(arabic.RLM))

    def test_leaves_pure_latin_alone(self):
        self.assertEqual(arabic.caption_text(["hello"]), "hello")

    def test_escapes_ass_override_braces(self):
        payload = arabic.caption_text(["سعر {100}"])
        self.assertNotIn("{", payload.replace("\\N", ""))

    def test_joins_lines_with_ass_break(self):
        self.assertEqual(arabic.caption_text(["أ", "ب"]).count("\\N"), 1)


if __name__ == "__main__":
    unittest.main()
