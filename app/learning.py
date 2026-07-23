"""Dibur's self-improving vocabulary layer.

The user fixes a mis-heard word once; from then on:
  * fix(wrong, right)  — the pair is stored and auto-applied to every future
    transcription, including forms with 1-2 attached Hebrew prefixes
    (ו/ה/ב/כ/ל/מ/ש): with {טעות: תיקון}, "וטעות" comes out "ותיקון".
  * trust(word)        — the word joins the personal vocabulary: it is never
    flagged again and it biases Whisper via vocabulary_prompt().
  * annotate(text)     — tokenizes a transcript for the UI; Hebrew words that
    are neither trusted nor in the offline wordfreq lexicon are marked
    suspect (rendered red and clickable).

State is one JSON document, learning.json:
    {"version": 1, "fixes": {wrong: right}, "vocabulary": [word, ...]}
Legacy two-file data (corrections.json + dictionary.json) is absorbed on
first load. If wordfreq is missing, suspect-detection quietly turns off.
"""
import json
import logging
import re
import threading
from functools import lru_cache

import config

log = logging.getLogger("learning")

_HEB = "א-ת"
_HEB_RUN = re.compile(f"[{_HEB}]+")
_NIQQUD = re.compile("[֑-ׇ]")
_PREFIX_LETTERS = "ובכלמהש"  # single-letter attachable prefixes
_LTR_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9'&./_-]*")
_ISOLATE_OPEN, _ISOLATE_CLOSE = "⁦", "⁩"  # LRI / PDI
_PROMPT_BUDGET = 100  # max words fed back to Whisper as bias


def _strip_niqqud(word: str) -> str:
    return _NIQQUD.sub("", word or "").strip()


@lru_cache(maxsize=50_000)
def _lexicon_has(word: str) -> bool:
    """Offline Hebrew lexicon lookup (wordfreq), trying prefix-stripped forms.
    Returns True when wordfreq is unavailable so nothing gets flagged."""
    try:
        from wordfreq import zipf_frequency
    except Exception:
        return True
    candidates = [word]
    if len(word) > 2 and word[0] in _PREFIX_LETTERS:
        candidates.append(word[1:])
        if len(word) > 3 and word[1] in _PREFIX_LETTERS:
            candidates.append(word[2:])
    return any(zipf_frequency(c, "he") > 0 for c in candidates)


class LearningStore:
    """Owns learning.json. All mutating methods persist immediately; reads
    serve from memory (the file is small and this process is the only writer)."""

    def __init__(self, path=None):
        self.path = path or (config.data_dir() / "learning.json")
        self._lock = threading.Lock()
        self._fixes = {}
        self._vocab = []
        self._loaded = False

    # ---- persistence ----

    def _ensure_loaded(self):
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            try:
                doc = json.loads(self.path.read_text(encoding="utf-8"))
                self._fixes = dict(doc.get("fixes", {}))
                self._vocab = [w for w in doc.get("vocabulary", [])
                               if isinstance(w, str)]
            except FileNotFoundError:
                self._absorb_legacy_files()
            except (json.JSONDecodeError, OSError) as e:
                log.warning("learning.json unreadable (%s) — starting fresh.", e)
            self._loaded = True

    def _absorb_legacy_files(self):
        """Import the old two-file format (corrections.json + dictionary.json)
        found in the data dir, then persist as learning.json."""
        folder = self.path.parent
        try:
            self._fixes = dict(json.loads(
                (folder / "corrections.json").read_text(encoding="utf-8")))
        except Exception:
            self._fixes = {}
        try:
            self._vocab = [w for w in json.loads(
                (folder / "dictionary.json").read_text(encoding="utf-8"))
                if isinstance(w, str)]
        except Exception:
            self._vocab = []
        if self._fixes or self._vocab:
            log.info("Absorbed legacy learning data: %d fixes, %d words.",
                     len(self._fixes), len(self._vocab))
            self._persist()

    def _persist(self):
        doc = {"version": 1, "fixes": self._fixes, "vocabulary": self._vocab}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            log.error("Could not write learning.json: %s", e)

    # ---- learning API ----

    def fix(self, wrong: str, right: str):
        """Remember wrong->right; the corrected form joins the vocabulary."""
        wrong, right = _strip_niqqud(wrong), _strip_niqqud(right)
        if not wrong or not right or wrong == right:
            return
        self._ensure_loaded()
        with self._lock:
            self._fixes[wrong] = right
            if right not in self._vocab:
                self._vocab.append(right)
            self._persist()

    def unfix(self, wrong: str):
        self._ensure_loaded()
        with self._lock:
            if self._fixes.pop(wrong, None) is not None:
                self._persist()

    def trust(self, word: str):
        """Add a word to the personal vocabulary (never flagged, biases ASR)."""
        word = _strip_niqqud(word)
        if not word:
            return
        self._ensure_loaded()
        with self._lock:
            if word not in self._vocab:
                self._vocab.append(word)
                self._persist()

    def untrust(self, word: str):
        self._ensure_loaded()
        with self._lock:
            if word in self._vocab:
                self._vocab.remove(word)
                self._persist()

    def fixes(self) -> dict:
        self._ensure_loaded()
        return dict(self._fixes)

    def vocabulary(self) -> list:
        self._ensure_loaded()
        return list(self._vocab)

    # ---- transcription pipeline ----

    def refine(self, text: str) -> str:
        """Run the learned fixes over a transcription.

        A fix matches its word standing alone or carrying 1-2 attached Hebrew
        prefixes, which are kept in the output. One combined regex pass, longer
        keys first, so replacements never cascade into each other. The lazy
        prefix group makes an explicit longer key win over prefix+shorter-key
        for the same span.
        """
        self._ensure_loaded()
        if not text or not self._fixes:
            return text
        keys = sorted(self._fixes, key=len, reverse=True)
        body = "|".join(re.escape(k) for k in keys)
        rx = re.compile(
            f"(?<![{_HEB}])([{_PREFIX_LETTERS}]{{0,2}}?)({body})(?![{_HEB}])")
        return rx.sub(lambda m: m.group(1) + self._fixes[m.group(2)], text)

    def annotate(self, text: str) -> list:
        """Break a transcript into UI tokens.

        Returns [{"text": str, "word": bool, "unknown": bool}, ...] covering the
        input exactly. Hebrew runs are words; a word is unknown when it is not
        trusted, not a fix target, and absent from the lexicon.
        """
        self._ensure_loaded()
        known = set(self._vocab) | set(self._fixes.values())
        out, cursor = [], 0
        for m in _HEB_RUN.finditer(text or ""):
            if m.start() > cursor:
                out.append({"text": text[cursor:m.start()],
                            "word": False, "unknown": False})
            word = m.group()
            bare = _strip_niqqud(word)
            suspicious = (len(bare) >= 2 and bare not in known
                          and not _lexicon_has(bare))
            out.append({"text": word, "word": True, "unknown": suspicious})
            cursor = m.end()
        if cursor < len(text or ""):
            out.append({"text": text[cursor:], "word": False, "unknown": False})
        return out

    def vocabulary_prompt(self) -> str:
        """Bias vocabulary for Whisper's prompt: every fix target first (the
        highest-signal words), then the most recent trusted words, capped."""
        self._ensure_loaded()
        prioritized = list(dict.fromkeys(self._fixes.values()))[:_PROMPT_BUDGET]
        room = _PROMPT_BUDGET - len(prioritized)
        if room > 0:
            seen = set(prioritized)
            extras = [w for w in self._vocab if w not in seen]
            prioritized += extras[-room:]
        return " ".join(prioritized)


def isolate_ltr(text: str) -> str:
    """Wrap Latin/number runs in Unicode directional isolates so they read
    left-to-right inside Hebrew text. No-op for pure-LTR strings or text that
    already carries isolates."""
    if not text or _ISOLATE_OPEN in text or not _HEB_RUN.search(text):
        return text
    pieces, cursor = [], 0
    for m in _LTR_RUN.finditer(text):
        pieces.append(text[cursor:m.start()])
        pieces.append(f"{_ISOLATE_OPEN}{m.group()}{_ISOLATE_CLOSE}")
        cursor = m.end()
    pieces.append(text[cursor:])
    return "".join(pieces)


# Default store instance; tests construct their own LearningStore(path=...).
store = LearningStore()
