"""Spoken-punctuation mapping: the word "נקודה" becomes "." etc.

Whisper transcribes spoken punctuation as words; dictation users expect the
mark. Standalone punctuation words are replaced and attached to the previous
word, SuperWhisper-style. Gated by the `spoken_punctuation` config key.

Born from real usage: Yakir dictated "עובד נקודה" expecting "עובד."
"""
import re

# Longest phrases first so "סימן שאלה" wins over a lone "שאלה" ever added.
_TERMS = [
    ("שלוש נקודות", "..."),
    ("סימן שאלה", "?"),
    ("סימן קריאה", "!"),
    ("פסקה חדשה", "\n\n"),
    ("שורה חדשה", "\n"),
    ("נקודתיים", ":"),
    ("נקודה", "."),
    ("פסיק", ","),
]

# " נקודה" as a standalone word, swallowing any punctuation Whisper already
# stuck to it ("נקודה." / "נקודה,") and the following space.
_PATTERNS = [
    (re.compile(rf"\s+{re.escape(term)}(?![א-ת])[.,:!?]*"), mark)
    for term, mark in _TERMS
]

_CLEANUPS = [
    (re.compile(r",\s*([.:!?])"), r"\1"),     # "עובד,." -> "עובד."
    (re.compile(r"([.,:!?])\1+"), r"\1"),     # ".." -> "." (but not "...")
    (re.compile(r"([.,:!?])(?=[א-תA-Za-z0-9])"), r"\1 "),  # mark glued to next word
    (re.compile(r"[ \t]*\n[ \t]*"), "\n"),    # spaces around injected newlines
]


def apply(text: str) -> str:
    """Replace standalone spoken-punctuation words with their marks."""
    if not text:
        return text
    out = text
    for pattern, mark in _PATTERNS:
        out = pattern.sub(mark, out)
    # Only run cleanups if something was actually replaced.
    if out != text:
        # "..." survives the duplicate collapse: protect, collapse, restore.
        out = out.replace("...", "\x00")
        for pattern, repl in _CLEANUPS:
            out = pattern.sub(repl, out)
        out = out.replace("\x00", "...")
    return out.strip()
