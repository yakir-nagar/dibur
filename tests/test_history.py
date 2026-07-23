"""Unit tests for the id-based SQLite+FTS5 history store."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import history


class HistoryTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = (history.DB_DIR, history.DB_PATH)
        history.DB_DIR = Path(self._tmp.name)
        history.DB_PATH = history.DB_DIR / "history.db"

    def tearDown(self):
        history.DB_DIR, history.DB_PATH = self._orig
        self._tmp.cleanup()

    def test_add_assigns_unique_ids_newest_first(self):
        history.add("ראשון")
        history.add("שני")
        entries = history.load()
        self.assertEqual([e["text"] for e in entries], ["שני", "ראשון"])
        self.assertNotEqual(entries[0]["id"], entries[1]["id"])

    def test_update_by_id_survives_new_entries(self):
        history.add("ישן")
        target_id = history.load()[0]["id"]
        history.add("חדש")  # shifts positions — id must still hit the old entry
        history.update(target_id, "ישן-מתוקן")
        texts = {e["id"]: e["text"] for e in history.load()}
        self.assertEqual(texts[target_id], "ישן-מתוקן")

    def test_delete_by_id(self):
        history.add("להשאיר")
        history.add("למחוק")
        doomed = history.load()[0]["id"]
        history.delete(doomed)
        entries = history.load()
        self.assertEqual([e["text"] for e in entries], ["להשאיר"])

    def test_fts_search(self):
        history.add("המשפט מדבר על רווחיות ובהירות")
        history.add("something in English entirely")
        self.assertEqual(len(history.search("רווחיות")), 1)
        self.assertEqual(len(history.search("רווח")), 1)   # prefix match
        self.assertEqual(len(history.search("English")), 1)
        self.assertEqual(len(history.search("")), 2)        # empty -> all

    def test_fts_follows_update_and_delete(self):
        history.add("טקסט מקורי")
        eid = history.load()[0]["id"]
        history.update(eid, "טקסט מעודכן")
        self.assertEqual(len(history.search("מעודכן")), 1)
        self.assertEqual(len(history.search("מקורי")), 0)
        history.delete(eid)
        self.assertEqual(len(history.search("מעודכן")), 0)

    def test_fts_syntax_chars_are_safe(self):
        history.add("סתם משפט")
        # FTS5 operators in user input must not raise.
        for q in ('AND OR NOT', 'NEAR("x")', '*', '"'):
            history.search(q)

    def test_cap(self):
        history.MAX_ENTRIES, orig = 30, history.MAX_ENTRIES
        try:
            for i in range(40):
                history.add(f"רשומה {i}")
            self.assertEqual(len(history.load()), 30)
        finally:
            history.MAX_ENTRIES = orig


if __name__ == "__main__":
    unittest.main()
