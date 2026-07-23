"""Unit tests for Dibur's learning layer (learning.py)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from learning import LearningStore, isolate_ltr


class LearningTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.store = LearningStore(path=Path(self._tmp.name) / "learning.json")

    def tearDown(self):
        self._tmp.cleanup()

    # ---- refine ----

    def test_refine_whole_words(self):
        self.store.fix("שלום", "צוהריים")
        self.assertEqual(self.store.refine("שלום לך"), "צוהריים לך")
        # A non-prefix leading letter makes a different word — untouched.
        self.assertEqual(self.store.refine("קשלום נשמר"), "קשלום נשמר")

    def test_refine_keeps_hebrew_prefixes(self):
        self.store.fix("טעות", "תיקון")
        self.assertEqual(self.store.refine("וטעות קרתה"), "ותיקון קרתה")
        self.assertEqual(self.store.refine("הטעות גדולה"), "התיקון גדולה")
        self.assertEqual(self.store.refine("שבטעות אמרתי"), "שבתיקון אמרתי")

    def test_refine_explicit_key_beats_prefix_parse(self):
        self.store.fix("בא", "111")
        self.store.fix("בבא", "222")
        self.assertEqual(self.store.refine("בבא"), "222")

    def test_refine_single_pass_no_cascade(self):
        self.store.fix("אבא", "בבא")
        self.store.fix("בבא", "גגא")
        self.assertEqual(self.store.refine("אבא בבא"), "בבא גגא")

    def test_refine_longest_key_first(self):
        self.store.fix("וייס פר", "וויספר")
        self.store.fix("פר", "פרה")
        self.assertEqual(self.store.refine("וייס פר אמר"), "וויספר אמר")

    def test_refine_empty_inputs(self):
        self.assertEqual(self.store.refine(""), "")
        self.assertEqual(self.store.refine("טקסט רגיל"), "טקסט רגיל")

    # ---- vocabulary ----

    def test_fix_trusts_the_corrected_word(self):
        self.store.fix("תאמנל", "thumbnail")
        self.assertIn("thumbnail", self.store.vocabulary())

    def test_trusted_word_not_flagged(self):
        self.store.trust("זזזזז")
        words = [t for t in self.store.annotate("זזזזז") if t["word"]]
        self.assertEqual(len(words), 1)
        self.assertFalse(words[0]["unknown"])

    def test_unfix_and_untrust(self):
        self.store.fix("אבג", "דהו")
        self.store.unfix("אבג")
        self.assertEqual(self.store.fixes(), {})
        self.store.trust("מילה")
        self.store.untrust("מילה")
        self.assertNotIn("מילה", self.store.vocabulary())

    def test_prompt_prioritizes_fix_targets(self):
        for i in range(120):
            self.store.trust("אאא" + "ב" * (i + 1))
        self.store.fix("שגוי", "נכון")
        words = self.store.vocabulary_prompt().split()
        self.assertEqual(words[0], "נכון")
        self.assertLessEqual(len(words), 100)

    def test_persistence_roundtrip(self):
        self.store.fix("אלף", "בית")
        self.store.trust("גימל")
        reopened = LearningStore(path=self.store.path)
        self.assertEqual(reopened.fixes(), {"אלף": "בית"})
        self.assertIn("גימל", reopened.vocabulary())

    def test_legacy_two_file_absorption(self):
        folder = Path(self._tmp.name)
        (folder / "corrections.json").write_text(
            '{"ישן": "חדש"}', encoding="utf-8")
        (folder / "dictionary.json").write_text(
            '["מורשת"]', encoding="utf-8")
        fresh = LearningStore(path=folder / "learning.json")
        self.assertEqual(fresh.fixes(), {"ישן": "חדש"})
        self.assertIn("מורשת", fresh.vocabulary())
        self.assertTrue((folder / "learning.json").exists())

    # ---- annotate / bidi ----

    def test_annotate_covers_input_exactly(self):
        text = "שלום world, מה קורה?"
        tokens = self.store.annotate(text)
        self.assertEqual("".join(t["text"] for t in tokens), text)
        self.assertEqual([t["text"] for t in tokens if t["word"]],
                         ["שלום", "מה", "קורה"])

    def test_isolate_ltr_wraps_latin(self):
        out = isolate_ltr("תריץ render עכשיו")
        self.assertIn("⁦render⁩", out)

    def test_isolate_ltr_noop_cases(self):
        self.assertEqual(isolate_ltr("english only"), "english only")
        once = isolate_ltr("קובץ mp4 חדש")
        self.assertEqual(isolate_ltr(once), once)


if __name__ == "__main__":
    unittest.main()
