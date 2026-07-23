"""Persist transcription history in SQLite with FTS5 full-text search.

API mirrors the original JSON version (load/add/update/delete/clear, entries as
{'id','time','text'} dicts, newest first) plus search(query) via FTS5. Entries
carry a stable random id so UI edits/deletes can never hit the wrong row when a
new transcription lands while a dialog is open.

Thread safety: add() runs on the transcription worker thread while
update()/delete() run on the Qt thread — each call opens its own short-lived
connection (SQLite serializes writers), so there is no shared-connection state.
"""
import logging
import sqlite3
from contextlib import closing
import uuid
from datetime import datetime
from pathlib import Path

import config as _config

log = logging.getLogger("history")

DB_DIR = _config.data_dir()
DB_PATH = DB_DIR / "history.db"
MAX_ENTRIES = 2000  # far above the original's 300 — FTS keeps search fast

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    rowid INTEGER PRIMARY KEY,
    id    TEXT NOT NULL UNIQUE,
    time  TEXT NOT NULL,
    text  TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS history_fts USING fts5(
    text, content='history', content_rowid='rowid', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS history_ai AFTER INSERT ON history BEGIN
    INSERT INTO history_fts(rowid, text) VALUES (new.rowid, new.text);
END;
CREATE TRIGGER IF NOT EXISTS history_ad AFTER DELETE ON history BEGIN
    INSERT INTO history_fts(history_fts, rowid, text)
        VALUES ('delete', old.rowid, old.text);
END;
CREATE TRIGGER IF NOT EXISTS history_au AFTER UPDATE ON history BEGIN
    INSERT INTO history_fts(history_fts, rowid, text)
        VALUES ('delete', old.rowid, old.text);
    INSERT INTO history_fts(rowid, text) VALUES (new.rowid, new.text);
END;
"""


def _connect() -> sqlite3.Connection:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=5.0)
    con.executescript(_SCHEMA)
    return con


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def load():
    """Return all entries, newest first: [{'id','time','text'}, ...]."""
    try:
        with closing(_connect()) as con, con:
            rows = con.execute(
                "SELECT id, time, text FROM history ORDER BY rowid DESC").fetchall()
        return [{"id": i, "time": t, "text": x} for i, t, x in rows]
    except sqlite3.Error as e:
        log.error("load failed: %s", e)
        return []


def search(query: str):
    """FTS5 search, newest first. Empty/invalid query -> full load()."""
    query = (query or "").strip()
    if not query:
        return load()
    # Quote each term to keep FTS5 syntax characters in user input harmless,
    # and add a prefix star so partial words match while typing.
    terms = " ".join(
        '"{}"*'.format(t.replace('"', '""')) for t in query.split())
    try:
        with closing(_connect()) as con, con:
            rows = con.execute(
                "SELECT h.id, h.time, h.text FROM history_fts f "
                "JOIN history h ON h.rowid = f.rowid "
                "WHERE history_fts MATCH ? ORDER BY h.rowid DESC",
                (terms,)).fetchall()
        return [{"id": i, "time": t, "text": x} for i, t, x in rows]
    except sqlite3.Error as e:
        log.warning("search failed (%s) — falling back to full list", e)
        return load()


def add(text: str):
    """Insert a transcription with a local timestamp; cap the table length."""
    text = (text or "").strip()
    if not text:
        return
    try:
        with closing(_connect()) as con, con:
            con.execute(
                "INSERT INTO history (id, time, text) VALUES (?, ?, ?)",
                (_new_id(), datetime.now().strftime("%Y-%m-%d %H:%M"), text))
            con.execute(
                "DELETE FROM history WHERE rowid IN ("
                "  SELECT rowid FROM history ORDER BY rowid DESC"
                "  LIMIT -1 OFFSET ?)", (MAX_ENTRIES,))
    except sqlite3.Error as e:
        log.error("add failed: %s", e)


def update(entry_id: str, new_text: str):
    """Replace the text of the entry with the given stable id."""
    new_text = (new_text or "").strip()
    if not new_text:
        return
    try:
        with closing(_connect()) as con, con:
            con.execute("UPDATE history SET text = ? WHERE id = ?",
                        (new_text, entry_id))
    except sqlite3.Error as e:
        log.error("update failed: %s", e)


def delete(entry_id: str):
    """Remove the entry with the given stable id."""
    try:
        with closing(_connect()) as con, con:
            con.execute("DELETE FROM history WHERE id = ?", (entry_id,))
    except sqlite3.Error as e:
        log.error("delete failed: %s", e)


def clear():
    try:
        with closing(_connect()) as con, con:
            con.execute("DELETE FROM history")
    except sqlite3.Error as e:
        log.error("clear failed: %s", e)
