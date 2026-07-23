"""Generate the start/stop chime WAV assets locally (no downloads).

Run once from the project root:
    .venv/bin/python scripts/make_sounds.py

start.wav: gentle rising two-tone ("listening").
stop.wav:  gentle falling two-tone ("got it").
"""
import sys
import wave
from pathlib import Path

import numpy as np

ASSETS = Path(__file__).resolve().parent.parent / "app" / "assets"
RATE = 44100


def _tone(freq, ms, rate=RATE):
    t = np.arange(int(rate * ms / 1000)) / rate
    # Sine + a touch of 2nd harmonic for warmth.
    x = np.sin(2 * np.pi * freq * t) + 0.25 * np.sin(2 * np.pi * freq * 2 * t)
    env = np.minimum(1.0, np.minimum(t / 0.012, (t[-1] - t) / 0.05) * 4)
    return (x * env).astype(np.float32)


def _chime(freqs):
    parts = [_tone(f, 90) for f in freqs]
    gap = np.zeros(int(RATE * 0.02), dtype=np.float32)
    audio = np.concatenate([np.concatenate([p, gap]) for p in parts])
    audio *= 0.9 / (np.max(np.abs(audio)) or 1.0)
    return (audio * 32767).astype(np.int16)


def _write(path, audio):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(audio.tobytes())
    print(f"Wrote {path} ({len(audio)} samples)")


def main():
    ASSETS.mkdir(exist_ok=True)
    _write(ASSETS / "start.wav", _chime([523.25, 659.25]))  # C5 -> E5, rising
    _write(ASSETS / "stop.wav", _chime([659.25, 523.25]))   # E5 -> C5, falling
    print("Done.")


if __name__ == "__main__":
    sys.exit(main())
