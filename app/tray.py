"""Menu-bar presence for Dibur.

A QSystemTrayIcon whose mic glyph tints by state: gray (ready), blue
(model loading), red (capturing), amber (transcribing). All public methods are
thread-safe — cross-thread calls are funneled through queued Qt signals.
"""
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

import glyphs

_STATE_TINT = {
    "ready": "#98989d",        # neutral gray, legible on light & dark bars
    "loading": "#0a84ff",
    "capturing": "#ff453a",
    "transcribing": "#ffd60a",
}

_MODE_TITLES = {"toggle": "הקשה מתחילה, הקשה מסיימת",
                "ptt": "מחזיקים כדי לדבר"}


class MenuBar(QObject):
    _sig_state = Signal(str, str)
    _sig_toast = Signal(str, str, str)

    def __init__(self, on_open, on_quit, on_mode, mode="toggle"):
        super().__init__()
        self._icons = {state: glyphs.glyph("mic", tint, 18)
                       for state, tint in _STATE_TINT.items()}
        self._item = QSystemTrayIcon(self._icons["ready"])
        self._item.setToolTip("דיבור — מוכן")

        menu = QMenu()
        menu.setLayoutDirection(Qt.RightToLeft)
        menu.addAction("פתח את דיבור", lambda: on_open())
        menu.addSeparator()
        self._mode_actions = {}
        for key, title in _MODE_TITLES.items():
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(key == mode)
            action.triggered.connect(
                lambda _checked=False, k=key: self._mode_chosen(k, on_mode))
            self._mode_actions[key] = action
        menu.addSeparator()
        menu.addAction("יציאה מדיבור", lambda: on_quit())
        self._menu = menu
        self._item.setContextMenu(menu)

        self._sig_state.connect(self._on_state)
        self._sig_toast.connect(self._on_toast)
        self._item.show()

    # ---- menu handlers (main thread) ----

    def _mode_chosen(self, mode, on_mode):
        self.reflect_mode(mode)
        on_mode(mode)

    def reflect_mode(self, mode):
        for key, action in self._mode_actions.items():
            action.setChecked(key == mode)

    def _on_state(self, state, tip):
        icon = self._icons.get(state)
        if icon:
            self._item.setIcon(icon)
        if tip:
            self._item.setToolTip(tip)

    def _on_toast(self, title, body, kind):
        icon = (QSystemTrayIcon.MessageIcon.Warning if kind == "warn"
                else QSystemTrayIcon.MessageIcon.Information)
        self._item.showMessage(title, body, icon, 8000)

    # ---- thread-safe API ----

    def state(self, name: str, tip: str = ""):
        self._sig_state.emit(name, tip)

    def toast(self, title: str, body: str, kind: str = "info"):
        self._sig_toast.emit(title, body, kind)

    def dispose(self):
        self._item.hide()
