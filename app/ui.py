"""Dibur's user interface.

A native-framed QMainWindow (system title bar — intentionally mac-like) with a
sidebar and three pages: transcripts, vocabulary, preferences. A floating
"liquid glass" capsule indicates capture/transcription without ever taking
focus. Everything runs on the Qt main thread; other threads reach the UI only
through UiBridge's queued signals.
"""
import html as html_escape
import logging
import math
import subprocess

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QRadioButton, QScrollArea, QSlider,
    QStackedWidget, QVBoxLayout, QWidget,
)

import glyphs
import theme
from version import __version__

log = logging.getLogger("ui")

_SETTINGS_URLS = {
    "accessibility": ("x-apple.systempreferences:com.apple.preference.security"
                      "?Privacy_Accessibility"),
    "microphone": ("x-apple.systempreferences:com.apple.preference.security"
                   "?Privacy_Microphone"),
}


# ---------------------------------------------------------------- indicator

class Indicator(QWidget):
    """Floating capsule shown while capturing/transcribing.

    A ring breathes around a center dot whose size follows the mic level.
    The window is transparent to input and can never become key — showing it
    must not steal focus from the app receiving the dictation.
    """

    WIDTH, HEIGHT = 172, 64

    def __init__(self, level_source):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.Tool | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._level_source = level_source
        self._phase = 0.0
        self._mode = "off"  # off | capture | busy
        self.resize(self.WIDTH, self.HEIGHT)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.WIDTH // 2, screen.top() + 32)
        self._ticker = QTimer(self)
        self._ticker.timeout.connect(self._advance)
        self._ticker.start(33)

    def show_mode(self, mode: str):
        self._mode = mode
        if mode == "off":
            self.hide()
            return
        self.show()
        self.raise_()
        # Accessory-app Tool windows need a native shove to actually float:
        # pin the NSWindow at status level, visible on every Space, and order
        # it front without activating anything.
        try:
            import objc
            from ctypes import c_void_p
            ns_view = objc.objc_object(c_void_p=int(self.winId()))
            ns_window = ns_view.window()
            ns_window.setLevel_(25)  # NSStatusWindowLevel
            ns_window.setCollectionBehavior_((1 << 0) | (1 << 4))
            ns_window.orderFrontRegardless()
        except Exception:
            pass

    def _advance(self):
        if self._mode != "off":
            self._phase += 0.10
            self.update()

    def paintEvent(self, _event):
        if self._mode == "off":
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # glass capsule
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.setBrush(QColor(18, 19, 24, 228))
        p.drawRoundedRect(1, 1, self.WIDTH - 2, self.HEIGHT - 2,
                          self.HEIGHT // 2 - 1, self.HEIGHT // 2 - 1)

        cx, cy = 34, self.HEIGHT / 2
        breath = (math.sin(self._phase) + 1) / 2  # 0..1
        if self._mode == "capture":
            tint = QColor("#ff453a")
            level = max(0.0, min(1.0, self._level_source()))
            core = 5 + level * 9
            ring = 13 + breath * 4 + level * 5
            caption = "מאזין לך"
        else:
            tint = QColor("#ffd60a")
            core = 6 + breath * 3
            ring = 15 + breath * 6
            caption = "מעבד"

        from PySide6.QtCore import QRectF
        p.setPen(QPen(tint, 2.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(cx - ring, cy - ring, ring * 2, ring * 2))
        p.setPen(Qt.NoPen)
        p.setBrush(tint)
        p.drawEllipse(QRectF(cx - core, cy - core, core * 2, core * 2))

        p.setPen(QColor(238, 239, 244))
        p.setFont(QFont(theme.app_font(), 12, QFont.DemiBold))
        p.drawText(60, 0, self.WIDTH - 74, self.HEIGHT,
                   Qt.AlignVCenter | Qt.AlignRight, caption)
        p.end()


# ---------------------------------------------------------------- dialogs

class FixDialog(QDialog):
    """Teach Dibur the right form of one word."""

    def __init__(self, parent, word, on_fix, on_trust):
        super().__init__(parent)
        self.setWindowTitle("דיבור — לימוד מילה")
        self.setMinimumWidth(360)
        self._word, self._on_fix, self._on_trust = word, on_fix, on_trust

        column = QVBoxLayout(self)
        column.setContentsMargins(22, 20, 22, 18)
        column.setSpacing(10)

        heading = QLabel(f"״{word}״")
        heading.setFont(QFont(theme.app_font(), 17, QFont.Bold))
        column.addWidget(heading)
        explain = QLabel("איך היה צריך לכתוב את זה? מהרגע שתלמד אותי — "
                         "אתקן את זה לבד בכל תמלול הבא.")
        explain.setObjectName("DimLabel")
        explain.setWordWrap(True)
        column.addWidget(explain)

        self.field = QLineEdit(word)
        self.field.selectAll()
        self.field.returnPressed.connect(self._commit)
        column.addWidget(self.field)

        buttons = QHBoxLayout()
        ok = QPushButton("למד את התיקון")
        ok.setProperty("tone", "accent")
        ok.clicked.connect(self._commit)
        fine = QPushButton("המילה בסדר — הוסף לאוצר")
        fine.clicked.connect(self._approve)
        buttons.addWidget(ok)
        buttons.addWidget(fine)
        buttons.addStretch(1)
        column.addLayout(buttons)
        self.field.setFocus()

    def _commit(self):
        fixed = self.field.text().strip()
        if fixed and fixed != self._word:
            self._on_fix(self._word, fixed)
        self.accept()

    def _approve(self):
        self._on_trust(self._word)
        self.accept()


# ---------------------------------------------------------------- widgets

class GlassSwitch(QCheckBox):
    """iOS-style pill switch painted from the active tokens."""

    def __init__(self, tokens, checked=False):
        super().__init__()
        self._t = tokens
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(44, 26)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._t["accent"]) if on
                   else QColor(120, 120, 128, 90))
        p.drawRoundedRect(0, 0, 44, 26, 13, 13)
        p.setBrush(QColor("#ffffff"))
        x = 44 - 23 if on else 3
        p.drawEllipse(x, 3, 20, 20)
        p.end()


class GlassCard(QFrame):
    """Rounded translucent panel; content goes into .column."""

    def __init__(self, title=None):
        super().__init__()
        self.setObjectName("GlassCard")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(16, 14, 16, 14)
        self.column.setSpacing(9)
        if title:
            label = QLabel(title)
            label.setObjectName("SectionLabel")
            self.column.addWidget(label)


class TranscriptCard(QFrame):
    """One transcript: RTL clickable body, then a footer with time + actions."""

    def __init__(self, window, entry_id, text, when):
        super().__init__()
        self.setObjectName("GlassCard")
        t = window.t
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 10)
        column.setSpacing(8)

        body = QLabel(window.markup_for(entry_id, text))
        body.setTextFormat(Qt.RichText)
        body.setWordWrap(True)
        body.setTextInteractionFlags(
            Qt.LinksAccessibleByMouse | Qt.TextSelectableByMouse)
        body.linkActivated.connect(window.word_tapped)
        body.setStyleSheet(
            f"font-size: 14px; background: transparent; color: {t['ink']};")
        column.addWidget(body)

        footer = QHBoxLayout()
        stamp = QLabel(when)
        stamp.setObjectName("DimLabel")
        stamp.setStyleSheet("font-size: 11px;")
        footer.addWidget(stamp)
        footer.addStretch(1)
        for glyph_name, tip, handler in (
                ("copy", "העתק", lambda: window.copy_transcript(text)),
                ("delete", "מחק", lambda: window.drop_transcript(entry_id))):
            b = QPushButton()
            b.setProperty("tone", "quiet")
            b.setFixedSize(30, 26)
            tint = t["alert"] if glyph_name == "delete" else t["ink_dim"]
            b.setIcon(glyphs.glyph(glyph_name, tint, 15))
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, h=handler: h())
            footer.addWidget(b)
        column.addLayout(footer)


# ---------------------------------------------------------------- window

_NAV = (("history", "תמלולים"), ("vocabulary", "אוצר מילים"),
        ("settings", "העדפות"))


class DiburWindow(QMainWindow):
    def __init__(self, bridge, tokens):
        super().__init__()
        self.bridge = bridge
        self.t = tokens
        self._closing_for_real = False
        self.setWindowTitle("דיבור")
        self.setMinimumSize(760, 540)
        self.resize(920, 660)

        shell = QWidget()
        row = QHBoxLayout(shell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(180)
        self.sidebar.setFrameShape(QFrame.NoFrame)
        self.sidebar.setIconSize(self.sidebar.iconSize())
        for glyph_name, label in _NAV:
            item = QListWidgetItem(
                glyphs.glyph(glyph_name, self.t["ink_dim"], 17), label)
            self.sidebar.addItem(item)
        self.sidebar.setCurrentRow(0)
        self.sidebar.currentRowChanged.connect(self._page_changed)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_history_page())
        self.pages.addWidget(self._build_vocabulary_page())
        self.pages.addWidget(self._build_settings_page())

        row.addWidget(self.sidebar)
        row.addWidget(self.pages, 1)
        self.setCentralWidget(shell)

        self.reload_history()
        self.reload_vocabulary()

    # ---- navigation / lifecycle ----

    def _page_changed(self, index):
        if index != 2 and getattr(self, "_probe_running", False):
            self._probe_stop()
        self.pages.setCurrentIndex(index)

    def force_close(self):
        self._closing_for_real = True
        self.close()

    def closeEvent(self, event):
        if getattr(self, "_probe_running", False):
            self._probe_stop()
        if self._closing_for_real:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.bridge.window_hidden_hint()

    # ---- history page ----

    def _build_history_page(self):
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(20, 16, 20, 14)
        column.setSpacing(10)

        top = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("חיפוש חופשי בתמלולים…")
        self.query.setClearButtonEnabled(True)
        self.query.addAction(
            glyphs.glyph("search", self.t["ink_dim"], 15),
            QLineEdit.LeadingPosition)
        # Debounce: rebuilding up to 100 cards per keystroke stutters the UI.
        self._query_delay = QTimer(self)
        self._query_delay.setSingleShot(True)
        self._query_delay.timeout.connect(self.reload_history)
        self.query.textChanged.connect(
            lambda _: self._query_delay.start(250))
        top.addWidget(self.query, 1)
        wipe = QPushButton(" נקה הכל")
        wipe.setProperty("tone", "alert")
        wipe.setIcon(glyphs.glyph("delete", self.t["alert"], 15))
        wipe.setCursor(Qt.PointingHandCursor)
        wipe.clicked.connect(self._wipe_all)
        top.addWidget(wipe)
        column.addLayout(top)

        self._history_box = self._scrolling_column(column)
        return page

    def reload_history(self):
        self._empty(self._history_box)
        needle = self.query.text().strip() if hasattr(self, "query") else ""
        entries = (self.bridge.search_history(needle) if needle
                   else self.bridge.get_history())
        count = 0
        for entry in entries:
            body = (entry.get("text") or "").strip()
            if not body:
                continue
            self._history_box.addWidget(TranscriptCard(
                self, entry.get("id", ""), body, entry.get("time", "")))
            count += 1
            if count >= 100:
                break
        if count == 0:
            self._history_box.addWidget(self._hollow(
                "אין תוצאות לחיפוש הזה" if needle
                else "עוד אין תמלולים — הקש ⌥ ימני ודבר"))
        self._history_box.addStretch(1)

    def markup_for(self, entry_id, text):
        """Rich-text body: every Hebrew word is a link; suspects stand out."""
        flag_on = self.bridge.config.get("highlight_unknown", True)
        chunks = []
        for i, token in enumerate(self.bridge.annotate(text)):
            safe = html_escape.escape(token["text"]).replace("\n", "<br>")
            if not token["word"]:
                chunks.append(safe)
                continue
            if token["unknown"] and flag_on:
                style = (f"color:{self.t['flag']};font-weight:600;"
                         "text-decoration:underline;")
            else:
                style = f"color:{self.t['ink']};text-decoration:none;"
            chunks.append(
                f'<a href="{entry_id}|{i}" style="{style}">{safe}</a>')
        return f'<div dir="rtl">{"".join(chunks)}</div>'

    def word_tapped(self, ref):
        entry_id, _, index_str = ref.partition("|")
        try:
            token_index = int(index_str)
        except ValueError:
            return
        entry = next((e for e in self.bridge.get_history()
                      if e.get("id") == entry_id), None)
        if entry is None:
            return
        body = (entry.get("text") or "").strip()
        tokens = self.bridge.annotate(body)
        if not 0 <= token_index < len(tokens):
            return
        word = tokens[token_index]["text"]

        def learned_fix(wrong, right):
            self.bridge.learn_fix(wrong, right)
            self.bridge.update_history(entry_id, self.bridge.refine(body))
            self.reload_history()
            self.reload_vocabulary()

        def trusted(w):
            self.bridge.learn_trust(w)
            self.reload_history()
            self.reload_vocabulary()

        FixDialog(self, word, learned_fix, trusted).exec()

    def copy_transcript(self, text):
        payload = (self.bridge.isolate_ltr(text)
                   if self.bridge.config.get("bidi_isolate", True) else text)
        QApplication.clipboard().setText(payload)

    def drop_transcript(self, entry_id):
        self.bridge.delete_history(entry_id)
        self.reload_history()

    def _wipe_all(self):
        if QMessageBox.question(
                self, "דיבור", "למחוק את כל התמלולים? אין דרך חזרה.") \
                == QMessageBox.StandardButton.Yes:
            self.bridge.clear_history()
            self.reload_history()

    # ---- vocabulary page ----

    def _build_vocabulary_page(self):
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(20, 16, 20, 14)
        column.setSpacing(10)
        self._vocab_box = self._scrolling_column(column)
        return page

    def reload_vocabulary(self):
        self._empty(self._vocab_box)

        fixes = self.bridge.list_fixes()
        fixes_card = GlassCard("תיקונים שנלמדו")
        if fixes:
            for wrong, right in fixes.items():
                fixes_card.column.addLayout(
                    self._vocab_row(f"{wrong}  ⟵  {right}",
                                    lambda w=wrong: self._forget_fix(w)))
        else:
            hollow = QLabel("כשתתקן מילה בתמלול — התיקון יופיע כאן")
            hollow.setObjectName("DimLabel")
            fixes_card.column.addWidget(hollow)
        self._vocab_box.addWidget(fixes_card)

        words = self.bridge.list_vocabulary()
        words_card = GlassCard("מילים שאישרת")
        if words:
            for word in reversed(words[-60:]):
                words_card.column.addLayout(
                    self._vocab_row(word,
                                    lambda w=word: self._forget_word(w)))
        else:
            hollow = QLabel("מילים שסימנת כתקינות יופיעו כאן")
            hollow.setObjectName("DimLabel")
            words_card.column.addWidget(hollow)
        self._vocab_box.addWidget(words_card)
        self._vocab_box.addStretch(1)

    def _vocab_row(self, text, on_remove):
        row = QHBoxLayout()
        remove = QPushButton()
        remove.setProperty("tone", "quiet")
        remove.setFixedSize(28, 24)
        remove.setIcon(glyphs.glyph("delete", self.t["alert"], 14))
        remove.setCursor(Qt.PointingHandCursor)
        remove.clicked.connect(lambda: (on_remove(), self.reload_vocabulary(),
                                        self.reload_history()))
        row.addWidget(remove)
        row.addStretch(1)
        label = QLabel(text)
        label.setStyleSheet("font-size: 14px;")
        row.addWidget(label)
        return row

    def _forget_fix(self, wrong):
        self.bridge.forget_fix(wrong)

    def _forget_word(self, word):
        self.bridge.forget_trust(word)

    # ---- settings page ----

    def _build_settings_page(self):
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(20, 16, 20, 14)
        column.setSpacing(12)

        capture = GlassCard("הקלטה  ·  המקש: ⌥ ימני")
        self._mode_tap = QRadioButton("הקשה מתחילה, הקשה נוספת מסיימת")
        self._mode_hold = QRadioButton("מחזיקים את המקש ומדברים")
        current_mode = self.bridge.config.get("hotkey_mode", "toggle")
        (self._mode_tap if current_mode == "toggle"
         else self._mode_hold).setChecked(True)
        self._mode_tap.toggled.connect(
            lambda on: on and self.bridge.choose_mode("toggle"))
        self._mode_hold.toggled.connect(
            lambda on: on and self.bridge.choose_mode("ptt"))
        capture.column.addWidget(self._mode_tap)
        capture.column.addWidget(self._mode_hold)
        esc_note = QLabel("Esc מבטל — באמצע הקלטה או באמצע עיבוד. "
                          "לחיצה ארוכה על ⌥ ימני פותחת את החלון הזה.")
        esc_note.setObjectName("DimLabel")
        esc_note.setWordWrap(True)
        capture.column.addWidget(esc_note)
        column.addWidget(capture)

        mic = GlassCard("מיקרופון")
        pick_row = QHBoxLayout()
        pick_row.addWidget(QLabel("התקן"))
        pick_row.addStretch(1)
        self._mic_pick = QComboBox()
        self._mic_pick.setMinimumWidth(250)
        self._mic_pick.currentIndexChanged.connect(self._mic_changed)
        pick_row.addWidget(self._mic_pick)
        mic.column.addLayout(pick_row)
        probe_row = QHBoxLayout()
        self._probe_btn = QPushButton("בדיקת שמע")
        self._probe_btn.setCursor(Qt.PointingHandCursor)
        self._probe_btn.clicked.connect(self._probe_toggle)
        probe_row.addWidget(self._probe_btn)
        self._probe_meter = QProgressBar()
        self._probe_meter.setRange(0, 100)
        self._probe_meter.setTextVisible(False)
        self._probe_meter.setFixedHeight(10)
        probe_row.addWidget(self._probe_meter, 1)
        mic.column.addLayout(probe_row)
        self._probe_running = False
        self._probe_ticker = QTimer(self)
        self._probe_ticker.timeout.connect(
            lambda: self._probe_meter.setValue(
                int(self.bridge.probe_level() * 100)))
        self._fill_mic_list()
        column.addWidget(mic)

        audio = GlassCard("משוב קולי")
        toggle_row = QHBoxLayout()
        toggle_row.addWidget(QLabel("צלילי התחלה וסיום"))
        toggle_row.addStretch(1)
        self._sound_switch = GlassSwitch(
            self.t, checked=self.bridge.config.get("sounds", True))
        self._sound_switch.toggled.connect(self._sounds_toggled)
        toggle_row.addWidget(self._sound_switch)
        audio.column.addLayout(toggle_row)
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("עוצמה"))
        self._volume = QSlider(Qt.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setValue(
            int(self.bridge.config.get("sound_volume", 0.25) * 100))
        self._volume.valueChanged.connect(self._volume_moved)
        vol_row.addWidget(self._volume, 1)
        listen = QPushButton("השמע")
        listen.setCursor(Qt.PointingHandCursor)
        listen.clicked.connect(lambda: self.bridge.play_cue("start"))
        vol_row.addWidget(listen)
        audio.column.addLayout(vol_row)
        column.addWidget(audio)

        look = GlassCard("מראה")
        look_row = QHBoxLayout()
        look_row.addWidget(QLabel("ערכה"))
        look_row.addStretch(1)
        self._look_dark = QRadioButton("כהה")
        self._look_light = QRadioButton("בהירה")
        (self._look_dark if self.t["name"] == "dark"
         else self._look_light).setChecked(True)
        self._look_dark.toggled.connect(
            lambda on: on and self.bridge.choose_theme("dark"))
        self._look_light.toggled.connect(
            lambda on: on and self.bridge.choose_theme("light"))
        look_row.addWidget(self._look_dark)
        look_row.addWidget(self._look_light)
        look.column.addLayout(look_row)
        column.addWidget(look)

        access = GlassCard("הרשאות מערכת")
        access_row = QHBoxLayout()
        for caption, key in (("Accessibility", "accessibility"),
                             ("מיקרופון", "microphone")):
            b = QPushButton(f"פתח הגדרות {caption}")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(
                lambda _=False, k=key: subprocess.run(
                    ["open", _SETTINGS_URLS[k]], check=False))
            access_row.addWidget(b)
        access_row.addStretch(1)
        access.column.addLayout(access_row)
        access_note = QLabel("אחרי שינוי הרשאה יש לצאת ולהפעיל את דיבור מחדש.")
        access_note.setObjectName("DimLabel")
        access.column.addWidget(access_note)
        column.addWidget(access)

        about = GlassCard("על דיבור")
        about.column.addWidget(QLabel(
            f"דיבור v{__version__} — הכתבה בעברית ובאנגלית, "
            "מקומית לגמרי על המק שלך."))
        column.addWidget(about)

        column.addStretch(1)
        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        scroller.setFrameShape(QFrame.NoFrame)
        scroller.setWidget(page)
        return scroller

    # settings handlers
    def _fill_mic_list(self):
        self._mic_pick.blockSignals(True)
        self._mic_pick.clear()
        self._mic_pick.addItem("ברירת המחדל של המערכת", "")
        for name in self.bridge.microphones():
            self._mic_pick.addItem(name, name)
        chosen = self.bridge.config.get("input_device", "")
        at = self._mic_pick.findData(chosen)
        self._mic_pick.setCurrentIndex(at if at >= 0 else 0)
        self._mic_pick.blockSignals(False)

    def _mic_changed(self, _index):
        if self._probe_running:
            self._probe_stop()
        self.bridge.choose_microphone(self._mic_pick.currentData() or "")

    def _probe_toggle(self):
        if self._probe_running:
            self._probe_stop()
            return
        if not self.bridge.probe_start(self._mic_pick.currentData() or ""):
            QMessageBox.warning(self, "דיבור",
                                "המיקרופון הזה לא נפתח. נסה התקן אחר.")
            return
        self._probe_running = True
        self._probe_btn.setText("עצור בדיקה")
        self._probe_ticker.start(60)

    def _probe_stop(self):
        self._probe_ticker.stop()
        self.bridge.probe_stop()
        self._probe_running = False
        self._probe_btn.setText("בדיקת שמע")
        self._probe_meter.setValue(0)

    def _sounds_toggled(self, on):
        self.bridge.config["sounds"] = bool(on)
        self.bridge.config_changed()

    def _volume_moved(self, value):
        self.bridge.config["sound_volume"] = round(value / 100, 3)
        self.bridge.config_changed()

    # ---- small helpers ----

    def _scrolling_column(self, parent_layout):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(2, 2, 2, 2)
        box.setSpacing(9)
        area.setWidget(inner)
        parent_layout.addWidget(area, 1)
        return box

    def _hollow(self, text):
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setObjectName("DimLabel")
        label.setStyleSheet("padding: 28px; font-size: 13px;")
        return label

    @staticmethod
    def _empty(box):
        while box.count():
            item = box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()


# ---------------------------------------------------------------- bridge

class UiBridge(QObject):
    """Thread-safe face of the UI. Worker/listener threads call indicate() /
    open_window() / shutdown(); queued signals hop to the main thread."""

    _sig_indicate = Signal(str)
    _sig_open = Signal()
    _sig_quit = Signal()

    def __init__(self, config, level_source, **callbacks):
        super().__init__()
        self.config = config
        # injected capabilities (main.py wires these)
        self.get_history = callbacks["get_history"]
        self.search_history = callbacks["search_history"]
        self.update_history = callbacks["update_history"]
        self.delete_history = callbacks["delete_history"]
        self.clear_history = callbacks["clear_history"]
        self.annotate = callbacks["annotate"]
        self.refine = callbacks["refine"]
        self.isolate_ltr = callbacks["isolate_ltr"]
        self.learn_fix = callbacks["learn_fix"]
        self.learn_trust = callbacks["learn_trust"]
        self.list_fixes = callbacks["list_fixes"]
        self.list_vocabulary = callbacks["list_vocabulary"]
        self.forget_fix = callbacks["forget_fix"]
        self.forget_trust = callbacks["forget_trust"]
        self.config_changed = callbacks["config_changed"]
        self.choose_mode = callbacks["choose_mode"]
        self.choose_microphone = callbacks["choose_microphone"]
        self.microphones = callbacks["microphones"]
        self.probe_start = callbacks["probe_start"]
        self.probe_stop = callbacks["probe_stop"]
        self.probe_level = callbacks["probe_level"]
        self.play_cue = callbacks["play_cue"]
        self.toast = callbacks["toast"]

        self.t = theme.tokens(config.get("theme", "dark"))
        self._restyle()
        self.indicator = Indicator(level_source)
        self._window = None
        self._hint_shown = False

        self._sig_indicate.connect(self.indicator.show_mode)
        self._sig_open.connect(self._present_window)
        self._sig_quit.connect(QApplication.instance().quit)

    def _restyle(self):
        app = QApplication.instance()
        app.setLayoutDirection(Qt.RightToLeft)
        app.setStyleSheet(theme.stylesheet(self.t))

    def _present_window(self):
        log.info("Presenting main window.")
        try:
            if self._window is None:
                self._window = DiburWindow(self, self.t)
            w = self._window
            w.setWindowState(
                (w.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
            w.showNormal()
            w.raise_()
            w.activateWindow()
            try:
                from AppKit import (NSApplicationActivateIgnoringOtherApps,
                                    NSRunningApplication)
                NSRunningApplication.currentApplication().activateWithOptions_(
                    NSApplicationActivateIgnoringOtherApps)
            except Exception:
                pass
        except Exception:
            log.exception("Window failed to open")

    def choose_theme(self, name):
        if name == self.t["name"]:
            return
        self.config["theme"] = name
        self.config_changed()
        QTimer.singleShot(0, self._rebuild_window)

    def _rebuild_window(self):
        page = self._window.pages.currentIndex() if self._window else 0
        frame = self._window.geometry() if self._window else None
        if self._window is not None:
            self._window.force_close()
            self._window.deleteLater()
            self._window = None
        self.t = theme.tokens(self.config.get("theme", "dark"))
        self._restyle()
        self._window = DiburWindow(self, self.t)
        if frame is not None:
            self._window.setGeometry(frame)
        self._window.sidebar.setCurrentRow(page)
        self._present_window()

    def window_hidden_hint(self):
        if not self._hint_shown:
            self._hint_shown = True
            self.toast("דיבור ממשיך לרוץ",
                       "הקיצור פעיל גם כשהחלון סגור. יציאה מלאה — "
                       "מתפריט האייקון או מהחלון.")

    # ---- thread-safe API ----

    def indicate(self, mode: str):
        self._sig_indicate.emit(mode)

    def open_window(self):
        self._sig_open.emit()

    def shutdown(self):
        self._sig_quit.emit()
