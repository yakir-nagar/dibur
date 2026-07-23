"""Unit tests for spoken-punctuation mapping."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import postprocess


class PostprocessTestCase(unittest.TestCase):
    def test_period_attaches_to_previous_word(self):
        self.assertEqual(postprocess.apply("עובד נקודה"), "עובד.")

    def test_period_mid_sentence(self):
        self.assertEqual(postprocess.apply("שלח את הקובץ נקודה מחר נדבר נקודה"),
                         "שלח את הקובץ. מחר נדבר.")

    def test_comma_and_question(self):
        self.assertEqual(postprocess.apply("אחד פסיק שתיים סימן שאלה"),
                         "אחד, שתיים?")

    def test_swallows_whispers_own_punctuation(self):
        # Whisper often writes "נקודה." — no double mark in the output.
        self.assertEqual(postprocess.apply("עובד נקודה."), "עובד.")
        self.assertEqual(postprocess.apply("עובד, נקודה"), "עובד.")

    def test_new_line(self):
        self.assertEqual(postprocess.apply("שלום שורה חדשה עולם"), "שלום\nעולם")

    def test_ellipsis_survives(self):
        self.assertEqual(postprocess.apply("רגע שלוש נקודות"), "רגע...")

    def test_word_inside_larger_word_untouched(self):
        # "נקודתי" is a real word, not spoken punctuation.
        self.assertEqual(postprocess.apply("זה עניין נקודתי"), "זה עניין נקודתי")

    def test_no_punctuation_words_noop(self):
        self.assertEqual(postprocess.apply("סתם משפט רגיל"), "סתם משפט רגיל")

    def test_empty(self):
        self.assertEqual(postprocess.apply(""), "")


if __name__ == "__main__":
    unittest.main()
