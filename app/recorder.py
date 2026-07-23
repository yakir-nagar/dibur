"""Microphone capture for Dibur: float32 mono buffers at Whisper's 16 kHz.

CoreAudio converts to 16 kHz for most devices; when a device refuses, capture
runs at its native rate and finish() resamples. A smoothed loudness level is
exposed for the recording indicator.
"""
import logging
import queue

import numpy as np
import sounddevice as sd

log = logging.getLogger("recorder")

TARGET_RATE = 16_000
_LOOPBACK_HINTS = ("blackhole", "loopback", "soundflower", "aggregate")


def default_input_exists() -> bool:
    try:
        sd.query_devices(kind="input")
        return True
    except Exception:
        return False


def input_devices() -> list:
    """[(index, name)] of real microphones, name-deduplicated. If filtering
    virtual/loopback devices would empty the list, return everything."""
    found = []
    try:
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                name = (dev.get("name") or "").strip()
                if name:
                    found.append((idx, name))
    except Exception:
        return []
    seen = set()
    real = []
    for idx, name in found:
        if name in seen:
            continue
        seen.add(name)
        if not any(h in name.lower() for h in _LOOPBACK_HINTS):
            real.append((idx, name))
    return real or found


def _index_for(name):
    if not name:
        return None
    for idx, dev_name in input_devices():
        if dev_name == name:
            return idx
    log.warning("Microphone %r not found; using the system default.", name)
    return None


def _downsample(samples: np.ndarray, from_rate: int) -> np.ndarray:
    """Bring audio to 16 kHz. Integer ratios get an anti-alias FIR before
    decimation; fractional ratios use linear interpolation (fine for speech)."""
    if from_rate == TARGET_RATE or samples.size == 0:
        return samples
    ratio = from_rate / TARGET_RATE
    if ratio == int(ratio):
        step = int(ratio)
        taps = 63
        n = np.arange(taps) - (taps - 1) / 2
        kernel = np.sinc(n / step) * np.hamming(taps)
        kernel /= kernel.sum()
        smoothed = np.convolve(samples, kernel, mode="same")
        return smoothed[::step].astype(np.float32)
    out_len = int(samples.size * TARGET_RATE / from_rate)
    src_x = np.arange(samples.size)
    dst_x = np.linspace(0, samples.size - 1, out_len)
    return np.interp(dst_x, src_x, samples).astype(np.float32)


class Capture:
    """One microphone stream. begin() ... finish() -> 16 kHz float32 mono.

    Also usable as a bare level probe (settings mic test): begin(probe=True)
    skips buffering and only tracks loudness.
    """

    def __init__(self, device_name=None):
        self.device_name = device_name or None
        self.active = False
        self._q = None
        self._stream = None
        self._stream_rate = TARGET_RATE
        self._level = 0.0
        self._probe = False

    # `recording` alias so state checks read naturally at call sites.
    @property
    def recording(self) -> bool:
        return self.active and not self._probe

    def use_device(self, name):
        self.device_name = name or None

    def level(self) -> float:
        """Smoothed 0..1 loudness while a stream is open."""
        return self._level if self.active else 0.0

    def _on_audio(self, block, _frames, _time, status):
        if status:
            log.warning("audio callback status: %s", status)
        rms = float(np.sqrt(np.mean(block.astype(np.float64) ** 2)))
        self._level += (min(1.0, rms * 12) - self._level) * 0.5
        if not self._probe:
            self._q.put(block.copy())

    def _open(self, rate):
        return sd.InputStream(
            samplerate=rate, channels=1, dtype="float32",
            device=_index_for(self.device_name), callback=self._on_audio)

    def begin(self, probe: bool = False):
        if self.active:
            return
        self._probe = probe
        self._level = 0.0
        self._q = queue.Queue()
        try:
            self._stream = self._open(TARGET_RATE)
            self._stream_rate = TARGET_RATE
        except sd.PortAudioError:
            info = sd.query_devices(_index_for(self.device_name), kind="input") \
                if self.device_name else sd.query_devices(kind="input")
            native = int(info.get("default_samplerate") or 48_000)
            log.warning("16 kHz refused; capturing at %d Hz.", native)
            self._stream = self._open(native)
            self._stream_rate = native
        self._stream.start()
        self.active = True

    def finish(self) -> np.ndarray:
        """Close the stream; return whatever was captured, at 16 kHz."""
        if not self.active:
            return np.zeros(0, dtype=np.float32)
        self._stream.stop()
        self._stream.close()
        self._stream = None
        self.active = False
        if self._probe:
            return np.zeros(0, dtype=np.float32)
        blocks = []
        while not self._q.empty():
            blocks.append(self._q.get())
        if not blocks:
            return np.zeros(0, dtype=np.float32)
        joined = np.concatenate(blocks).reshape(-1).astype(np.float32)
        audio = _downsample(joined, self._stream_rate)
        rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
        log.info("capture: device=%r rate=%d rms=%.5f%s",
                 self.device_name or "system-default", self._stream_rate, rms,
                 "  (near-silent!)" if rms < 1e-3 else "")
        return audio
