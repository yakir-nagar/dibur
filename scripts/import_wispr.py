"""One-time import of Wispr Flow data into Dibur's learning layer.

Reads a COPY of Wispr Flow's flow.sqlite and merges:
  1. Dictionary rows            -> learning.json (fixes + vocabulary)
  2. Manual-edit diffs          -> conservative correction pairs
     (only single-word substitutions in same-length texts)
  3. Frequent out-of-lexicon words -> approved vocabulary (biases Whisper)
  4. History transcripts        -> Dibur history.db (FTS-searchable)

Privacy: prints ONLY counts and statistics — never transcript content.
Existing learning files are backed up next to themselves (.bak-wispr).

Usage:
    .venv/bin/python scripts/import_wispr.py /path/to/copied/flow.sqlite
"""
import re
import shutil
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import history
from learning import store as learning_store

HEB_WORD = re.compile(r"[א-ת]{2,}")
MIN_VOCAB_FREQ = 3      # a word must repeat this often to be auto-approved
MAX_VOCAB_IMPORT = 150  # keep the bias prompt sane
MAX_DIFF_POSITIONS = 1  # only single-word substitutions count as corrections


def _backup(path: Path):
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak-wispr"))


def _clean(s):
    return (s or "").strip()


def _word_diff_pairs(before: str, after: str):
    """Yield (wrong, right) for texts differing in exactly one word position."""
    bw, aw = before.split(), after.split()
    if len(bw) != len(aw) or not bw:
        return
    diffs = [(b, a) for b, a in zip(bw, aw) if b != a]
    if len(diffs) != MAX_DIFF_POSITIONS:
        return
    b, a = diffs[0]
    # Hebrew-only, real words, no punctuation-only differences.
    b_core, a_core = re.sub(r"[^א-ת]", "", b), re.sub(r"[^א-ת]", "", a)
    if (len(b_core) >= 2 and len(a_core) >= 2 and b_core != a_core
            and HEB_WORD.fullmatch(b_core) and HEB_WORD.fullmatch(a_core)):
        yield b_core, a_core


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    src = Path(sys.argv[1])
    if not src.exists():
        print(f"not found: {src}")
        return 1

    _backup(learning_store.path)
    _backup(history.DB_PATH)

    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    stats = Counter()

    # ---- 1. explicit dictionary ----
    for phrase, replacement, deleted in con.execute(
            "SELECT phrase, replacement, isDeleted FROM Dictionary"):
        if deleted:
            continue
        phrase, replacement = _clean(phrase), _clean(replacement)
        if phrase and replacement and phrase != replacement:
            learning_store.fix(phrase, replacement)
            stats["dict_corrections"] += 1
        elif phrase:
            learning_store.trust(phrase)
            stats["dict_words"] += 1

    # ---- 2. manual-edit diffs -> correction pairs ----
    pair_counts = Counter()
    for formatted, edited in con.execute(
            "SELECT formattedText, editedText FROM History "
            "WHERE editedText IS NOT NULL AND editedText != '' "
            "AND editedText != formattedText"):
        stats["edited_entries"] += 1
        for wrong, right in _word_diff_pairs(_clean(formatted), _clean(edited)):
            pair_counts[(wrong, right)] += 1
    for (wrong, right), n in pair_counts.items():
        learning_store.fix(wrong, right)
        stats["mined_corrections"] += 1

    # ---- 3. frequent out-of-lexicon vocabulary ----
    word_freq = Counter()
    rows = con.execute(
        "SELECT COALESCE(NULLIF(editedText,''), formattedText, asrText) "
        "FROM History").fetchall()
    for (text,) in rows:
        for w in HEB_WORD.findall(_clean(text)):
            word_freq[w] += 1
    approved_now = 0
    already_known = set(learning_store.vocabulary())
    for w, n in word_freq.most_common():
        if approved_now >= MAX_VOCAB_IMPORT:
            break
        if n < MIN_VOCAB_FREQ or w in already_known:
            continue
        from learning import _lexicon_has
        if not _lexicon_has(w):  # unknown to wordfreq = his special vocab
            learning_store.trust(w)
            approved_now += 1
    stats["vocab_approved"] = approved_now
    stats["distinct_words"] = len(word_freq)
    stats["total_word_tokens"] = sum(word_freq.values())

    # ---- 4. history import ----
    imported = 0
    for text, ts in con.execute(
            "SELECT COALESCE(NULLIF(editedText,''), formattedText, asrText), "
            "timestamp FROM History ORDER BY timestamp ASC"):
        text = _clean(text)
        if not text:
            continue
        history.add(text)
        imported += 1
    stats["history_imported"] = imported

    con.close()
    print("Import done. Stats (no content shown):")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")
    print(f"\nBackups: *.bak-wispr next to the originals "
          f"({learning_store.path.parent})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
