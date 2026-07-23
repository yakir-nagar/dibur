"""whisper.cpp (pywhispercpp) wrapper — loads the model on demand and transcribes.

The model can be unloaded (`unload()`) to free memory when the app is idle and
is transparently reloaded on the next transcription (`ensure_loaded()`).
Runs on the M-series GPU via Metal (verified at load time — see `metal_active`).
"""
import atexit
import gc
import logging
import threading
from pathlib import Path

import numpy as np

from config import model_path as _model_path, PROJECT_ROOT

log = logging.getLogger("transcriber")

# whisper.cpp writes its init log here (redirected); scanned to verify Metal.
WHISPER_LOG = PROJECT_ROOT / "whisper.log"


class Transcriber:
    """Holds a warm Whisper model in memory and transcribes float32 16 kHz audio."""

    def __init__(self, config):
        self.config = config
        self.language = config.get("language", "he")
        self.n_threads = int(config.get("n_threads", 0) or 0)
        self.initial_prompt = config.get("initial_prompt") or ""
        self.model = None             # loaded lazily via load()/ensure_loaded()
        self.metal_active = None      # True/False after first load; None before
        self._lock = threading.Lock()
        self._abort = False           # set by cancel() to abort mid-transcription
        # ggml's Metal backend asserts (SIGABRT) if the process exits while a
        # whisper context is still alive — its C++ static destructors run after
        # the residency sets are gone. Unloading before interpreter shutdown
        # avoids that, so every Transcriber registers its own atexit teardown.
        atexit.register(self.unload)

    def load(self):
        """Load the model into memory (no-op if already loaded)."""
        with self._lock:
            if self.model is None:
                self.model = self._load_model()

    def ensure_loaded(self):
        """Load the model if it was released; safe to call before every use."""
        self.load()

    def is_loaded(self) -> bool:
        return self.model is not None

    def unload(self):
        """Release the model, freeing memory (reloads on next use)."""
        with self._lock:
            if self.model is None:
                return
            self.model = None
            gc.collect()  # drops the whisper.cpp context (CPU + Metal buffers)
            log.info("Model unloaded — memory freed.")

    def _load_model(self):
        from pywhispercpp.model import Model  # heavy import — keep it lazy

        path = _model_path(self.config)
        if not Path(path).exists():
            raise FileNotFoundError(
                f"Model file not found: {path}. Run scripts/download_model.sh")
        log.info("Loading model '%s'...", path)
        kwargs = {}
        if self.n_threads > 0:
            kwargs["n_threads"] = self.n_threads
        model = Model(
            str(path),
            redirect_whispercpp_logs_to=str(WHISPER_LOG),
            language=self.language,
            initial_prompt=self.initial_prompt,
            translate=False,
            print_progress=False,
            print_realtime=False,
            **kwargs,
        )
        self.metal_active = self._detect_metal()
        log.info("Model loaded. Metal backend: %s",
                 "active" if self.metal_active else "NOT active (CPU)")
        return model

    def _detect_metal(self):
        """Scan the redirected whisper.cpp init log for the Metal backend."""
        try:
            text = WHISPER_LOG.read_text(encoding="utf-8", errors="replace")
            return "ggml_metal_init" in text or "Metal" in text
        except OSError:
            return None  # log missing — unknown, don't claim either way

    def cancel(self):
        """Abort an in-flight transcription (checked via abort_callback)."""
        self._abort = True

    def transcribe(self, audio: np.ndarray, extra_prompt: str = None) -> str:
        """Transcribe a mono float32 numpy array (16 kHz) and return the text.

        extra_prompt: optional learned vocabulary (corrections layer) appended to
        initial_prompt to bias the model — whisper.cpp has no separate hotwords
        parameter, so the prompt is the biasing channel.
        """
        if audio is None or len(audio) == 0:
            return ""
        self.ensure_loaded()  # reload transparently if it was released
        self._abort = False
        prompt = " ".join(p for p in (self.initial_prompt, extra_prompt) if p)
        segments = self.model.transcribe(
            audio,
            abort_callback=lambda: self._abort,
            language=self.language,
            initial_prompt=prompt,
        )
        if self._abort:
            return ""
        text = "".join(segment.text for segment in segments)
        # Whisper sometimes opens with stray punctuation (", שלום") — drop it.
        return text.strip().lstrip(",.;:!? ").strip()
