"""Dibur's glyph set — small line icons painted with QPainter at 2x for HiDPI.

glyph(name, color, px) -> QIcon. Geometry lives in per-glyph draw functions
working on a normalized 100x100 canvas, which keeps shapes tweakable without
touching pixel math.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

_CANVAS = 100.0


def _stroke(painter, color, width=9.0):
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)


def _mic(p, c):
    # Slim capsule high, wide cradle low, forked stand.
    _stroke(p, c)
    p.drawRoundedRect(QRectF(41, 12, 18, 34), 9, 9)
    p.drawArc(QRectF(28, 26, 44, 40), 200 * 16, 140 * 16)
    p.drawLine(QPointF(50, 66), QPointF(50, 80))
    p.drawLine(QPointF(36, 88), QPointF(64, 88))


def _clock_back(p, c):
    # History: circle with a counter-clockwise arrow tail.
    _stroke(p, c)
    p.drawArc(QRectF(18, 18, 64, 64), 30 * 16, 300 * 16)
    p.drawLine(QPointF(50, 50), QPointF(50, 32))
    p.drawLine(QPointF(50, 50), QPointF(63, 57))
    # arrow head on the open end
    p.drawLine(QPointF(74, 24), QPointF(84, 22))
    p.drawLine(QPointF(74, 24), QPointF(76, 34))


def _tag(p, c):
    # Dictionary/vocabulary: a label tag with a hole.
    _stroke(p, c)
    p.drawPolygon([QPointF(20, 45), QPointF(45, 20), QPointF(80, 20),
                   QPointF(80, 55), QPointF(55, 80), QPointF(20, 45)])
    p.setBrush(QColor(c))
    p.drawEllipse(QPointF(65, 35), 5, 5)


def _dial(p, c):
    # Settings: a knob dial — circle with a position tick and outer marks.
    _stroke(p, c)
    p.drawEllipse(QRectF(26, 26, 48, 48))
    p.drawLine(QPointF(50, 50), QPointF(62, 38))
    for angle_deg in (0, 90, 180, 270):
        a = math.radians(angle_deg + 45)
        x1, y1 = 50 + 32 * math.cos(a), 50 + 32 * math.sin(a)
        x2, y2 = 50 + 38 * math.cos(a), 50 + 38 * math.sin(a)
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _lens(p, c):
    _stroke(p, c)
    p.drawEllipse(QRectF(22, 22, 40, 40))
    p.drawLine(QPointF(58, 58), QPointF(80, 80))


def _pages(p, c):
    # Copy: two sheets fanned diagonally.
    _stroke(p, c, 8)
    p.drawRoundedRect(QRectF(34, 16, 42, 52), 8, 8)
    p.drawRoundedRect(QRectF(22, 34, 42, 52), 8, 8)


def _bin(p, c):
    _stroke(p, c, 8)
    p.drawLine(QPointF(24, 30), QPointF(76, 30))
    p.drawLine(QPointF(42, 30), QPointF(44, 20))
    p.drawLine(QPointF(58, 30), QPointF(56, 20))
    p.drawLine(QPointF(44, 20), QPointF(56, 20))
    p.drawRoundedRect(QRectF(30, 30, 40, 52), 7, 7)
    p.drawLine(QPointF(50, 42), QPointF(50, 70))


def _cycle(p, c):
    # Refresh: two opposing arcs with arrowheads.
    _stroke(p, c)
    p.drawArc(QRectF(22, 22, 56, 56), 20 * 16, 140 * 16)
    p.drawArc(QRectF(22, 22, 56, 56), 200 * 16, 140 * 16)
    p.drawLine(QPointF(26, 40), QPointF(20, 28))
    p.drawLine(QPointF(26, 40), QPointF(38, 36))
    p.drawLine(QPointF(74, 60), QPointF(80, 72))
    p.drawLine(QPointF(74, 60), QPointF(62, 64))


_SHAPES = {
    "mic": _mic,
    "history": _clock_back,
    "vocabulary": _tag,
    "settings": _dial,
    "search": _lens,
    "copy": _pages,
    "delete": _bin,
    "refresh": _cycle,
}


def pixmap(name: str, color: str, px: int = 20) -> QPixmap:
    scale = 2
    size = px * scale
    canvas = QPixmap(size, size)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size / _CANVAS, size / _CANVAS)
    draw = _SHAPES.get(name)
    if draw:
        draw(painter, color)
    painter.end()
    canvas.setDevicePixelRatio(scale)
    return canvas


def glyph(name: str, color: str, px: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, px))
