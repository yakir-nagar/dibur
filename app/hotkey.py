"""Global hotkey: Right-Option tap (toggle) or hold (push-to-talk), via a raw
Quartz CGEventTap — NOT pynput.

Why not pynput: its macOS listener converts every CGEvent to an NSEvent on the
listener thread; on macOS 26 the caps-lock / input-source path inside that
conversion asserts it is on the main dispatch queue and the process dies with
SIGTRAP. With Hebrew/English layout switching (Caps Lock) that crash is
constant. Working on raw CGEvents avoids the entire code path.

The tap listens for flagsChanged (Right-Option, keycode 61, tracked via the
device-specific right-alt flag bit) and keyDown (Esc-to-cancel while recording,
swallowed so it never reaches the focused app; any other key while Right-Option
is held marks the gesture as a shortcut, not a hotkey tap).

Requires the Accessibility permission; without it CGEventTapCreate returns None
and start() logs an error (callers surface it during onboarding).
"""
import logging
import queue
import threading
import time

import Quartz

log = logging.getLogger("hotkey")

_RALT_KEYCODE = 61
_ESC_KEYCODE = 53
_NX_DEVICERALTKEYMASK = 0x0040  # device-specific right-Option bit in event flags
_TAP_MAX_SECONDS = 0.6  # longer holds are a long-press, not a toggle tap


class HotkeyManager:
    """Right-Option global hotkey with two modes.

    mode="toggle": a clean tap (no other key pressed while held, released within
    _TAP_MAX_SECONDS) fires on_toggle at release; a longer clean hold fires
    on_long_press (opens the app window).
    mode="ptt": press fires on_ptt_start, release fires on_ptt_stop.

    on_cancel fires when Esc is pressed while is_recording() is True; that Esc
    never reaches the focused app. All callbacks run on the tap thread —
    callers must do their own locking/marshaling.
    """

    def __init__(self, mode, on_toggle, on_ptt_start=None, on_ptt_stop=None,
                 on_cancel=None, is_recording=lambda: False, on_long_press=None):
        self.mode = mode
        self.on_toggle = on_toggle
        self.on_ptt_start = on_ptt_start
        self.on_ptt_stop = on_ptt_stop
        self.on_cancel = on_cancel
        self.is_recording = is_recording
        self.on_long_press = on_long_press
        self._thread = None
        self._runloop = None
        self._tap = None
        self._ralt_down_at = None  # monotonic time of Right-Option press
        self._other_key_seen = False
        # CRITICAL: the tap callback stalls EVERY keyboard event in the OS for
        # as long as it runs — a blocking action inside it (opening the mic
        # while macOS shows a permission dialog!) freezes the whole machine's
        # keyboard. So callbacks never run inline: they are queued here and a
        # dedicated worker executes them, keeping the callback sub-millisecond.
        self._actions = queue.Queue()
        self._worker = None

    # -- event handling (tap thread) --

    def _handle_flags(self, event):
        keycode = Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGKeyboardEventKeycode)
        if keycode != _RALT_KEYCODE:
            return
        down = bool(Quartz.CGEventGetFlags(event) & _NX_DEVICERALTKEYMASK)
        if down:
            if self._ralt_down_at is None:  # ignore repeated press reports
                self._ralt_down_at = time.monotonic()
                self._other_key_seen = False
                if self.mode == "ptt" and self.on_ptt_start:
                    self._safe(self.on_ptt_start)
            return
        # release
        held = (time.monotonic() - self._ralt_down_at) \
            if self._ralt_down_at is not None else None
        self._ralt_down_at = None
        if self.mode == "ptt":
            if self.on_ptt_stop:
                self._safe(self.on_ptt_stop)
            return
        if held is None or self._other_key_seen:
            return
        if held < _TAP_MAX_SECONDS:
            self._safe(self.on_toggle)
        elif self.on_long_press and not self.is_recording():
            log.info("Long-press detected (%.2fs) — opening window.", held)
            self._safe(self.on_long_press)

    def _handle_keydown(self, event):
        """Returns None to swallow the event, or the event to pass through."""
        if self._ralt_down_at is not None:
            # Another key while Right-Option is held — it's a shortcut/special
            # character combo, not a hotkey gesture.
            self._other_key_seen = True
        keycode = Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGKeyboardEventKeycode)
        if keycode == _ESC_KEYCODE and self.on_cancel and self.is_recording():
            self._safe(self.on_cancel)
            return None  # swallow the Esc — it was meant for us
        return event

    def _callback(self, proxy, type_, event, refcon):
        try:
            if type_ in (Quartz.kCGEventTapDisabledByTimeout,
                         Quartz.kCGEventTapDisabledByUserInput):
                # The OS disables slow taps; re-enable and keep going.
                log.warning("Event tap disabled (%s) — re-enabling.", type_)
                Quartz.CGEventTapEnable(self._tap, True)
                return event
            if type_ == Quartz.kCGEventFlagsChanged:
                self._handle_flags(event)
                return event
            if type_ == Quartz.kCGEventKeyDown:
                return self._handle_keydown(event)
        except Exception:
            # Never let a handler error kill the tap thread.
            log.exception("Event tap handler raised")
        return event

    def _safe(self, cb):
        """Queue the callback for the action worker — never run it inline on
        the tap thread (see _actions above)."""
        self._actions.put(cb)

    def _drain_actions(self):
        while True:
            action = self._actions.get()
            if action is None:  # stop() sentinel
                return
            try:
                action()
            except Exception:
                log.exception("Hotkey action raised")

    # -- lifecycle --

    def _run(self):
        mask = (Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged)
                | Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown))
        self._tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionDefault,  # active tap: may swallow Esc
            mask, self._callback, None)
        if self._tap is None:
            log.error("CGEventTapCreate failed — missing Accessibility "
                      "permission? Hotkey inactive.")
            return
        source = Quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
        self._runloop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self._runloop, source,
                                  Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self._tap, True)
        log.info("Hotkey event tap started (Right-Option, mode=%s).", self.mode)
        Quartz.CFRunLoopRun()  # blocks until stop()

    def start(self):
        self._worker = threading.Thread(target=self._drain_actions, daemon=True,
                                        name="hotkey-actions")
        self._worker.start()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="hotkey-tap")
        self._thread.start()

    def set_mode(self, mode):
        self.mode = mode

    def stop(self):
        if self._tap is not None:
            try:
                Quartz.CGEventTapEnable(self._tap, False)
            except Exception:
                pass
        if self._runloop is not None:
            try:
                Quartz.CFRunLoopStop(self._runloop)
            except Exception:
                pass
        self._actions.put(None)  # release the action worker
        self._thread = None
        self._worker = None
