"""Dibur design system — an iOS-27 "liquid glass" inspired look for Qt.

Principles: layered translucency (alpha fills over a deep base), hairline
strokes instead of hard borders, generous continuous radii, the system accent
blue, SF typography. Each theme is a flat token dict; stylesheet(tokens)
produces the one app-wide QSS.
"""
from PySide6.QtGui import QFontDatabase

RADIUS_L = 18   # cards, surfaces
RADIUS_M = 12   # buttons, inputs
RADIUS_S = 9    # compact controls

DARK = {
    "name": "dark",
    "base": "#0e0f13",             # window backdrop
    "glass": "rgba(255,255,255,0.085)",   # primary surface layer
    "glass_raised": "rgba(255,255,255,0.13)",  # hover / raised layer
    "glass_pressed": "rgba(255,255,255,0.18)",
    "stroke": "rgba(255,255,255,0.14)",   # hairline outline
    "stroke_strong": "rgba(255,255,255,0.24)",
    "ink": "#f2f3f7",              # primary text
    "ink_dim": "rgba(242,243,247,0.55)",  # secondary text
    "accent": "#0a84ff",           # iOS system blue (dark variant)
    "accent_soft": "rgba(10,132,255,0.22)",
    "on_accent": "#ffffff",
    "alert": "#ff453a",            # iOS system red (dark)
    "alert_soft": "rgba(255,69,58,0.16)",
    "flag": "#ff6b60",             # suspect-word highlight
    "sidebar": "rgba(255,255,255,0.03)",
    "scrollbar": "rgba(255,255,255,0.22)",
}

LIGHT = {
    "name": "light",
    "base": "#f2f3f8",
    "glass": "rgba(255,255,255,0.72)",
    "glass_raised": "rgba(255,255,255,0.95)",
    "glass_pressed": "rgba(0,0,0,0.05)",
    "stroke": "rgba(0,0,0,0.08)",
    "stroke_strong": "rgba(0,0,0,0.16)",
    "ink": "#171a21",
    "ink_dim": "rgba(23,26,33,0.55)",
    "accent": "#007aff",           # iOS system blue (light)
    "accent_soft": "rgba(0,122,255,0.14)",
    "on_accent": "#ffffff",
    "alert": "#ff3b30",
    "alert_soft": "rgba(255,59,48,0.12)",
    "flag": "#d0342a",
    "sidebar": "rgba(255,255,255,0.45)",
    "scrollbar": "rgba(0,0,0,0.25)",
}


def tokens(theme_name: str) -> dict:
    return LIGHT if str(theme_name).lower() == "light" else DARK


def app_font() -> str:
    """San Francisco when available; graceful fallbacks otherwise."""
    installed = set(QFontDatabase.families())
    for family in ("SF Pro Text", "SF Pro", ".AppleSystemUIFont",
                   "Helvetica Neue", "Arial"):
        if family in installed:
            return family
    return "Helvetica Neue"


def stylesheet(t: dict) -> str:
    """The single app-wide QSS derived from the active token set."""
    return f"""
* {{
    font-family: "{app_font()}";
    color: {t['ink']};
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {t['base']}; }}
QStackedWidget {{ background: {t['base']}; }}
/* scroll areas default to an opaque (light!) viewport — force them clear */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QToolTip {{
    background: {t['glass_raised']};
    color: {t['ink']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_S}px;
    padding: 5px 9px;
}}

/* ---- buttons: quiet glass by default ---- */
QPushButton {{
    background: {t['glass']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_M}px;
    padding: 7px 16px;
}}
QPushButton:hover {{ background: {t['glass_raised']}; }}
QPushButton:pressed {{ background: {t['glass_pressed']}; }}

QPushButton[tone="accent"] {{
    background: {t['accent']};
    color: {t['on_accent']};
    border: none;
    font-weight: 600;
}}
QPushButton[tone="accent"]:hover {{ background: {t['accent']}; opacity: 0.9; }}

QPushButton[tone="quiet"] {{
    background: transparent;
    border: none;
    color: {t['ink_dim']};
    padding: 5px 10px;
}}
QPushButton[tone="quiet"]:hover {{ background: {t['glass']}; color: {t['ink']}; }}

QPushButton[tone="alert"] {{
    background: transparent;
    border: none;
    color: {t['alert']};
}}
QPushButton[tone="alert"]:hover {{ background: {t['alert_soft']}; }}

/* ---- inputs ---- */
QLineEdit {{
    background: {t['glass']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_M}px;
    padding: 8px 12px;
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
}}
QLineEdit:focus {{ border: 1px solid {t['accent']}; }}

QComboBox {{
    background: {t['glass']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_M}px;
    padding: 6px 12px;
}}
QComboBox:hover {{ border-color: {t['stroke_strong']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {t['glass_raised']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_M}px;
    padding: 4px;
    outline: none;
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
}}

QSlider::groove:horizontal {{
    height: 4px; border-radius: 2px; background: {t['stroke_strong']};
}}
QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: #ffffff; width: 18px; height: 18px;
    margin: -7px 0; border-radius: 9px;
    border: 1px solid {t['stroke']};
}}

QRadioButton {{ spacing: 8px; padding: 3px 0; }}
QRadioButton::indicator {{
    width: 18px; height: 18px; border-radius: 9px;
    border: 1.5px solid {t['stroke_strong']};
    background: transparent;
}}
QRadioButton::indicator:checked {{
    border: 5px solid {t['accent']};
    border-radius: 9px;
    background: #ffffff;
}}

QProgressBar {{
    background: {t['glass']};
    border: none; border-radius: 6px;
}}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 9px; margin: 3px; }}
QScrollBar::handle:vertical {{
    background: {t['scrollbar']}; border-radius: 4px; min-height: 30px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ height: 0; }}

/* ---- named surfaces ---- */
#Sidebar {{
    background: {t['sidebar']};
    border-right: 1px solid {t['stroke']};
}}
#Sidebar::item {{
    border-radius: {RADIUS_M}px;
    padding: 9px 12px;
    margin: 2px 8px;
    color: {t['ink_dim']};
}}
#Sidebar::item:hover {{ background: {t['glass']}; color: {t['ink']}; }}
#Sidebar::item:selected {{
    background: {t['accent_soft']};
    color: {t['accent']};
    font-weight: 600;
}}
#GlassCard {{
    background: {t['glass']};
    border: 1px solid {t['stroke']};
    border-radius: {RADIUS_L}px;
}}
#SectionLabel {{ color: {t['ink_dim']}; font-size: 11px; font-weight: 700; }}
#DimLabel {{ color: {t['ink_dim']}; }}
"""
