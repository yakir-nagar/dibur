"""Soft audio feedback cues. Plays WAV chimes via sounddevice at a gentle,
configurable volume. Falls back to a synthesized beep if assets are missing.

Assets are generated locally by scripts/make_sounds.py (no downloads).
"""
import logging
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

log = logging.getLogger("sounds")

ASSETS = Path(__file__).resolve().parent / "assets"

_enabled = True
_volume = 0.35  # gentle default (0..1)
_cache = {}


def configure(enabled: bool = True, volume: float = 0.35):
    global _enabled, _volume
    _enabled = enabled
    _volume = max(0.0, min(1.0, float(volume)))


def _load(name):
    if name in _cache:
        return _cache[name]
    path = ASSETS / f"{name}.wav"
    data = None
    if path.exists():
        try:
            with wave.open(str(path), "rb") as w:
                rate = w.getframerate()
                frames = w.readframes(w.getnframes())
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            data = (audio, rate)
        except Exception:
            data = None
    _cache[name] = data
    return data


def _beep(freq, ms=100, rate=44100):
    """Synthesized fallback tone with a soft fade in/out."""
    t = np.arange(int(rate * ms / 1000)) / rate
    tone = np.sin(2 * np.pi * freq * t).astype(np.float32)
    fade = min(len(tone) // 4, int(rate * 0.01))
    tone[:fade] *= np.linspace(0, 1, fade)
    tone[-fade:] *= np.linspace(1, 0, fade)
    return tone, rate


def _play(name, fallback_freq):
    if not _enabled:
        return
    clip = _load(name) or _beep(fallback_freq)
    audio, rate = clip
    try:
        sd.play(audio * _volume, rate)
    except Exception:
        pass


def play(name):
    """Public test-play of a named cue ('start' or 'stop'), ignoring _enabled."""
    clip = _load(name)
    if clip is None:
        return
    audio, rate = clip
    try:
        sd.play(audio * _volume, rate)
    except Exception:
        pass


def import_sound(name: str, src_path: str) -> bool:
    """Convert any audio file (wav/mp3/m4a/...) into assets/<name>.wav using
    macOS's built-in afconvert. Returns True on success."""
    import subprocess
    dst = ASSETS / f"{name}.wav"
    try:
        ASSETS.mkdir(exist_ok=True)
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", "LEI16@44100", "-c", "1",
             str(src_path), str(dst)],
            check=True, capture_output=True)
        _cache.pop(name, None)  # force reload on next play
        return True
    except Exception as e:
        log.error("import_sound failed: %s", e)
        return False


def start_recording():
    _play("start", 660)


def stop_recording():
    _play("stop", 440)


def error():
    _play("stop", 220)
