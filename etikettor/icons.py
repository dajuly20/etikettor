# SPDX-License-Identifier: GPL-3.0-or-later
"""Selbst gezeichnete Linien-Icons für die Werkzeugleiste (eigener Code, keine fremden Grafiken).

icon(name) liefert ein QIcon. Gezeichnet wird auf einem 64er-Raster mit QPainter, damit die Icons in jeder
Größe scharf bleiben und ohne Bilddateien auskommen.
"""
from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

ACCENT = QColor(37, 99, 190)      # eigenes Blau
WARN = QColor(240, 180, 0)


def _pen(color=ACCENT, w=4.0):
    p = QPen(color, w)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def _home(p):
    p.drawPolyline(QPolygonF([QPointF(10, 30), QPointF(32, 11), QPointF(54, 30)]))
    p.drawPolyline(QPolygonF([QPointF(16, 25), QPointF(16, 53), QPointF(48, 53), QPointF(48, 25)]))
    p.drawRoundedRect(QRectF(27, 37, 10, 16), 2, 2)


def _print(p):
    p.drawRoundedRect(QRectF(9, 24, 46, 20), 4, 4)
    p.drawPolyline(QPolygonF([QPointF(19, 24), QPointF(19, 10), QPointF(45, 10), QPointF(45, 24)]))
    p.drawRect(QRectF(19, 36, 26, 18))
    p.drawLine(QPointF(25, 43), QPointF(39, 43))
    p.drawLine(QPointF(25, 48), QPointF(35, 48))


def _text(p):
    p.drawRoundedRect(QRectF(10, 10, 44, 44), 4, 4)
    p.drawLine(QPointF(21, 21), QPointF(43, 21))
    p.drawLine(QPointF(32, 21), QPointF(32, 44))


def _frame(p):
    p.drawRoundedRect(QRectF(8, 16, 48, 32), 3, 3)
    pe = p.pen()
    p.setPen(_pen(ACCENT, 2.5))
    p.drawRoundedRect(QRectF(15, 23, 34, 18), 2, 2)
    p.setPen(pe)


def _symbol(p):
    p.drawEllipse(QRectF(10, 10, 44, 44))
    p.setBrush(QBrush(ACCENT))
    p.drawEllipse(QRectF(23, 24, 3, 3))
    p.drawEllipse(QRectF(38, 24, 3, 3))
    p.setBrush(Qt.NoBrush)
    path = QPainterPath(QPointF(22, 37))
    path.quadTo(QPointF(32, 47), QPointF(42, 37))
    p.drawPath(path)


def _image(p):
    p.drawRoundedRect(QRectF(9, 12, 46, 40), 4, 4)
    p.drawPolyline(QPolygonF([QPointF(13, 46), QPointF(26, 31), QPointF(35, 40), QPointF(41, 34),
                              QPointF(51, 45)]))
    p.drawEllipse(QRectF(38, 18, 8, 8))


def _line(p):
    p.drawLine(QPointF(14, 14), QPointF(50, 50))


def _shape(p):
    p.drawRect(QRectF(12, 12, 40, 40))


def _table(p):
    p.drawRect(QRectF(9, 13, 46, 38))
    for y in (25.7, 38.3):
        p.drawLine(QPointF(9, y), QPointF(55, y))
    for x in (24.3, 39.7):
        p.drawLine(QPointF(x, 13), QPointF(x, 51))


def _barcode(p):
    x = 11.0
    for w in (3, 1.5, 4, 1.5, 1.5, 3, 4, 1.5, 3, 1.5, 4):
        p.fillRect(QRectF(x, 14, w, 36), ACCENT)
        x += w + 2.0


def _clock(p):
    p.drawEllipse(QRectF(10, 10, 44, 44))
    p.drawPolyline(QPolygonF([QPointF(32, 19), QPointF(32, 33), QPointF(41, 39)]))


def _database(p):
    p.drawEllipse(QRectF(14, 9, 36, 12))
    p.drawLine(QPointF(14, 15), QPointF(14, 49))
    p.drawLine(QPointF(50, 15), QPointF(50, 49))
    for y in (26, 37):
        path = QPainterPath(QPointF(14, y))
        path.arcTo(QRectF(14, y - 6, 36, 12), 180, 180)
        p.drawPath(path)
    path = QPainterPath(QPointF(14, 49))
    path.arcTo(QRectF(14, 43, 36, 12), 180, 180)
    p.drawPath(path)


def _tape(p):
    """Band von der Seite: Rolle mit Streifen."""
    p.drawRect(QRectF(8, 24, 48, 16))
    p.drawLine(QPointF(16, 24), QPointF(16, 40))


def _length(p):
    p.drawRect(QRectF(10, 22, 44, 20))
    p.drawLine(QPointF(10, 14), QPointF(10, 50))
    p.drawLine(QPointF(54, 14), QPointF(54, 50))


def _warning(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(WARN))
    p.drawEllipse(QRectF(6, 6, 52, 52))
    p.setPen(_pen(QColor(30, 30, 30), 6))
    p.drawLine(QPointF(32, 18), QPointF(32, 36))
    p.drawPoint(QPointF(32, 46))


def _ok(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor(46, 160, 67)))
    p.drawEllipse(QRectF(6, 6, 52, 52))
    p.setPen(_pen(Qt.white, 6))
    p.drawPolyline(QPolygonF([QPointF(20, 33), QPointF(28, 41), QPointF(44, 24)]))


def _undo(p):
    """Gebogener Pfeil nach links (Rückgängig)."""
    path = QPainterPath(QPointF(50, 50))
    path.cubicTo(QPointF(56, 32), QPointF(44, 20), QPointF(16, 24))
    p.drawPath(path)
    p.drawPolyline(QPolygonF([QPointF(26, 12), QPointF(14, 24), QPointF(27, 35)]))


def _redo(p):
    """Spiegelbild von _undo (Wiederholen)."""
    p.translate(64, 0)
    p.scale(-1, 1)
    _undo(p)


def _help(p):
    f = QFont("DejaVu Sans")
    f.setPixelSize(48)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(0, 0, 64, 64), Qt.AlignCenter, "?")


_DRAW = {"home": _home, "print": _print, "text": _text, "frame": _frame, "symbol": _symbol, "image": _image,
         "line": _line, "shape": _shape, "table": _table, "barcode": _barcode, "clock": _clock,
         "database": _database, "tape": _tape, "length": _length, "warning": _warning, "ok": _ok,
         "help": _help, "undo": _undo, "redo": _redo}

_CACHE: dict = {}


def pixmap(name: str, size: int = 32) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64.0, size / 64.0)
    p.setPen(_pen())
    p.setBrush(Qt.NoBrush)
    _DRAW[name](p)
    p.end()
    return pm


def icon(name: str) -> QIcon:
    if name not in _CACHE:
        ic = QIcon()
        for s in (16, 24, 32, 48, 64):
            ic.addPixmap(pixmap(name, s))
        _CACHE[name] = ic
    return _CACHE[name]


def themed(theme_name: str, own: str) -> QIcon:
    """Icon from the desktop theme (e.g. "edit-undo"), else our own drawing `own` as fallback."""
    return QIcon.fromTheme(theme_name, icon(own))
