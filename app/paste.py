"""Deliver transcribed text by pasting it into the active field (clipboard + Cmd+V).

The Cmd+V keystroke is injected with Quartz CGEventPost. The event carries an
explicit Command-only flag mask, so a still-held hotkey modifier (Right-Option)
does not combine with the paste. Requires the Accessibility permission.
"""
import logging
import time

import pyperclip
import Quartz

log = logging.getLogger("paste")

_KEY_V = 9  # ANSI keyboard code for the physical V key (layout-independent)


def _diag():
    """Log the paste preconditions: AX trust + the app that will receive Cmd+V."""
    try:
        from ApplicationServices import AXIsProcessTrusted
        trusted = bool(AXIsProcessTrusted())
    except Exception:
        trusted = "unknown"
    try:
        from AppKit import NSApplication, NSWorkspace
        front = NSWorkspace.sharedWorkspace().frontmostApplication().localizedName()
        policy = NSApplication.sharedApplication().activationPolicy()
    except Exception:
        front = policy = "unknown"
    log.info("paste: AX_trusted=%s frontmost=%r policy=%s", trusted, front, policy)


def _post_cmd_v():
    _diag()
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    down = Quartz.CGEventCreateKeyboardEvent(src, _KEY_V, True)
    up = Quartz.CGEventCreateKeyboardEvent(src, _KEY_V, False)
    # Explicit flags: Command only. This overrides any physically-held modifiers
    # for the synthesized events (the user may still be holding Right-Option).
    Quartz.CGEventSetFlags(down, Quartz.kCGEventFlagMaskCommand)
    Quartz.CGEventSetFlags(up, Quartz.kCGEventFlagMaskCommand)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, down)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, up)


def capture_target_app():
    """Snapshot the frontmost app (the dictation target). Called when recording
    starts, so paste can restore focus to it even if something stole focus."""
    try:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        log.info("dictation target: %r", app.localizedName())
        return app
    except Exception:
        return None


def _refocus(target_app):
    """If the dictation target lost focus (e.g. to us), give it back."""
    if target_app is None:
        return
    try:
        import os
        from AppKit import NSWorkspace, NSApplicationActivateIgnoringOtherApps
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        if front and front.processIdentifier() == os.getpid():
            target_app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
            time.sleep(0.2)  # give the WindowServer a beat to switch focus
            log.info("refocused target app %r", target_app.localizedName())
    except Exception:
        log.exception("refocus failed")


def _has_focused_element():
    """Best-effort check that SOMETHING has keyboard focus system-wide.
    Returns False only when we positively know there is no focused element
    (Cmd+V would go nowhere); None when the check itself is unavailable."""
    try:
        from ApplicationServices import (
            AXUIElementCreateSystemWide, AXUIElementCopyAttributeValue,
            kAXFocusedUIElementAttribute)
        err, focused = AXUIElementCopyAttributeValue(
            AXUIElementCreateSystemWide(), kAXFocusedUIElementAttribute, None)
        return bool(focused) if err == 0 else False
    except Exception:
        return None


def paste_text(text: str, restore_clipboard: bool = True, restore_delay: float = 0.5,
               target_app=None) -> bool:
    """Copy text to the clipboard and inject Cmd+V into the focused app.

    target_app: NSRunningApplication captured at recording start — if focus
    drifted to our own process meanwhile, it is re-activated before pasting.

    Returns True when the paste was injected; False when no element had focus —
    in that case the text is left on the clipboard (no restore) so the user can
    paste manually, and the caller should notify.

    If restore_clipboard is True, the user's previous clipboard content (text
    only) is restored after restore_delay seconds (raise it in config for apps
    that are slow to consume the paste).
    """
    if not text:
        return True

    _refocus(target_app)

    # The AX focus check false-negatives in Electron apps (Claude, VS Code…),
    # so it must never BLOCK the paste — a Cmd+V into nothing is harmless.
    # It only decides whether to keep the text on the clipboard afterwards.
    doubtful = _has_focused_element() is False
    if doubtful:
        log.warning("No focused element detected — pasting anyway, keeping "
                    "the text on the clipboard.")
        restore_clipboard = False

    previous = None
    if restore_clipboard:
        try:
            previous = pyperclip.paste()
        except Exception:
            previous = None

    pyperclip.copy(text)
    time.sleep(0.05)  # let the clipboard write settle before pasting

    _post_cmd_v()

    if restore_clipboard and previous is not None:
        time.sleep(max(0.1, float(restore_delay)))
        try:
            pyperclip.copy(previous)
        except Exception:
            pass
    return not doubtful
