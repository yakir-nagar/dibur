"""דיבור (Dibur) — private, on-device Hebrew/English dictation for macOS.

Tap Right-Option anywhere: speak, tap again, and the words land in whatever
field has focus. Hold instead of tapping for push-to-talk. Esc cancels — even
mid-transcription. Long-press Right-Option opens the app window. Everything
runs locally: whisper.cpp on the Apple GPU, nothing leaves the machine.

Threading: Qt owns the main thread; the hotkey event-tap and transcription
worker run on their own threads and reach the UI only through queued signals
(MenuBar / UiBridge). State transitions are guarded by one lock.
"""
import fcntl
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Must precede QApplication: without it Qt's Cocoa plugin promotes this plain
# python process to a regular foreground app on first window show, and the
# capture indicator would then rip focus away from the dictation target.
os.environ.setdefault("QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM", "1")

import applog
applog.setup()

import logging
log = logging.getLogger("main")

import config as config_mod
from config import data_dir, load_config, save_config

# Single-instance guard, taken before any heavy import: second launches just
# ask the running instance to show its window and leave.
_lock_handle = None


def _claim_instance() -> bool:
    global _lock_handle
    try:
        _lock_handle = open(data_dir() / "dibur.lock", "w")
        fcntl.flock(_lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    except Exception:
        return True  # a broken guard must never block startup


_WINDOW_REQUEST = data_dir() / "show-window.request"

if not _claim_instance():
    try:
        _WINDOW_REQUEST.touch()
    except OSError:
        pass
    print("[dibur] already running — asked the live instance to open its window.")
    sys.exit(0)

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QApplication

import history
import postprocess
import sounds
from hotkey import HotkeyManager
from learning import isolate_ltr, store as learning_store
from paste import capture_target_app, paste_text
from recorder import Capture, default_input_exists, input_devices
from transcriber import Transcriber
from tray import MenuBar
from ui import UiBridge

_HELP_MIC = ("הגדרות המערכת ← פרטיות ואבטחה ← מיקרופון — ודא שדיבור מסומן.")
_HELP_AX = ("הגדרות המערכת ← פרטיות ואבטחה ← Accessibility — הוסף את דיבור.")


def _ax_granted() -> bool:
    try:
        from ApplicationServices import AXIsProcessTrusted
        return bool(AXIsProcessTrusted())
    except Exception:
        return True


class Dibur:
    def __init__(self):
        self.config = load_config()
        sounds.configure(self.config.get("sounds", True),
                         self.config.get("sound_volume", 0.25))
        self.capture = Capture(self.config.get("input_device") or None)
        self.probe = Capture()  # settings-page level meter, independent stream
        self.engine = Transcriber(self.config)

        self.ui = UiBridge(
            self.config,
            level_source=self.capture.level,
            get_history=history.load,
            search_history=history.search,
            update_history=history.update,
            delete_history=history.delete,
            clear_history=history.clear,
            annotate=learning_store.annotate,
            refine=learning_store.refine,
            isolate_ltr=isolate_ltr,
            learn_fix=learning_store.fix,
            learn_trust=learning_store.trust,
            list_fixes=learning_store.fixes,
            list_vocabulary=learning_store.vocabulary,
            forget_fix=learning_store.unfix,
            forget_trust=learning_store.untrust,
            config_changed=self._config_changed,
            choose_mode=self._choose_mode,
            choose_microphone=self._choose_microphone,
            microphones=lambda: [name for _, name in input_devices()],
            probe_start=self._probe_start,
            probe_stop=lambda: self.probe.finish(),
            probe_level=self.probe.level,
            play_cue=sounds.play,
            toast=lambda *a, **k: self.menubar.toast(*a, **k),
        )
        self.menubar = MenuBar(
            on_open=self.ui.open_window,
            on_quit=self.shutdown,
            on_mode=self._choose_mode,
            mode=self.config.get("hotkey_mode", "toggle"),
        )
        self.hotkey = HotkeyManager(
            mode=self.config.get("hotkey_mode", "toggle"),
            on_toggle=self.toggle,
            on_ptt_start=self._hold_started,
            on_ptt_stop=self._hold_released,
            on_cancel=self.cancel,
            is_recording=lambda: self.capture.recording or self._working,
            on_long_press=self.ui.open_window,
        )

        self._gate = threading.Lock()
        self._working = False        # transcription in flight
        self._aborted = False        # Esc during transcription
        self._cap_timer = None       # forgotten-recording safety stop
        self._loading = False
        self._ready_once = False
        self._last_activity = time.monotonic()
        self._target_app = None

    # ---- settings plumbing ----

    def _config_changed(self):
        sounds.configure(self.config.get("sounds", True),
                         self.config.get("sound_volume", 0.25))
        save_config(self.config)

    def _choose_mode(self, mode):
        self.hotkey.set_mode(mode)
        self.config["hotkey_mode"] = mode
        save_config(self.config)
        self.menubar.reflect_mode(mode)
        log.info("Capture mode -> %s", mode)

    def _choose_microphone(self, name):
        self.capture.use_device(name or None)
        self.config["input_device"] = name or ""
        save_config(self.config)

    def _probe_start(self, name) -> bool:
        try:
            self.probe.use_device(name or None)
            self.probe.begin(probe=True)
            return True
        except Exception:
            log.exception("Mic probe failed for %r", name)
            return False

    # ---- capture state machine ----

    def toggle(self):
        with self._gate:
            if self._working:
                return
            try:
                if self.capture.recording:
                    self._finish_and_transcribe()
                else:
                    self._begin_capture()
            except Exception:
                log.exception("Toggle failed")
                self._recover()

    def _hold_started(self):
        with self._gate:
            if self._working or self.capture.recording:
                return
            try:
                self._begin_capture()
            except Exception:
                log.exception("PTT begin failed")
                self._recover()

    def _hold_released(self):
        with self._gate:
            if self._working or not self.capture.recording:
                return
            self._finish_and_transcribe()

    def _begin_capture(self):
        if not self.engine.is_loaded():
            if not self._ready_once:
                self.menubar.toast("דיבור", "המודל עדיין נטען — עוד רגע ואפשר.")
                return
            self._load_engine_async()  # idle-released: warm up while recording
        self._target_app = capture_target_app()
        self.capture.begin()
        log.info("Capture started (%s).", self.hotkey.mode)
        self.menubar.state("capturing", "דיבור — מקליט")
        self.ui.indicate("capture")
        sounds.start_recording()
        limit = self.config.get("max_record_seconds", 600)
        if limit and limit > 0:
            self._cap_timer = threading.Timer(limit, self._limit_reached)
            self._cap_timer.daemon = True
            self._cap_timer.start()

    def _drop_cap_timer(self):
        if self._cap_timer is not None:
            self._cap_timer.cancel()
            self._cap_timer = None

    def cancel(self):
        """Esc: bin an active capture, or abort a transcription in flight."""
        with self._gate:
            if self.capture.recording and not self._working:
                self._drop_cap_timer()
                self.capture.finish()  # audio dropped
                self.menubar.state("ready", "דיבור — מוכן")
                self.ui.indicate("off")
                log.info("Capture cancelled by Esc.")
            elif self._working:
                self._aborted = True
                self.engine.cancel()
                log.info("Esc during transcription — aborting decode.")

    def _limit_reached(self):
        with self._gate:
            if self._working or not self.capture.recording:
                return
            log.warning("Recording limit hit — finishing automatically.")
            self._finish_and_transcribe()

    def _finish_and_transcribe(self):
        self._working = True
        self._drop_cap_timer()
        audio = self.capture.finish()
        sounds.stop_recording()
        log.info("Captured %.1fs of audio.", audio.size / 16_000)
        self.menubar.state("transcribing", "דיבור — מעבד")
        self.ui.indicate("busy")
        threading.Thread(target=self._transcribe_worker, args=(audio,),
                         daemon=True).start()

    def _transcribe_worker(self, audio):
        try:
            raw = self.engine.transcribe(
                audio, extra_prompt=learning_store.vocabulary_prompt())
            if self._aborted:
                self._aborted = False
                log.info("Transcription aborted — nothing delivered.")
                return
            if not raw:
                log.info("Nothing transcribed.")
                sounds.error()
                self.menubar.toast("דיבור — שקט",
                                   "לא שמעתי דיבור בהקלטה. בדוק את המיקרופון "
                                   "בהעדפות.", "warn")
                return
            text = learning_store.refine(raw)
            if self.config.get("spoken_punctuation", True):
                text = postprocess.apply(text)
            history.add(text)
            payload = (isolate_ltr(text)
                       if self.config.get("bidi_isolate", True) else text)
            landed = paste_text(
                payload,
                self.config.get("restore_clipboard", True),
                self.config.get("clipboard_restore_delay", 0.5),
                target_app=self._target_app)
            if not landed:
                self.menubar.toast("דיבור",
                                   "אם הטקסט לא הופיע — הוא שמור בלוח: ⌘V.")
            log.info("-> %s", text)
        except Exception:
            log.exception("Transcription pipeline failed")
            sounds.error()
            self.menubar.toast("דיבור — תקלה",
                               "התמלול נכשל. הפרטים ב-dibur.log.", "warn")
        finally:
            self.menubar.state("ready", "דיבור — מוכן")
            self.ui.indicate("off")
            self._working = False
            self._last_activity = time.monotonic()

    def _recover(self):
        self._drop_cap_timer()
        try:
            self.capture.finish()
        except Exception:
            pass
        self._working = False
        self.menubar.state("ready", "דיבור — תקלה")
        self.ui.indicate("off")
        self.menubar.toast("דיבור — בעיית מיקרופון",
                           "ההקלטה לא נפתחה. " + _HELP_MIC, "warn")

    # ---- lifecycle ----

    def launch(self):
        if not _ax_granted():
            QTimer.singleShot(1200, lambda: self.menubar.toast(
                "דיבור — חסרה הרשאה",
                "המקש וההדבקה עובדים רק עם Accessibility. " + _HELP_AX, "warn"))
        if not default_input_exists():
            QTimer.singleShot(2400, lambda: self.menubar.toast(
                "דיבור — אין מיקרופון",
                "לא נמצא התקן הקלטה. " + _HELP_MIC, "warn"))
        self._load_engine_async()
        self.hotkey.start()
        self._poll = QTimer()
        self._poll.timeout.connect(self._housekeeping)
        self._poll.start(1000)

    def _load_engine_async(self):
        if self._loading or self.engine.is_loaded():
            return
        self._loading = True
        self.menubar.state("loading", "דיבור — טוען מודל")
        threading.Thread(target=self._load_engine, daemon=True).start()

    def _load_engine(self):
        try:
            self.engine.load()
        except Exception:
            log.exception("Engine load failed")
            self._loading = False
            self.menubar.state("ready", "דיבור — שגיאת מודל")
            self.menubar.toast("דיבור — שגיאה",
                               "טעינת מודל התמלול נכשלה. ראה dibur.log.", "warn")
            return
        self._loading = False
        self._ready_once = True
        self._last_activity = time.monotonic()
        if not self.capture.recording and not self._working:
            self.menubar.state("ready", "דיבור — מוכן")
        log.info("Engine ready (Metal=%s).", self.engine.metal_active)

    def _housekeeping(self):
        """Once a second on the GUI thread: window-open requests from duplicate
        launches, and idle model release."""
        if _WINDOW_REQUEST.exists():
            try:
                _WINDOW_REQUEST.unlink()
            except OSError:
                pass
            self.ui.open_window()
        if (self._working or self._loading or self.capture.recording
                or not self.engine.is_loaded()):
            return
        quiet_minutes = self.config.get("idle_release_minutes", 10)
        if quiet_minutes and \
                time.monotonic() - self._last_activity >= quiet_minutes * 60:
            self.engine.unload()
            self.menubar.state("ready", "דיבור — במנוחה (הקש להעיר)")
            log.info("Engine released after %d idle minutes.", quiet_minutes)

    def shutdown(self):
        self.hotkey.stop()
        self._drop_cap_timer()
        try:
            self.probe.finish()
        except Exception:
            pass
        self.menubar.dispose()
        self.engine.unload()  # Metal teardown must precede interpreter exit
        self.ui.shutdown()


def _stay_in_menu_bar():
    """Accessory activation policy: no Dock icon, and our windows never yank
    focus. Set at runtime because the launcher stub exec()s the venv python,
    which loses the bundle's LSUIElement."""
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory)
    except Exception:
        log.exception("Accessory policy failed")


def main():
    qt = QApplication.instance() or QApplication(sys.argv)
    _stay_in_menu_bar()
    qt.setQuitOnLastWindowClosed(False)
    qt.setLayoutDirection(Qt.RightToLeft)
    qt.setApplicationName("Dibur")
    app = Dibur()
    app.launch()
    sys.exit(qt.exec())


if __name__ == "__main__":
    main()
