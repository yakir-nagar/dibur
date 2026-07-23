"""Dibur configuration: defaults, config.json persistence, data locations.

All user data lives under ~/Library/Application Support/Dibur. On first run,
data from the pre-rename app directory ("MyWhisper") is migrated automatically
so nothing is lost.
"""
import json
import logging
import shutil
from pathlib import Path

log = logging.getLogger("config")

APP_NAME = "Dibur"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path.home() / "Library" / "Application Support" / APP_NAME
_LEGACY_DATA_DIR = Path.home() / "Library" / "Application Support" / "MyWhisper"
CONFIG_PATH = PROJECT_ROOT / "config.json"

DEFAULTS = {
    # Right-Option is the only trigger in v1 (Ctrl+Space collides with the
    # macOS input-source switcher on Hebrew/English setups).
    "hotkey_mode": "toggle",         # "toggle" = tap-tap, "ptt" = hold to talk
    "model_path": "models/ggml-model.bin",  # relative to the project root
    "language": "he",                # multilingual model; English mixes in fine
    "n_threads": 0,                  # 0 = let whisper.cpp decide
    "input_device": "",              # microphone name; "" = system default
    "restore_clipboard": True,
    "clipboard_restore_delay": 0.5,  # seconds before the old clipboard returns
    "max_record_seconds": 600,       # safety stop for a forgotten recording
    "idle_release_minutes": 10,      # free the model after N quiet minutes
    "sounds": True,
    "sound_volume": 0.25,
    "initial_prompt": "",
    "spoken_punctuation": True,      # "נקודה" -> "." (postprocess.py)
    "highlight_unknown": True,
    "bidi_isolate": True,
    "theme": "dark",
}


def data_dir() -> Path:
    """The app-data directory, created (and legacy-migrated) on first access."""
    if not DATA_DIR.exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _migrate_legacy_data()
    return DATA_DIR


def _migrate_legacy_data():
    """One-time copy of user data from the old app-name directory.

    Copies the history DB as-is; the old two-file learning data
    (corrections.json + dictionary.json) is read by learning.py itself on
    first load, so here we only need to bring the files over.
    """
    if not _LEGACY_DATA_DIR.exists():
        return
    copied = []
    for name in ("history.db", "corrections.json", "dictionary.json"):
        src = _LEGACY_DATA_DIR / name
        dst = DATA_DIR / name
        if src.exists() and not dst.exists():
            try:
                shutil.copy2(src, dst)
                copied.append(name)
            except OSError as e:
                log.warning("Legacy migration of %s failed: %s", name, e)
    if copied:
        log.info("Migrated legacy data: %s", ", ".join(copied))


def model_path(cfg: dict) -> Path:
    p = Path(cfg.get("model_path", DEFAULTS["model_path"]))
    return p if p.is_absolute() else PROJECT_ROOT / p


def load_config() -> dict:
    """Merged configuration: config.json values on top of DEFAULTS."""
    merged = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            merged.update(json.load(fh))
    except FileNotFoundError:
        pass
    except (json.JSONDecodeError, OSError) as e:
        log.warning("config.json unreadable (%s) — using defaults.", e)
    return merged


def save_config(cfg: dict):
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        log.error("Could not write config.json: %s", e)
