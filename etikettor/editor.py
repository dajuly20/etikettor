# SPDX-License-Identifier: GPL-3.0-or-later
"""PyQt5-Oberfläche des Label-Editors (eigener Code).

Arbeitet nur auf den Klassen aus ``etikettor.model``. Laden/Speichern kommt aus ``etikettor.lbx``,
das maßgebliche Druckbild und der Druck aus ``etikettor.render``. Fehlen diese Module (noch),
startet der Editor trotzdem und meldet die fehlende Funktion erst beim Benutzen.

Szene-Koordinaten = Punkt (pt) wie im Modell: x entlang des Bandes, y quer.
"""
from __future__ import annotations

import importlib
import io
import os
import subprocess
import sys
import traceback
from typing import Optional

from PyQt5.QtCore import (QLibraryInfo, QLocale, QPointF, QRectF, QSettings, QSize, QSizeF, Qt, QTimer, QTranslator,
                          pyqtSignal)
from PyQt5.QtGui import (QBrush, QColor, QCursor, QFont, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap,
                         QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextOption)
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFrame, QGraphicsItem,
                             QGraphicsRectItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout,
                             QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                             QMessageBox, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                             QSplitter, QStackedWidget, QStyle, QTabBar, QToolBar, QToolButton, QUndoStack,
                             QVBoxLayout, QWidget)

from . import barcodedialog, panels, printdialog, symbolpanel, symbols, templatedialog, undo
from . import i18n
from .i18n import N_, _, fmt_num
from .model import (PT_PER_MM, Box, ClipartObject, Font, ImageObject, Label, LineObject, Run, TextObject,
                    change_tape)

APP_NAME = "etikettor"
APP_TITLE = "Etikettor"
SNAP_PT = 0.5 * PT_PER_MM
EMOJIS = ["🔌", "🖥️", "🌐", "💾", "🔑", "📦", "🍷", "⚡", "📶", "🖨️", "🔋", "💡", "🔊", "📺", "☕", "🍵",
          "🥃", "🏠", "🔒", "⚠️"]
FONT_CHOICES = ["Helsinki", "Liberation Sans", "Noto Sans", "DejaVu Sans", "Impact", "Arial",
                "Segoe UI Emoji", "Liberation Serif", "Liberation Mono"]
# Anzeige-Ersatz für Schriften, die es unter Linux nicht gibt (maßgeblich ist render.py)
FONT_SUBST = {"helsinki": "Liberation Sans", "arial": "Liberation Sans", "segoe ui emoji": "Noto Color Emoji",
              "segoe ui symbol": "Liberation Sans", "impact": "DejaVu Sans"}
CLIPART_QUESTION = N_("This template contains Brother symbols that are not available on Linux. "
                      "Replace them with similar built-in symbols?")
H_ALIGNS = [("LEFT", N_("Left")), ("CENTER", N_("Center")), ("RIGHT", N_("Right")), ("JUSTIFY", N_("Justify"))]
V_ALIGNS = [("TOP", N_("Top")), ("CENTER", N_("Center")), ("BOTTOM", N_("Bottom"))]
KIND_NAMES = {"text": N_("Text"), "image": N_("Image"), "clipart": N_("Symbol (placeholder)"), "line": N_("Line"),
              "frame": N_("Frame"), "shape": N_("Shape"), "barcode": N_("Barcode"), "symbol": N_("Symbol")}
# Objektarten, die die Arbeitsfläche aus dem Druckbild (render.py) zeichnet: sehen dann aus wie gedruckt
PRINT_LOOK_KINDS = ("symbol", "barcode", "shape", "frame")
SAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")
LATER = N_("{feature}: coming in a later version.")
# Druckeinstellungen, die nicht im Label stehen (Dialog „Schnittlinie“). Wird beim Drucken an
# render.print_label weitergegeben, sobald dessen Signatur den Parameter kennt.
PRINT_SETTINGS = {"auto_cut": True}         # start value from Edit → Preferences (settings.auto_cut_default)


# ---------------------------------------------------------------- Hilfsfunktionen

def _module(name: str):
    """``etikettor.<name>`` laden oder None (Module entstehen parallel, daher jedes Mal neu versuchen)."""
    try:
        return importlib.import_module(f"etikettor.{name}")
    except Exception:  # ImportError oder Fehler im Modul selbst
        return None


def mm(pt: float) -> float:
    return pt / PT_PER_MM


def pt(mm_: float) -> float:
    return mm_ * PT_PER_MM


def display_family(name: str) -> str:
    return FONT_SUBST.get(name.lower(), name)


def fix_runs(obj: TextObject) -> None:
    """Abschnittslängen an geänderten Text anpassen (Summe = Textlänge)."""
    if not obj.runs:
        return
    total = len(obj.text)
    new: list[Run] = []
    rest = total
    for r in obj.runs:
        if rest <= 0:
            break
        n = min(r.length, rest)
        new.append(Run(n, r.font))
        rest -= n
    if rest > 0:
        if new:
            new[-1].length += rest
        else:
            new.append(Run(rest, obj.runs[0].font))
    obj.runs = [r for r in new if r.length > 0]


def make_qfont(name: str, pixel_size: float) -> QFont:
    """Anzeige-Schrift mit Emoji-Ersatz (Noto Color Emoji), Größe in Pixeln."""
    fam = display_family(name)
    qf = QFont(fam)
    if hasattr(qf, "setFamilies"):
        qf.setFamilies([fam, "Noto Color Emoji", "Noto Emoji", "DejaVu Sans"])
    qf.setPixelSize(max(1, round(pixel_size)))
    return qf


def pil_to_qimage(img) -> QImage:
    g = img.convert("L")
    data = g.tobytes()
    qi = QImage(data, g.width, g.height, g.width, QImage.Format_Grayscale8)
    return qi.copy()


_TILE_CACHE: dict = {}


def wants_print_look(o) -> bool:
    """Symbol, Barcode, Form, Rahmen und Texte mit Symbol-/Emoji-Zeichen zeichnet die Arbeitsfläche aus dem
    Druckbild (einfarbig wie gedruckt statt bunter Bildschirm-Emoji). Normaler Text bleibt Qt-Text (scharf)."""
    if panels.kind_of(o) in PRINT_LOOK_KINDS:
        return True
    return isinstance(o, TextObject) and any(ord(c) >= 0x2190 for c in o.text)


def object_tile(o, dpi: int = 360) -> Optional[QImage]:
    """Ein Objekt so, wie render.py es druckt (Schwelle 128): schwarze Tinte auf durchsichtigem Grund.
    Größe in px bei `dpi`; bei AUTOLEN kann das Bild breiter als die Box sein (wie im Druck). None = geht nicht."""
    render = _module("render")
    if render is None:
        return None
    try:
        key = (repr(o), dpi)
    except Exception:
        return None
    img = _TILE_CACHE.get(key)
    if img is not None:
        return img
    try:
        from PIL import ImageOps
        b = o.box
        rot = b.angle in (90, 270)
        bw, bh = (b.height, b.width) if rot else (b.width, b.height)
        w, h = max(1, round(bw * dpi / 72)), max(1, round(bh * dpi / 72))
        kind = getattr(o, "kind", "")
        if isinstance(o, TextObject):
            oo = render._resolve_datetime(o, None) if o.datetime_format else o
            laid, wpx = render._layout_text(oo, dpi, w, h)
            w = max(w, round(wpx))
            tile = render._draw_text(oo, dpi, w, h, laid)
        elif kind == "barcode":
            tile = render._draw_barcode(o, dpi, w, h)
        elif kind == "shape":
            tile = render._draw_shape(o, dpi, w, h)
        elif kind == "frame":
            tile = render._draw_frame(o, dpi, w, h)
        else:
            return None
        if rot:
            tile = tile.rotate(b.angle, expand=True, fillcolor=255)
        alpha = ImageOps.invert(tile.convert("L").point(lambda v: 0 if v < 128 else 255))
        qi = QImage(alpha.tobytes(), alpha.width, alpha.height, alpha.width, QImage.Format_Alpha8)
        img = qi.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    except Exception:
        traceback.print_exc()
        return None
    if len(_TILE_CACHE) > 300:
        _TILE_CACHE.clear()
    _TILE_CACHE[key] = img
    return img


def build_text_document(obj: TextObject, scale: float) -> QTextDocument:
    """QTextDocument mit den Abschnitten des Textes; Schriftgrößen in Pixeln = pt * scale."""
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.NoWrap)
    doc.setDefaultTextOption(opt)
    cur = QTextCursor(doc)
    bf = QTextBlockFormat()
    bf.setAlignment({"LEFT": Qt.AlignLeft, "RIGHT": Qt.AlignRight, "JUSTIFY": Qt.AlignJustify}
                    .get(obj.h_align, Qt.AlignHCenter))
    cur.setBlockFormat(bf)
    pos = 0
    for run in obj.runs_or_default():
        seg = obj.text[pos:pos + run.length]
        pos += run.length
        f = run.font
        cf = QTextCharFormat()
        qf = make_qfont(f.name, f.size * scale)
        qf.setBold(f.bold)
        qf.setItalic(f.italic)
        qf.setUnderline(f.underline)
        qf.setStrikeOut(f.strikeout)
        cf.setFont(qf)
        parts = seg.split("\n")
        for i, p in enumerate(parts):
            if i:
                cur.insertBlock(bf)
            if p:
                cur.insertText(p, cf)
    if pos < len(obj.text):  # Abschnitte zu kurz: Rest in Standardschrift
        cf = QTextCharFormat()
        cf.setFont(make_qfont(obj.font.name, obj.font.size * scale))
        for i, p in enumerate(obj.text[pos:].split("\n")):
            if i:
                cur.insertBlock(bf)
            cur.insertText(p, cf)
    return doc


def natural_text_size(obj: TextObject) -> QSizeF:
    """Natürliche Textgröße in pt (für AUTOLEN)."""
    s = 16.0
    doc = build_text_document(obj, s)
    doc.setTextWidth(-1)
    sz = doc.size()
    return QSizeF(doc.idealWidth() / s, sz.height() / s)


# ---------------------------------------------------------------- Canvas-Objekte

HANDLE_PX = 7
_HANDLES = ["tl", "t", "tr", "r", "br", "b", "bl", "l"]
_HANDLE_CURSORS = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
                   "bl": Qt.SizeBDiagCursor, "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor,
                   "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor}


class ObjectItem(QGraphicsRectItem):
    """Ein Label-Objekt auf der Arbeitsfläche: verschieben, Größe ändern, auswählen."""

    def __init__(self, obj, canvas: "LabelCanvas"):
        super().__init__(0, 0, obj.box.width, obj.box.height)
        self.obj = obj
        self.canvas = canvas
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.setPos(obj.box.x, obj.box.y)
        # Rahmen liegen unter den übrigen Objekten, sonst fangen sie jeden Klick ab
        self.setZValue(6 if getattr(obj, "kind", "") == "frame" else 10)
        self._resize: Optional[str] = None
        self._press_rect = QRectF()
        self._press_pos = QPointF()
        self._press_scene = QPointF()
        self._pixmap: Optional[QPixmap] = None
        self._png_key = None
        self._load_pixmap()
        self.apply_lock()

    def _load_pixmap(self) -> None:
        """Bild (neu) laden, wenn sich die Bilddaten geändert haben („Ändern…“ im Bild-Reiter)."""
        if not isinstance(self.obj, ImageObject):
            return
        key = (id(self.obj.png), len(self.obj.png))
        if key == self._png_key:
            return
        self._png_key = key
        pm = QPixmap()
        pm.loadFromData(self.obj.png)
        self._pixmap = pm if not pm.isNull() else None

    # Sperre -------------------------------------------------------------------
    def is_locked(self) -> bool:
        return bool(getattr(self.obj.box, "locked", False))

    def apply_lock(self) -> None:
        """Gesperrte Objekte: auswählbar, aber nicht verschiebbar und ohne Größengriffe."""
        self.setFlag(QGraphicsItem.ItemIsMovable, not self.is_locked())
        self.update()

    # Geometrie --------------------------------------------------------------
    def _handle_size(self) -> float:
        views = self.scene().views() if self.scene() else []
        sc = views[0].transform().m11() if views else 4.0
        return HANDLE_PX / max(sc, 0.01)

    def _handle_rects(self) -> dict:
        r = self.rect()
        h = self._handle_size()
        cx, cy = r.center().x(), r.center().y()
        pts = {"tl": (r.left(), r.top()), "t": (cx, r.top()), "tr": (r.right(), r.top()),
               "r": (r.right(), cy), "br": (r.right(), r.bottom()), "b": (cx, r.bottom()),
               "bl": (r.left(), r.bottom()), "l": (r.left(), cy)}
        return {k: QRectF(x - h / 2, y - h / 2, h, h) for k, (x, y) in pts.items()}

    def boundingRect(self) -> QRectF:
        h = self._handle_size()
        return self.rect().adjusted(-h, -h, h, h)

    def shape(self):
        from PyQt5.QtGui import QPainterPath
        p = QPainterPath()
        p.addRect(self.boundingRect())
        return p

    def handle_at(self, pos: QPointF) -> Optional[str]:
        if not self.isSelected() or self.is_locked():
            return None
        for k, rr in self._handle_rects().items():
            if rr.contains(pos):
                return k
        return None

    def sync_from_model(self) -> None:
        self.prepareGeometryChange()
        b = self.obj.box
        self.setRect(0, 0, b.width, b.height)
        flags = self.flags()
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, False)
        self.setPos(b.x, b.y)
        self.setFlags(flags)
        self._load_pixmap()
        self.apply_lock()

    def _write_model(self) -> None:
        b = self.obj.box
        b.x, b.y = round(self.pos().x(), 3), round(self.pos().y(), 3)
        b.width, b.height = round(self.rect().width(), 3), round(self.rect().height(), 3)

    # Ereignisse -------------------------------------------------------------
    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionChange and self.canvas.snap:
            p = QPointF(value)
            return QPointF(round(p.x() / SNAP_PT) * SNAP_PT, round(p.y() / SNAP_PT) * SNAP_PT)
        if change == QGraphicsItem.ItemPositionHasChanged:
            self._write_model()
            self.canvas.object_geometry_changed(self)
        return super().itemChange(change, value)

    def hoverMoveEvent(self, ev):
        h = self.handle_at(ev.pos())
        if self.is_locked():
            self.setCursor(QCursor(Qt.ArrowCursor))
        else:
            self.setCursor(QCursor(_HANDLE_CURSORS[h]) if h else QCursor(Qt.SizeAllCursor))
        super().hoverMoveEvent(ev)

    def mousePressEvent(self, ev):
        h = self.handle_at(ev.pos())
        if h and ev.button() == Qt.LeftButton:
            self._resize = h
            self._press_rect = QRectF(self.rect())
            self._press_pos = QPointF(self.pos())
            self._press_scene = ev.scenePos()
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._resize:
            self.resize_by(self._resize, ev.scenePos() - self._press_scene)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self._resize:
            self._resize = None
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def resize_by(self, handle: str, d: QPointF, base_rect: Optional[QRectF] = None,
                  base_pos: Optional[QPointF] = None) -> None:
        """Rahmen über einen Griff um d (Szene-pt) ändern. Auch für Tests direkt aufrufbar."""
        if self.is_locked():
            return
        r = QRectF(base_rect if base_rect is not None else self._press_rect)
        p = QPointF(base_pos if base_pos is not None else self._press_pos)
        left, top = p.x(), p.y()
        right, bottom = left + r.width(), top + r.height()
        if "l" in handle:
            left += d.x()
        if "r" in handle:
            right += d.x()
        if handle in ("t", "tl", "tr"):
            top += d.y()
        if handle in ("b", "bl", "br"):
            bottom += d.y()
        if self.canvas.snap:
            left, right, top, bottom = (round(v / SNAP_PT) * SNAP_PT for v in (left, right, top, bottom))
        min_sz = 1.0
        if right - left < min_sz:
            if "l" in handle:
                left = right - min_sz
            else:
                right = left + min_sz
        if bottom - top < min_sz:
            if handle in ("t", "tl", "tr"):
                top = bottom - min_sz
            else:
                bottom = top + min_sz
        self.prepareGeometryChange()
        self.setRect(0, 0, right - left, bottom - top)
        flags = self.flags()
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, False)
        self.setPos(left, top)
        self.setFlags(flags)
        self._write_model()
        self.canvas.object_geometry_changed(self)

    # Zeichnen ---------------------------------------------------------------
    def paint(self, painter: QPainter, option, widget=None):
        r = self.rect()
        o = self.obj
        painter.save()
        painter.setClipRect(r.adjusted(-0.5, -0.5, 0.5, 0.5))
        if wants_print_look(o) and self._paint_print_look(painter, r, o):
            pass
        elif isinstance(o, TextObject):
            self._paint_text(painter, r, o)
        elif isinstance(o, ImageObject):
            if self._pixmap:
                painter.setRenderHint(QPainter.SmoothPixmapTransform)
                painter.drawPixmap(r, self._pixmap, QRectF(self._pixmap.rect()))
            else:
                self._paint_placeholder(painter, r, _("Image?"))
        elif isinstance(o, ClipartObject):
            self._paint_placeholder(painter, r, _("Symbol"))
        elif isinstance(o, LineObject):
            pen = QPen(Qt.black, max(o.width, 0.3))
            painter.setPen(pen)
            if r.height() > r.width():
                painter.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))
            else:
                painter.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        else:
            self._paint_generic(painter, r, getattr(o, "kind", type(o).__name__))
        painter.restore()
        # Rahmen + Griffe (gesperrt: keine Griffe, Schloss oben rechts)
        if self.isSelected():
            pen = QPen(QColor(0, 120, 215), 0)
            pen.setCosmetic(True)
            pen.setWidth(1)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(r)
            if not self.is_locked():
                painter.setBrush(QColor(255, 255, 255))
                for hr in self._handle_rects().values():
                    painter.drawRect(hr)
        else:
            pen = QPen(QColor(160, 160, 160), 0, Qt.DotLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(r)
        if self.is_locked():
            self._paint_lock(painter, r)

    def _paint_lock(self, painter, r) -> None:
        """Kleines Schloss (Bildschirm-Pixel, unabhängig vom Zoom) an der oberen rechten Ecke."""
        dev = painter.worldTransform().map(QPointF(r.right(), r.top()))
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.Antialiasing)
        x, y = dev.x() - 6, dev.y() - 7
        painter.setPen(QPen(QColor(90, 90, 96), 1.4))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(QRectF(x - 3.5, y - 5, 7, 8), 0, 180 * 16)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRoundedRect(QRectF(x - 5, y - 1, 10, 8), 1.5, 1.5)
        painter.restore()

    def _paint_print_look(self, painter, r, o) -> bool:
        """Symbol, Barcode, Form, Rahmen aus dem Druckbild zeichnen (wie gedruckt). False = ging nicht."""
        views = self.scene().views() if self.scene() else []
        z = views[0].transform().m11() if views else 4.0
        dpi = int(max(180, min(720, round(z * 72 / 90) * 90)))
        img = object_tile(o, dpi)
        if img is None:
            return False
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(QRectF(r.x(), r.y(), img.width() * 72 / dpi, img.height() * 72 / dpi), img)
        return True

    def _paint_placeholder(self, painter, r, text):
        painter.setBrush(QBrush(QColor(200, 200, 200), Qt.BDiagPattern))
        pen = QPen(QColor(120, 120, 120), 0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(r)
        painter.save()
        s = 16.0
        painter.scale(1 / s, 1 / s)
        f = QFont("Liberation Sans")
        f.setPixelSize(max(1, round(min(r.height() * 0.35, 8) * s)))
        painter.setFont(f)
        painter.setPen(QColor(90, 90, 90))
        painter.drawText(QRectF(r.x() * s, r.y() * s, r.width() * s, r.height() * s), Qt.AlignCenter, text)
        painter.restore()

    def _paint_generic(self, painter, r, kind: str):
        """Objektarten, die die Arbeitsfläche nicht selbst zeichnet (Rahmen, Form, Barcode …): gestrichelter
        Kasten mit Namen. Das echte Aussehen zeigt die Vorschau (render.py)."""
        pen = QPen(QColor(37, 99, 190), 0, Qt.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        if kind == "frame":   # Rahmen: nur Umriss, sonst verdeckt er die Objekte darin
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(r)
            return
        painter.setBrush(QColor(37, 99, 190, 18))
        painter.drawRect(r)
        painter.save()
        s = 16.0
        painter.scale(1 / s, 1 / s)
        f = QFont("Liberation Sans")
        f.setPixelSize(max(1, round(min(r.height() * 0.3, 6) * s)))
        painter.setFont(f)
        painter.setPen(QColor(37, 99, 190))
        name = _(KIND_NAMES[kind]) if kind in KIND_NAMES else kind
        rr = QRectF(r.x() * s, r.y() * s, r.width() * s, r.height() * s)
        painter.drawText(rr, Qt.AlignCenter, name)
        painter.restore()

    def _paint_text(self, painter, r, o: TextObject):
        s = 16.0  # Text in 16-fach Auflösung setzen, damit kleine pt-Größen sauber werden
        doc = build_text_document(o, s)
        rotated = o.box.angle in (90, 270)
        bw, bh = (r.height(), r.width()) if rotated else (r.width(), r.height())
        tw, th = doc.idealWidth() / s, doc.size().height() / s
        k = 1.0
        if o.shrink and tw > 0 and th > 0 and (tw > bw or th > bh):
            k = min(bw / tw, bh / th)
        doc.setTextWidth(max(bw / k, tw) * s)
        painter.save()
        painter.translate(r.x(), r.y())
        if rotated:
            painter.translate(0, r.height())
            painter.rotate(-90)
        dy = {"TOP": 0.0, "BOTTOM": bh - th * k}.get(o.v_align, (bh - th * k) / 2)
        dx = 0.0
        if doc.textWidth() / s * k > bw:  # breiter als Rahmen (ohne shrink): an h_align ausrichten
            over = doc.textWidth() / s * k - bw
            dx = {"LEFT": 0.0, "RIGHT": -over}.get(o.h_align, -over / 2)
        painter.translate(dx, dy)
        painter.scale(k / s, k / s)
        doc.drawContents(painter)
        painter.restore()




class LabelCanvas(QGraphicsView):
    """Arbeitsfläche: graue Fläche, heller Bandstreifen, weißes Label, Druckbereich gestrichelt."""

    changed = pyqtSignal()           # Modell geändert (Geometrie, Löschen)
    selection_changed = pyqtSignal(object)   # ausgewähltes Modellobjekt oder None
    view_changed = pyqtSignal()      # Zoom/Scrollen (für Lineale und Zoom-Anzeige)
    interaction_finished = pyqtSignal()   # Maustaste losgelassen: Ende eines Zieh-/Größenschritts (Undo)

    BG = QColor(233, 233, 235)
    STRIP = QColor(246, 246, 247)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.StrongFocus)
        self.label: Optional[Label] = None
        self.snap = False
        self.zoom = 4.0
        self.items_by_id: dict[int, ObjectItem] = {}
        self._tape = None
        self._area = None
        self._building = False
        self.scene().selectionChanged.connect(self._on_selection)
        self.horizontalScrollBar().valueChanged.connect(self.view_changed)
        self.verticalScrollBar().valueChanged.connect(self.view_changed)
        self.setTransform(self.transform().fromScale(self.zoom, self.zoom))
        self.zoom_widget = ZoomWidget(self)

    # Aufbau ---------------------------------------------------------------
    def set_label(self, label: Label, fit: bool = True) -> None:
        self._building = True
        self.label = label
        sc = self.scene()
        sc.clear()
        self.items_by_id.clear()
        self._tape = sc.addRect(QRectF(), QPen(QColor(90, 90, 90), 0), QBrush(Qt.white))
        self._tape.setZValue(0)
        pen = QPen(QColor(150, 150, 150), 0, Qt.DashLine)
        pen.setCosmetic(True)
        self._area = sc.addRect(QRectF(), pen, QBrush(Qt.NoBrush))
        self._area.setZValue(5)
        for o in label.objects:
            self._add_item(o)
        self._building = False
        self.update_tape()
        if fit:
            self.fit_zoom()

    def _add_item(self, o) -> ObjectItem:
        it = ObjectItem(o, self)
        self.scene().addItem(it)
        self.items_by_id[id(o)] = it
        return it

    def add_object(self, o) -> ObjectItem:
        it = self._add_item(o)
        self.update_tape()
        self.scene().clearSelection()
        it.setSelected(True)
        return it

    def update_tape(self) -> None:
        lb = self.label
        if lb is None or self._tape is None:
            return
        length = lb.effective_length()
        w = lb.tape_width
        self._tape.setRect(QRectF(0, 0, length, w))
        self._area.setRect(QRectF(lb.margin_along, lb.margin_across,
                                  max(0.0, length - 2 * lb.margin_along), max(0.0, w - 2 * lb.margin_across)))
        extra_x = max(60.0, length * 0.3)
        # Links Platz für die Bandbreiten-Angabe, oben etwas Luft wie in einem Zeichenprogramm
        self.scene().setSceneRect(QRectF(-24, -16, length + extra_x + 24, w + 40))
        self.view_changed.emit()

    def fit_zoom(self) -> None:
        """Label gut sichtbar oben links zeigen (nicht randvoll, damit Platz zum Anbauen bleibt)."""
        if self.label is None:
            return
        vw = max(self.viewport().width(), 200)
        vh = max(self.viewport().height(), 100)
        length = self.label.effective_length() + 30
        z = min(0.8 * vw / length, 0.45 * vh / (self.label.tape_width + 30))
        self.set_zoom(max(0.5, min(z, 12.0)))
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())

    def set_zoom(self, z: float) -> None:
        self.zoom = max(0.3, min(z, 40.0))
        self.resetTransform()
        self.scale(self.zoom, self.zoom)
        for it in self.items_by_id.values():
            it.prepareGeometryChange()
        self.view_changed.emit()

    # 100 % = Originalgröße auf dem Bildschirm (1 pt = 1/72 Zoll bei der logischen Bildschirmauflösung)
    def _px_per_pt_100(self) -> float:
        return max(self.logicalDpiX(), 1) / 72.0

    def zoom_percent(self) -> float:
        return self.zoom / self._px_per_pt_100() * 100

    def set_zoom_percent(self, pct: float) -> None:
        self.set_zoom(pct / 100 * self._px_per_pt_100())

    def item_for(self, o) -> Optional[ObjectItem]:
        return self.items_by_id.get(id(o))

    def selected_object(self):
        sel = [i for i in self.scene().selectedItems() if isinstance(i, ObjectItem)]
        return sel[0].obj if len(sel) == 1 else None

    def select_object(self, o) -> None:
        self.scene().clearSelection()
        it = self.item_for(o)
        if it:
            it.setSelected(True)

    def select_all(self) -> None:
        for it in self.items_by_id.values():
            it.setSelected(True)

    def selected_indices(self) -> list[int]:
        """Positionen der ausgewählten Objekte in label.objects (für Undo)."""
        if self.label is None:
            return []
        ids = {id(i.obj) for i in self.scene().selectedItems() if isinstance(i, ObjectItem)}
        return [n for n, o in enumerate(self.label.objects) if id(o) in ids]

    def select_indices(self, indices: list[int]) -> None:
        self.scene().clearSelection()
        for n in indices:
            if self.label is not None and 0 <= n < len(self.label.objects):
                it = self.item_for(self.label.objects[n])
                if it:
                    it.setSelected(True)

    # Zeichnen -------------------------------------------------------------
    def drawBackground(self, painter: QPainter, rect: QRectF):
        painter.fillRect(rect, self.BG)
        if self.label is None:
            return
        w = self.label.tape_width
        painter.fillRect(QRectF(rect.left(), 0, rect.width(), w), self.STRIP)
        # Bandbreite links neben dem Label, senkrecht wie ein Maß
        painter.save()
        painter.resetTransform()
        p = self.mapFromScene(QPointF(0, w / 2))
        painter.translate(p.x() - 12, p.y())
        painter.rotate(-90)
        f = QFont()
        f.setPixelSize(12)
        painter.setFont(f)
        painter.setPen(QColor(90, 90, 90))
        painter.drawText(QRectF(-40, -9, 80, 18), Qt.AlignCenter, f"{self.label.tape_mm} mm")
        painter.restore()

    # Ereignisse ------------------------------------------------------------
    def _on_selection(self):
        if not self._building:
            self.selection_changed.emit(self.selected_object())

    def object_geometry_changed(self, item: ObjectItem) -> None:
        if self._building:
            return
        self.update_tape()
        self.changed.emit()

    def delete_selected(self) -> int:
        if self.label is None:
            return 0
        sel = [i for i in self.scene().selectedItems() if isinstance(i, ObjectItem)]
        for it in sel:
            if it.obj in self.label.objects:
                self.label.objects.remove(it.obj)
            self.items_by_id.pop(id(it.obj), None)
            self.scene().removeItem(it)
        if sel:
            self.update_tape()
            self.selection_changed.emit(None)
            self.changed.emit()
        return len(sel)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if self.delete_selected():
                return
        sel = [i for i in self.scene().selectedItems() if isinstance(i, ObjectItem)]
        step = SNAP_PT if (self.snap or ev.modifiers() & Qt.ShiftModifier) else 0.5
        moves = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        if sel and ev.key() in moves:
            dx, dy = moves[ev.key()]
            for it in sel:
                if not it.is_locked():
                    it.moveBy(dx, dy)
            return
        super().keyPressEvent(ev)

    def mouseReleaseEvent(self, ev):
        super().mouseReleaseEvent(ev)
        self.interaction_finished.emit()

    def wheelEvent(self, ev):
        if ev.modifiers() & Qt.ControlModifier:
            f = 1.15 if ev.angleDelta().y() > 0 else 1 / 1.15
            self.set_zoom(self.zoom * f)
            ev.accept()
            return
        if not (ev.modifiers() & Qt.ShiftModifier) and abs(ev.angleDelta().y()) > abs(ev.angleDelta().x()):
            # Band ist lang und flach: normales Rad scrollt waagerecht
            sb = self.horizontalScrollBar()
            sb.setValue(sb.value() - ev.angleDelta().y())
            ev.accept()
            return
        super().wheelEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.place_zoom_widget()
        self.view_changed.emit()

    def place_zoom_widget(self) -> None:
        vp = self.viewport().geometry()
        zw = self.zoom_widget
        zw.adjustSize()
        zw.move(vp.right() - zw.width() - 14, vp.bottom() - zw.height() - 14)
        zw.raise_()


class ZoomWidget(QFrame):
    """Zoom unten rechts auf der Arbeitsfläche: − | 200 % | +"""

    STEPS = [25, 50, 75, 100, 150, 200, 300, 400, 600, 800, 1200, 1600, 2400]

    def __init__(self, canvas: LabelCanvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setObjectName("zoomwidget")
        self.setStyleSheet("#zoomwidget { background: white; border: 1px solid #c8c8cc; border-radius: 3px; }"
                           "QToolButton { border: none; font-weight: bold; font-size: 15px; padding: 0 6px; }"
                           "QToolButton:hover { background: #e8eef8; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(0)
        self.btn_out = QToolButton()
        self.btn_out.setText("−")
        self.btn_out.setToolTip(_("Zoom out (Ctrl+mouse wheel)"))
        self.pct = QComboBox()
        self.pct.setEditable(True)
        self.pct.setInsertPolicy(QComboBox.NoInsert)
        self.pct.setFrame(False)
        self.pct.setMinimumWidth(78)
        for s in self.STEPS:
            self.pct.addItem(f"{s} %", s)
        self.pct.addItem(_("Fit"), 0)
        self.btn_in = QToolButton()
        self.btn_in.setText("+")
        self.btn_in.setToolTip(_("Zoom in (Ctrl+mouse wheel)"))
        sep1, sep2 = QFrame(), QFrame()
        for sp in (sep1, sep2):
            sp.setFrameShape(QFrame.VLine)
            sp.setStyleSheet("color: #c8c8cc")
        for w in (self.btn_out, sep1, self.pct, sep2, self.btn_in):
            lay.addWidget(w)
        self.btn_out.clicked.connect(lambda: self.step(-1))
        self.btn_in.clicked.connect(lambda: self.step(+1))
        self.pct.activated.connect(self._picked)
        self.pct.lineEdit().editingFinished.connect(self._typed)
        canvas.view_changed.connect(self.refresh)

    def refresh(self) -> None:
        if not self.pct.lineEdit().hasFocus():
            self.pct.lineEdit().setText(f"{round(self.canvas.zoom_percent())} %")

    def step(self, d: int) -> None:
        cur = self.canvas.zoom_percent()
        if d > 0:
            nxt = next((s for s in self.STEPS if s > cur + 0.5), self.STEPS[-1])
        else:
            nxt = next((s for s in reversed(self.STEPS) if s < cur - 0.5), self.STEPS[0])
        self.canvas.set_zoom_percent(nxt)

    def _picked(self, idx: int) -> None:
        v = self.pct.itemData(idx)
        if v:
            self.canvas.set_zoom_percent(v)
        else:
            self.canvas.fit_zoom()
        self.refresh()

    def _typed(self) -> None:
        t = self.pct.lineEdit().text().replace("%", "").replace(",", ".").strip()
        try:
            v = float(t)
        except ValueError:
            self.refresh()
            return
        self.canvas.set_zoom_percent(max(10.0, min(v, 4000.0)))
        self.pct.lineEdit().clearFocus()
        self.refresh()


class Ruler(QWidget):
    """mm-Lineal oben bzw. links, folgt Zoom und Scrollen der Arbeitsfläche. 0 = Labelanfang/-oberkante."""

    SIZE = 22

    def __init__(self, canvas: LabelCanvas, horizontal: bool, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.horizontal = horizontal
        if horizontal:
            self.setFixedHeight(self.SIZE)
        else:
            self.setFixedWidth(self.SIZE)
        canvas.view_changed.connect(self.update)

    @staticmethod
    def steps(px_per_mm: float) -> tuple[float, float]:
        major = next((s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500) if s * px_per_mm >= 48), 1000)
        minor = next((major / n for n in (10, 5, 2) if major / n * px_per_mm >= 4), major)
        return major, minor

    def _to_px(self, mm_: float) -> float:
        vt = self.canvas.viewportTransform()
        vp = self.canvas.viewport()
        origin = self.mapFromGlobal(vp.mapToGlobal(vp.rect().topLeft()))
        if self.horizontal:
            return origin.x() + vt.map(QPointF(pt(mm_), 0)).x()
        return origin.y() + vt.map(QPointF(0, pt(mm_))).y()

    def _mm_at(self, px: float) -> float:
        a, b = self._to_px(0), self._to_px(100)
        return (px - a) / max(b - a, 1e-6) * 100

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(244, 244, 246))
        lb = self.canvas.label
        size = self.width() if self.horizontal else self.height()
        if lb is not None:
            ext = lb.effective_length() if self.horizontal else lb.tape_width
            a, b = self._to_px(0), self._to_px(mm(ext))
            hl = QRectF(a, 0, b - a, self.height()) if self.horizontal else QRectF(0, a, self.width(), b - a)
            p.fillRect(hl, QColor(214, 226, 245))
        ppm = self.canvas.zoom * PT_PER_MM
        major, minor = self.steps(ppm)
        start, end = self._mm_at(0), self._mm_at(size)
        f = QFont()
        f.setPixelSize(9)
        p.setFont(f)
        p.setPen(QColor(110, 110, 115))
        n0 = int(start // minor) - 1
        n1 = int(end // minor) + 1
        S = self.SIZE
        for n in range(n0, n1 + 1):
            v = n * minor
            x = self._to_px(v)
            is_major = abs(v / major - round(v / major)) < 1e-6
            is_half = not is_major and abs(v / (major / 2) - round(v / (major / 2))) < 1e-6
            ln = S * (0.55 if is_major else 0.35 if is_half else 0.2)
            if self.horizontal:
                p.drawLine(QPointF(x, S - ln), QPointF(x, S - 1))
                if is_major:
                    p.drawText(QPointF(x + 2, 10), f"{round(v):d}")
            else:
                p.drawLine(QPointF(S - ln, x), QPointF(S - 1, x))
                if is_major:
                    p.save()
                    p.translate(10, x - 2)
                    p.rotate(-90)
                    p.drawText(QPointF(0, 0), f"{round(v):d}")
                    p.restore()
        p.setPen(QColor(205, 205, 210))
        if self.horizontal:
            p.drawLine(0, S - 1, self.width(), S - 1)
        else:
            p.drawLine(S - 1, 0, S - 1, self.height())
        p.end()


class CanvasArea(QWidget):
    """Mitte: Blatt-Reiter, Lineale, Arbeitsfläche (mit Zoom unten rechts)."""

    def __init__(self, canvas: LabelCanvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        tabs_row = QHBoxLayout()
        tabs_row.setContentsMargins(4, 2, 4, 0)
        tabs_row.setSpacing(2)
        self.btn_prev, self.btn_next = QToolButton(), QToolButton()
        self.btn_prev.setArrowType(Qt.LeftArrow)
        self.btn_next.setArrowType(Qt.RightArrow)
        for b in (self.btn_prev, self.btn_next):
            b.setAutoRaise(True)
            b.setEnabled(False)
            b.setToolTip(_("Previous/next sheet (comes with multiple sheets)"))
            tabs_row.addWidget(b)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setStyleSheet("QTabBar::tab { border: none; padding: 3px 10px; }"
                                "QTabBar::tab:selected { color: #2563be; font-weight: bold;"
                                " border-bottom: 2px solid #2563be; }")
        self.tabs.addTab(_("Sheet {n}").format(n=1))
        tabs_row.addWidget(self.tabs)
        self.btn_add_sheet = QToolButton()
        self.btn_add_sheet.setText("+")
        self.btn_add_sheet.setAutoRaise(True)
        self.btn_add_sheet.setToolTip(_("Add sheet"))
        self.btn_add_sheet.setStyleSheet("QToolButton { color: #2563be; font-weight: bold; font-size: 16px; }")
        self.btn_add_sheet.clicked.connect(lambda: QMessageBox.information(
            self, _("Add sheet"), _("Multiple sheets are coming later.")))
        tabs_row.addWidget(self.btn_add_sheet)
        tabs_row.addStretch(1)
        lay.addLayout(tabs_row)

        grid = QGridLayout()
        grid.setSpacing(0)
        self.corner = QLabel("mm")
        self.corner.setFixedSize(Ruler.SIZE, Ruler.SIZE)
        self.corner.setAlignment(Qt.AlignCenter)
        self.corner.setStyleSheet("background: #f4f4f6; color: #6e6e73; font-size: 9px;")
        self.hruler = Ruler(canvas, True)
        self.vruler = Ruler(canvas, False)
        grid.addWidget(self.corner, 0, 0)
        grid.addWidget(self.hruler, 0, 1)
        grid.addWidget(self.vruler, 1, 0)
        grid.addWidget(canvas, 1, 1)
        lay.addLayout(grid, 1)

    def set_rulers_visible(self, on: bool) -> None:
        for w in (self.corner, self.hruler, self.vruler):
            w.setVisible(on)


# ---------------------------------------------------------------- Seitenfelder

class Section(QWidget):
    """Aufklappbarer Abschnitt mit fetter Überschrift (▾ Titel) und optionalem Symbol rechts."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 6)
        lay.setSpacing(4)
        head = QHBoxLayout()
        self.toggle = QToolButton()
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow)
        self.toggle.setStyleSheet("QToolButton { font-weight: bold; border: none; }")
        self.toggle.toggled.connect(self.set_open)
        head.addWidget(self.toggle)
        head.addStretch(1)
        self.head_extra = QHBoxLayout()
        head.addLayout(self.head_extra)
        lay.addLayout(head)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(14, 0, 2, 0)
        self.body_lay.setSpacing(5)
        lay.addWidget(self.body)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #dcdce0")
        lay.addWidget(line)

    def set_open(self, on: bool) -> None:
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body_lay.addWidget(w)
        else:
            self.body_lay.addLayout(w)


def _icon_label(name: str, size: int = 22) -> QLabel:
    from . import icons
    lab = QLabel()
    lab.setPixmap(icons.pixmap(name, size))
    lab.setFixedSize(size + 2, size + 2)
    return lab


def list_printers() -> list[str]:
    """CUPS-Warteschlangen (lpstat -e); vorne die Standard-Warteschlange aus den Einstellungen, PT-P700 immer dabei."""
    names: list[str] = []
    try:
        r = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=3)
        names = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    except Exception:
        pass
    from .settings import default_queue
    first = default_queue()                  # Edit → Preferences: default queue first; PT-P700 always listed
    return list(dict.fromkeys([first, "PT-P700"] + names))


class LabelSettingsPanel(QWidget):
    """Linkes Feld „Etikett“: Drucker, Druckmedium, Länge, Ränder, Ausrichtung, Schnittlinie."""

    label_changed = pyqtSignal()       # Band/Länge/Rand geändert
    status_ready = pyqtSignal(object)  # Ergebnis der Druckerabfrage (PrinterStatus oder Exception), aus dem Thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self.label: Optional[Label] = None
        self._loading = False
        self.tape_confirmed = False
        self.printer_status = None         # letzte Antwort des Druckers (printerstatus.PrinterStatus)
        self.status_query = None           # Testhaken: Ersatz für printerstatus.query_status
        self._lp_hint_shown = False
        self.status_ready.connect(self._on_printer_status)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(0)

        # Drucker
        s = Section(_("Printer"))
        self.printer = QComboBox()
        self.printer.addItems(list_printers())
        # lange Queue-Namen dürfen das Feld nicht verbreitern
        self.printer.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.printer.setMinimumContentsLength(8)
        self.printer.setToolTip(_("CUPS queue (lpstat -e)"))
        s.add(self.printer)
        self.printer_info = QLabel(_("Brother PT-P700 via CUPS"))
        self.printer_info.setStyleSheet("color: gray")
        self.printer_info.setWordWrap(True)
        s.add(self.printer_info)
        lay.addWidget(s)

        # Druckmedium
        s = Section(_("Tape"))
        self.tape_state = QLabel()
        self.tape_state.setFixedSize(20, 20)
        s.head_extra.addWidget(self.tape_state)
        row = QHBoxLayout()
        row.addWidget(_icon_label("tape"))
        self.tape = QComboBox()
        self.tape.addItem("12 mm", 12)
        self.tape.addItem("24 mm", 24)
        row.addWidget(self.tape, 1)
        s.add(row)
        self.btn_check = QPushButton(_("Check tape"))
        s.add(self.btn_check)
        lay.addWidget(s)

        # Länge
        s = Section(_("Length"))
        row = QHBoxLayout()
        row.addWidget(_icon_label("length"))
        self.length = QDoubleSpinBox()
        self.length.setRange(5, 1000)
        self.length.setDecimals(1)
        self.length.setSuffix(" mm")
        row.addWidget(self.length, 1)
        s.add(row)
        self.fixed_len = QCheckBox(_("Fixed length"))
        s.add(self.fixed_len)
        self.len_info = QLabel()
        self.len_info.setStyleSheet("color: gray")
        s.add(self.len_info)
        lay.addWidget(s)

        # Ränder
        s = Section(_("Margins"))
        self.margin = QDoubleSpinBox()
        self.margin.setRange(0, 50)
        self.margin.setDecimals(1)
        self.margin.setSingleStep(0.5)
        self.margin.setSuffix(" mm")
        self.margin.setToolTip(_("Blank space at the start and end of the label"))
        s.add(self.margin)
        lay.addWidget(s)

        # Ausrichtung
        s = Section(_("Orientation"))
        self.landscape = QRadioButton(_("Landscape"))
        self.landscape.setChecked(True)
        self.portrait = QRadioButton(_("Portrait"))
        self.portrait.setEnabled(False)
        self.portrait.setToolTip(_("Portrait is coming later."))
        s.add(self.landscape)
        s.add(self.portrait)
        lay.addWidget(s)

        # Schnittlinie
        s = Section(_("Cut line"))
        row = QHBoxLayout()
        self.btn_cut = QPushButton(_("Settings …"))
        row.addWidget(self.btn_cut, 1)
        self.btn_cut_help = QToolButton()
        from . import icons
        self.btn_cut_help.setIcon(icons.icon("help"))
        self.btn_cut_help.setAutoRaise(True)
        self.btn_cut_help.setToolTip(_("Auto cut: the printer cuts after every label."))
        self.btn_cut_help.clicked.connect(lambda: QMessageBox.information(
            self, _("Cut line"), _("Auto cut on: the PT-P700 cuts after every label.\n"
                                   "Auto cut off: labels stay joined, you cut them yourself.")))
        row.addWidget(self.btn_cut_help)
        s.add(row)
        self.cut_info = QLabel()
        self.cut_info.setStyleSheet("color: gray")
        s.add(self.cut_info)
        lay.addWidget(s)
        lay.addStretch(1)

        self.tape.currentIndexChanged.connect(self._on_tape)
        self.fixed_len.toggled.connect(self._on_label_edit)
        self.length.valueChanged.connect(self._on_label_edit)
        self.margin.valueChanged.connect(self._on_label_edit)
        self.btn_check.clicked.connect(self.check_medium)
        self.printer.currentTextChanged.connect(lambda *_a: setattr(self, "printer_status", None))
        self.btn_cut.clicked.connect(self.cut_settings)
        self.refresh_cut_info()
        self.set_tape_confirmed(False)

    def printer_queue(self) -> str:
        return self.printer.currentText().strip() or "PT-P700"

    # Band bestätigt? --------------------------------------------------------
    def set_tape_confirmed(self, ok: bool) -> None:
        self.tape_confirmed = ok
        from . import icons
        self.tape_state.setPixmap(icons.pixmap("ok" if ok else "warning", 18))
        n = self.label.tape_mm if self.label else int(self.tape.currentData())
        self.tape_state.setToolTip(_("{n} mm tape confirmed").format(n=n) if ok else
                                   _("Not yet confirmed that {n} mm tape is loaded").format(n=n))

    def check_medium(self) -> None:
        """„Band prüfen“: Drucker im Hintergrund fragen (printerstatus, kurzer Timeout), dann wie bisher bestätigen
        lassen. Ohne Gerät/Berechtigung genau der bisherige Ablauf (nur Rückfrage)."""
        import threading
        self.btn_check.setEnabled(False)
        self._status_message(_("Asking the printer …"), 0)
        threading.Thread(target=self._query_worker, daemon=True).start()

    def _query_worker(self) -> None:
        try:
            self.status_ready.emit(self.query_printer())
        except Exception as e:                       # PrinterStatusError und alles Unerwartete
            self.status_ready.emit(e)

    def query_printer(self):
        """Druckerstatus abfragen (wirft printerstatus.PrinterStatusError); merkt sich das Ergebnis."""
        from . import printerstatus
        fn = self.status_query or printerstatus.query_status
        st = fn(queue=self.printer_queue(), timeout=2.5)
        self.printer_status = st
        return st

    def _status_message(self, text: str, ms: int = 8000) -> None:
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(text, ms)

    def apply_printer_status(self, result) -> str:
        """Ergebnis der Abfrage in der Statusleiste zeigen; liefert den Einleitungssatz für die Rückfrage."""
        from . import printerstatus
        n = int(self.tape.currentData())
        if isinstance(result, printerstatus.PrinterStatus):
            self.printer_status = result
            self._status_message(result.summary(), 15000)
            if result.tape_mm is None:
                return result.summary()
            if result.tape_mm != n:
                return _("The printer reports {loaded} mm tape, but this label is for {mm} mm tape.").format(
                    loaded=result.tape_mm, mm=n)
            return _("The printer reports {mm} mm tape.").format(mm=n)
        self._status_message(_("Printer not asked: {error}").format(error=result), 15000)
        return ""

    def _on_printer_status(self, result) -> None:
        from . import printerstatus
        self.btn_check.setEnabled(True)
        intro = self.apply_printer_status(result)
        if isinstance(result, printerstatus.PermissionDenied) and not self._lp_hint_shown:
            self._lp_hint_shown = True
            QMessageBox.information(self, _("Check tape"),
                                    "{}\n\n{}".format(result, _(printerstatus.PermissionDenied.hint)))
        n = int(self.tape.currentData())
        if isinstance(result, printerstatus.PrinterStatus) and result.tape_mm not in (None, n):
            # Drucker meldet anderes Band: nicht bestätigen lassen
            QMessageBox.warning(self, _("Check tape"), intro + "\n\n" + _("Change the tape (or the label) first."))
            self.set_tape_confirmed(False)
            return
        ask = _("Please check: is {n} mm tape loaded?").format(n=n)
        r = QMessageBox.question(self, _("Check tape"), (intro + "\n\n" if intro else "") + ask,
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        self.set_tape_confirmed(r == QMessageBox.Yes)

    def cut_settings(self) -> None:
        dlg = CutDialog(self)
        if dlg.exec_() == QDialog.Accepted:
            PRINT_SETTINGS["auto_cut"] = dlg.auto_cut.isChecked()
            self.refresh_cut_info()

    def refresh_cut_info(self) -> None:
        self.cut_info.setText(_("Auto cut: on") if PRINT_SETTINGS.get("auto_cut", True) else _("Auto cut: off"))

    # Etikett ----------------------------------------------------------------
    def set_label(self, label: Label, keep_confirmation: bool = False) -> None:
        confirmed = keep_confirmation and self.tape_confirmed and self.label is label \
            and int(self.tape.currentData()) == label.tape_mm
        self.label = label
        self._loading = True
        self.tape.setCurrentIndex(0 if label.tape_mm == 12 else 1)
        self.fixed_len.setChecked(label.length is not None)
        self.length.setValue(mm(label.effective_length()))
        self.length.setEnabled(label.length is not None)
        self.margin.setValue(mm(label.margin_along))
        self._loading = False
        self.set_tape_confirmed(confirmed)
        self.refresh_length_info()

    def refresh_length_info(self) -> None:
        if self.label is None:
            return
        L = self.label.effective_length()
        if self.label.length is None:
            self.len_info.setText(_("automatic: {length} mm").format(length=fmt_num(mm(L))))
            if not self.length.hasFocus():
                self._loading = True
                self.length.setValue(mm(L))
                self._loading = False
        else:
            self.len_info.setText(_("Content needs {length} mm").format(
                length=fmt_num(mm(self.label.content_length()))))

    def _on_tape(self, *_):
        if self._loading or self.label is None:
            return
        self.set_tape_confirmed(False)
        self._on_label_edit()

    def _on_label_edit(self, *_):
        if self._loading or self.label is None:
            return
        tape_mm = int(self.tape.currentData())
        if tape_mm != self.label.tape_mm:
            # Bandwechsel: Objekte und Schrift an den neuen Druckbereich anpassen (model.change_tape),
            # eine feste Länge kann sich dabei ändern -> Feld nachziehen statt es auszulesen
            change_tape(self.label, tape_mm)
            self._loading = True
            if self.label.length is not None:
                self.length.setValue(mm(self.label.length))
            self._loading = False
            self.refresh_length_info()
            self.label_changed.emit()
            return
        if self.fixed_len.isChecked():
            self.label.length = round(pt(self.length.value()), 3)
        else:
            self.label.length = None
        self.label.margin_along = round(pt(self.margin.value()), 3)
        self.length.setEnabled(self.fixed_len.isChecked())
        self.refresh_length_info()
        self.label_changed.emit()


class CutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Cut line"))
        lay = QVBoxLayout(self)
        self.auto_cut = QCheckBox(_("Auto cut (cut after every label)"))
        self.auto_cut.setChecked(PRINT_SETTINGS.get("auto_cut", True))
        lay.addWidget(self.auto_cut)
        hint = QLabel(_("Applies to all prints in this session."))
        hint.setStyleSheet("color: gray")
        lay.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class SidePanel(QFrame):
    """Ein- und ausklappbares Seitenfeld mit Leiste „◀ Ausblenden“ unten."""

    toggled = pyqtSignal(bool)

    def __init__(self, content: QWidget, side: str, width: int, header: Optional[QWidget] = None, parent=None,
                 scroll: bool = True):
        super().__init__(parent)
        self.side = side
        self.open_width = width
        self.setObjectName("sidepanel")
        border = "border-right" if side == "left" else "border-left"
        self.setStyleSheet(f"#sidepanel {{ background: white; {border}: 1px solid #d4d4d8; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if header is not None:
            lay.addWidget(header)
        self.header = header
        if scroll:
            self.scroll = QScrollArea()
            self.scroll.setWidget(content)
            self.scroll.setWidgetResizable(True)
            self.scroll.setFrameShape(QFrame.NoFrame)
            self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.scroll.setStyleSheet("QScrollArea { background: white; } QScrollArea > QWidget > QWidget "
                                      "{ background: white; }")
        else:                       # Inhalt scrollt selbst (rechte Leiste: je Reiter eine Scrollfläche)
            self.scroll = content
        lay.addWidget(self.scroll, 1)
        self.filler = QWidget()
        self.filler.hide()
        lay.addWidget(self.filler, 1)
        bar = QFrame()
        bar.setStyleSheet("QFrame { border-top: 1px solid #e0e0e4; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(4, 0, 4, 0)
        self.btn_hide = QToolButton()
        self.btn_hide.setAutoRaise(True)
        self.btn_hide.setText(_("◀ Hide") if side == "left" else _("Hide ▶"))
        self.btn_hide.setStyleSheet("QToolButton { border: none; }")
        self.btn_show = QToolButton()
        self.btn_show.setAutoRaise(True)
        self.btn_show.setText("▶" if side == "left" else "◀")
        self.btn_show.setToolTip(_("Show"))
        self.btn_show.setStyleSheet("QToolButton { border: none; }")
        if side == "right":
            bl.addStretch(1)
        bl.addWidget(self.btn_hide)
        bl.addWidget(self.btn_show)
        if side == "left":
            bl.addStretch(1)
        lay.addWidget(bar)
        self.btn_hide.clicked.connect(lambda: self.set_expanded(False))
        self.btn_show.clicked.connect(lambda: self.set_expanded(True))
        self.expanded = True
        self.set_expanded(True)

    def set_expanded(self, on: bool) -> None:
        changed = on != self.expanded
        self.expanded = on
        self.scroll.setVisible(on)
        if self.header is not None:
            self.header.setVisible(on)
        self.filler.setVisible(not on)
        self.btn_hide.setVisible(on)
        self.btn_show.setVisible(not on)
        self.setFixedWidth(self.open_width if on else 26)
        if changed:
            self.toggled.emit(on)


class PanelHeader(QWidget):
    """Kopf eines Seitenfelds: blauer, unterstrichener Titel wie ein einzelner Reiter."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 0)
        self.title = QLabel(text)
        self.title.setStyleSheet("color: #2563be; font-weight: bold; padding-bottom: 4px;"
                                 "border-bottom: 2px solid #2563be;")
        lay.addWidget(self.title)
        lay.addStretch(1)

    def set_text(self, t: str) -> None:
        self.title.setText(t)


def object_title(obj) -> str:
    kind = getattr(obj, "kind", type(obj).__name__)
    name = getattr(getattr(obj, "box", None), "name", "") or ""
    kind_name = _(KIND_NAMES[kind]) if kind in KIND_NAMES else kind
    return f"{kind_name}  {name}".strip()


class PropertiesPane(QWidget):
    """Rechter Inhalt: leerer Zustand („Keine Auswahl getroffen“) oder Reiter des Objekts
    (panels.ObjectPropertiesWidget mit Symbol- und Barcode-Reiter)."""

    def __init__(self, panel: "panels.ObjectPropertiesWidget", header: PanelHeader, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.header = header
        self.label: Optional[Label] = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setContentsMargins(0, 0, 0, 0)
        el.addWidget(header)        # Titel wie ein einzelner Reiter, an der Stelle der Objekt-Reiter
        el.addStretch(1)
        self.empty_title = QLabel(_("No object selected"))
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_title.setStyleSheet("font-size: 15px; color: #3c3c40")
        self.empty_hint = QLabel(_("Add text, images, etc."))
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setStyleSheet("color: #6e6e73")
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_hint)
        el.addStretch(1)
        self.empty = empty
        self.stack.addWidget(empty)
        self.stack.addWidget(panel)
        lay.addWidget(self.stack)
        self.show_object(None)

    def show_object(self, obj) -> None:
        self.panel.set_target(obj, self.label)
        self._no_double_scroll()
        self.stack.setCurrentWidget(self.panel if obj is not None else self.empty)

    def _no_double_scroll(self) -> None:
        """Symbol- und Barcode-Reiter scrollen selbst: die äußere Seite darf dann nicht auch noch scrollen."""
        pages = getattr(self.panel, "_pages", {})
        for w in getattr(self.panel, "extra_widgets", {}).values():
            sa = pages.get(id(w))
            if sa is not None and sa.verticalScrollBarPolicy() != Qt.ScrollBarAlwaysOff:
                sa.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def is_empty(self) -> bool:
        return self.stack.currentWidget() is self.empty


# ---------------------------------------------------------------- Vorschau

class PreviewPane(QWidget):
    """Zeigt render.render(label): das exakte Druckbild."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 6)
        head = QHBoxLayout()
        t = QLabel(_("<b>Print preview</b> (exact print image, 180 dpi)"))
        head.addWidget(t)
        head.addStretch(1)
        self.info = QLabel()
        self.info.setStyleSheet("color: gray")
        head.addWidget(self.info)
        lay.addLayout(head)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.image.setStyleSheet("background: #6e6e73; padding: 8px")
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.image)
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(80)
        lay.addWidget(self.scroll)
        self.last_image = None  # PIL-Bild der letzten Vorschau
        self.last_error = ""

    def show_render(self, label: Label) -> None:
        render = _module("render")
        if render is None or not hasattr(render, "render"):
            self.last_image = None
            self.last_error = "render.py missing"
            self.image.setPixmap(QPixmap())
            self.image.setText(_("Preview not available: module etikettor.render is missing."))
            self.info.setText("")
            return
        try:
            img = render.render(label)
        except Exception as e:  # Renderfehler sichtbar machen, Editor läuft weiter
            self.last_image = None
            self.last_error = f"{type(e).__name__}: {e}"
            self.image.setPixmap(QPixmap())
            self.image.setText(_("Rendering error: {error}").format(error=self.last_error))
            traceback.print_exc()
            return
        self.last_image = img
        self.last_error = ""
        self._apply_pixmap()
        self.info.setText(_("{width}×{height} px · {length} mm long").format(
            width=img.width, height=img.height, length=fmt_num(img.width / 180 * 25.4)))

    def _apply_pixmap(self) -> None:
        if self.last_image is not None:
            self.image.setPixmap(preview_pixmap(self.last_image,
                                                max_height=max(40, self.scroll.viewport().height() - 20)))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        QTimer.singleShot(0, self._apply_pixmap)  # nach dem Layout der Scrollfläche


def preview_pixmap(img, max_height: int = 120, max_scale: int = 3) -> QPixmap:
    """Ganzzahlig vergrößern (scharfe Pixel); ist das Bild höher als Platz da ist, verkleinern."""
    qi = pil_to_qimage(img)
    if img.height > max_height:
        return QPixmap.fromImage(qi.scaledToHeight(max(1, max_height), Qt.SmoothTransformation))
    k = max(1, min(max_scale, max_height // max(1, img.height)))
    return QPixmap.fromImage(qi.scaled(img.width * k, img.height * k, Qt.KeepAspectRatio, Qt.FastTransformation))


# ---------------------------------------------------------------- Dialoge

class EmojiDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Insert symbol (emoji)"))
        self.result_emoji = ""
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(_("Choose an emoji (goes at the start of the text):")))
        grid = QGridLayout()
        f = QFont("Noto Color Emoji")
        f.setPointSize(16)
        for i, e in enumerate(EMOJIS):
            b = QToolButton()
            b.setText(e)
            b.setFont(f)
            b.setAutoRaise(True)
            b.setMinimumSize(40, 40)
            b.clicked.connect(lambda _=False, e=e: self._pick(e))
            grid.addWidget(b, i // 10, i % 10)
        lay.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(QLabel(_("Custom:")))
        self.free = QLineEdit()
        self.free.setPlaceholderText(_("e.g. {example}").format(example="🎧"))
        row.addWidget(self.free, 1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_("Insert"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _pick(self, e):
        self.result_emoji = e
        self.accept()

    def _ok(self):
        self.result_emoji = self.free.text().strip()
        if self.result_emoji:
            self.accept()


class StartDialog(QDialog):
    """„Startseite“: neues Label (12/24 mm), Öffnen, zuletzt geöffnete Dateien und Beispiele."""

    def __init__(self, recent: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Home"))
        self.resize(640, 420)
        self.choice: tuple = ()
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        head = QLabel("<b>{}</b>".format(_("New label")))
        left.addWidget(head)
        self.btn_new12 = QPushButton(_("{n} mm tape").format(n=12))
        self.btn_new24 = QPushButton(_("{n} mm tape").format(n=24))
        left.addWidget(self.btn_new12)
        left.addWidget(self.btn_new24)
        left.addSpacing(12)
        self.btn_open = QPushButton(_("Open …"))
        self.btn_open.setIcon(self.style().standardIcon(QStyle.SP_DialogOpenButton))
        left.addWidget(self.btn_open)
        left.addStretch(1)
        lay.addLayout(left)
        right = QVBoxLayout()
        right.addWidget(QLabel(_("<b>Recent files and examples</b> (double-click to open)")))
        self.files = QListWidget()
        for p in recent:
            if os.path.exists(p):
                it = QListWidgetItem(f"🕘 {os.path.basename(p)}")
                it.setData(Qt.UserRole, p)
                it.setToolTip(p)
                self.files.addItem(it)
        if os.path.isdir(SAMPLES_DIR):
            for n in sorted(os.listdir(SAMPLES_DIR), key=str.lower):
                if n.lower().endswith(".lbx") and not n.startswith("_"):
                    p = os.path.join(SAMPLES_DIR, n)
                    it = QListWidgetItem(f"📄 {n}")
                    it.setData(Qt.UserRole, p)
                    it.setToolTip(p)
                    self.files.addItem(it)
        right.addWidget(self.files, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Open | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Open).setText(_("Open"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self._open_selected)
        bb.rejected.connect(self.reject)
        right.addWidget(bb)
        lay.addLayout(right, 1)
        self.btn_new12.clicked.connect(lambda: self._done(("new", 12)))
        self.btn_new24.clicked.connect(lambda: self._done(("new", 24)))
        self.btn_open.clicked.connect(lambda: self._done(("dialog",)))
        self.files.itemDoubleClicked.connect(lambda it: self._done(("open", it.data(Qt.UserRole))))

    def _open_selected(self):
        it = self.files.currentItem()
        if it is not None:
            self._done(("open", it.data(Qt.UserRole)))

    def _done(self, choice):
        self.choice = choice
        self.accept()


# ---------------------------------------------------------------- Hauptfenster

def new_label(tape_mm: int = 12) -> Label:
    lb = Label(tape_mm=tape_mm)
    m_x, m_y = lb.margin_along, lb.margin_across
    h = lb.tape_width - 2 * m_y
    lb.objects.append(TextObject(box=Box(m_x, m_y, pt(30), h, name="Text1"), text="🔌 Text",
                                 font=Font(size=11 if tape_mm == 12 else 20)))
    return lb


class NotAvailable(Exception):
    """Funktion aus etikettor.inserts gibt es (noch) nicht."""


def call_insert(fn_name: str, *args, **kwargs):
    """etikettor.inserts.<fn_name>(*args) aufrufen; fehlt das Modul/die Funktion → NotAvailable."""
    try:
        mod = importlib.import_module("etikettor.inserts")
    except ImportError as e:
        raise NotAvailable(str(e)) from e
    fn = getattr(mod, fn_name, None)
    if fn is None:
        raise NotAvailable(f"etikettor.inserts.{fn_name} missing")
    try:
        return fn(*args, **kwargs)
    except NotImplementedError as e:
        raise NotAvailable(str(e) or fn_name) from e


class MainWindow(QMainWindow):
    def __init__(self, path: Optional[str] = None):
        super().__init__()
        self.path: Optional[str] = None
        from .settings import auto_cut_default
        PRINT_SETTINGS["auto_cut"] = auto_cut_default()      # Edit → Preferences
        # Undo/Redo (etikettor/undo.py): jede Änderung wird nachträglich als Schnappschuss-Schritt aufgezeichnet
        self.undo_stack = QUndoStack(self)
        self._undo_base: Label = Label()     # Stand nach dem letzten aufgezeichneten Schritt
        self._undo_seq = 0                   # neue Zusammenfassungs-Gruppe nach Mausloslassen/Auswahlwechsel
        self._restoring = False
        self._force_dirty = False
        self.label = Label()
        self.resize(1600, 900)

        self.canvas = LabelCanvas()
        self.panel = panels.ObjectPropertiesWidget(extra_tabs={
            "symbol": lambda: symbolpanel.SymbolTab(),
            "barcode": lambda: barcodedialog.BarcodeTab(),
        })
        self.etikett = LabelSettingsPanel()
        self.preview = PreviewPane()
        self.canvas_area = CanvasArea(self.canvas)

        self.left = SidePanel(self.etikett, "left", 250, PanelHeader(_("Label")))
        self.props_header = PanelHeader(_("No selection"))
        self.props = PropertiesPane(self.panel, self.props_header)
        self.right = SidePanel(self.props, "right", 340, None, scroll=False)

        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.left)
        bl.addWidget(self.canvas_area, 1)
        bl.addWidget(self.right)

        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.addWidget(body)
        self.vsplit.addWidget(self.preview)
        self.vsplit.setStretchFactor(0, 4)
        self.vsplit.setStretchFactor(1, 1)
        self.vsplit.setSizes([680, 130])
        self.vsplit.setChildrenCollapsible(False)
        self.setCentralWidget(self.vsplit)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.update_preview)

        self._make_actions()
        self._make_toolbar()
        self.canvas.changed.connect(self._on_canvas_changed)
        self.canvas.selection_changed.connect(self.props.show_object)
        self.canvas.selection_changed.connect(self._new_undo_group)
        self.canvas.interaction_finished.connect(self._new_undo_group)
        self.undo_stack.cleanChanged.connect(self._update_title)
        self.panel.object_changed.connect(self._on_object_edited)
        self.panel.delete_requested.connect(self.canvas.delete_selected)
        self.panel.insert_emoji_requested.connect(lambda: self.insert_emoji())
        self.etikett.label_changed.connect(self._on_label_edited)
        self.left.toggled.connect(self.act_left.setChecked)
        self.right.toggled.connect(self.act_right.setChecked)
        self.statusBar()

        if path:
            self.open_path(path)
        else:
            self.set_label(new_label(12), None)

    # Aktionen und Menüs -----------------------------------------------------
    def _act(self, text, slot, shortcut=None, icon=None, menu=None, checkable=False, tip=None) -> QAction:
        a = QAction(text, self)
        if icon is not None:
            a.setIcon(icon)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if checkable:
            a.setCheckable(True)
            a.toggled.connect(slot)
        else:
            a.triggered.connect(lambda _=False: slot())
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        if menu is not None:
            menu.addAction(a)
        return a

    def _make_actions(self):
        from . import icons
        st = self.style()
        mb = self.menuBar()
        m_file = mb.addMenu(_("&File"))
        m_edit = mb.addMenu(_("&Edit"))
        m_view = mb.addMenu(_("&View"))
        m_ins = mb.addMenu(_("&Insert"))
        m_fmt = mb.addMenu(_("&Format"))
        m_lay = mb.addMenu(_("&Layout"))
        m_db = mb.addMenu(_("&Database"))
        m_help = mb.addMenu(_("&Help"))
        A = self._act

        # Datei
        self.act_start = A(_("Home …"), self.show_start, None, icons.icon("home"), m_file)
        self.act_new = A(_("New …"), self.file_new, QKeySequence.New, st.standardIcon(QStyle.SP_FileIcon), m_file)
        self.act_from_template = A(_("New from template …"), self.file_new_from_template, "Ctrl+Shift+N", None, m_file)
        self.act_open = A(_("Open …"), self.file_open, QKeySequence.Open,
                          st.standardIcon(QStyle.SP_DialogOpenButton), m_file)
        self.m_recent = m_file.addMenu(_("Recent files"))
        self.m_recent.aboutToShow.connect(self._fill_recent)
        self.act_save = A(_("Save"), self.file_save, QKeySequence.Save,
                          st.standardIcon(QStyle.SP_DialogSaveButton), m_file)
        self.act_save_as = A(_("Save as …"), self.file_save_as, QKeySequence.SaveAs, None, m_file)
        A(_("Save as template …"), lambda: templatedialog.ask_save_template(self, self.label), None, None, m_file)
        m_file.addSeparator()
        self.act_print = A(_("Print …"), self.file_print, QKeySequence.Print, icons.icon("print"), m_file)
        self.act_batch = A(_("Batch print from CSV …"), self.file_batch_print, None, None, m_file)
        m_file.addSeparator()
        A(_("Quit"), self.close, QKeySequence.Quit, None, m_file)

        # Bearbeiten
        self.act_undo = A(_("Undo"), self.undo_stack.undo, QKeySequence.Undo, icons.themed("edit-undo", "undo"), m_edit)
        self.act_redo = A(_("Redo"), self.undo_stack.redo, None, icons.themed("edit-redo", "redo"), m_edit)
        self.act_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.act_undo.setEnabled(False)
        self.act_redo.setEnabled(False)
        self.undo_stack.canUndoChanged.connect(self.act_undo.setEnabled)
        self.undo_stack.canRedoChanged.connect(self.act_redo.setEnabled)
        self.undo_stack.undoTextChanged.connect(
            lambda t: self.act_undo.setText(_("Undo: {action}").format(action=t) if t else _("Undo")))
        self.undo_stack.redoTextChanged.connect(
            lambda t: self.act_redo.setText(_("Redo: {action}").format(action=t) if t else _("Redo")))
        m_edit.addSeparator()
        A(_("Select all"), self.canvas.select_all, QKeySequence.SelectAll, None, m_edit)
        self.act_delete = A(_("Delete object\tDel"), self.canvas.delete_selected, None,
                            st.standardIcon(QStyle.SP_TrashIcon), m_edit)
        m_edit.addSeparator()
        self.act_preferences = A(_("Preferences …"), self.preferences, "Ctrl+,", None, m_edit)

        # Einfügen (auch Werkzeugleiste)
        self.act_text = A(_("Text"), self.insert_text, None, icons.icon("text"), m_ins, tip=_("Insert text box"))
        self.act_frame = A(_("Frame"), lambda: self.insert_from("make_frame"), None, icons.icon("frame"), m_ins,
                           tip=_("Frame around the print area"))
        self.act_symbol = A(_("Symbol …"), self.insert_symbol, None, icons.icon("symbol"), m_ins,
                            tip=_("Insert symbol (built-in symbols, monochrome as printed)"))
        self.act_image = A(_("Image …"), self.insert_image, None, icons.icon("image"), m_ins, tip=_("Insert image"))
        self.act_line = A(_("Line"), self.insert_line, None, icons.icon("line"), m_ins, tip=_("Horizontal line"))
        self.m_shape = QMenu(_("Shape"), self)
        self.m_shape.setIcon(icons.icon("shape"))
        self.act_rect = A(_("Rectangle"), lambda: self.insert_from("make_shape", "rect"), None, None, self.m_shape)
        self.act_roundrect = A(_("Rounded rectangle"), lambda: self.insert_from("make_shape", "roundrect"), None,
                               None, self.m_shape)
        self.act_ellipse = A(_("Ellipse"), lambda: self.insert_from("make_shape", "ellipse"), None, None,
                             self.m_shape)
        m_ins.addMenu(self.m_shape)
        self.act_table = A(_("Table"), lambda: self.later(_("Table")), None, icons.icon("table"), m_ins)
        self.act_barcode = A(_("Barcode …"), self.insert_barcode_dialog, None, icons.icon("barcode"), m_ins,
                             tip=_("Insert barcode (QR code, Code 128)"))
        self.act_datetime = A(_("Date/Time"), self.insert_datetime, None, icons.icon("clock"), m_ins,
                              tip=_("Today's date as text"))
        m_ins.addSeparator()
        self.act_emoji = A(_("Emoji at start of text …"), lambda: self.insert_emoji(), None, None, m_ins,
                           tip=_("Put an emoji at the start of the selected text"))

        # Ansicht
        self.act_left = A(_("“Label” panel"), lambda c: self.left.set_expanded(c), None, None, m_view, True)
        self.act_right = A(_("“Properties” panel"), lambda c: self.right.set_expanded(c), None, None, m_view, True)
        self.act_preview = A(_("Print preview"), lambda c: self.preview.setVisible(c), None, None, m_view, True)
        self.act_rulers = A(_("Rulers"), lambda c: self.canvas_area.set_rulers_visible(c), None, None, m_view, True)
        for a in (self.act_left, self.act_right, self.act_preview, self.act_rulers):
            a.setChecked(True)
        m_view.addSeparator()
        self.act_snap = A(_("Snap to 0.5 mm grid"), lambda c: setattr(self.canvas, "snap", c), None, None, m_view, True)
        m_view.addSeparator()
        A(_("Fit"), self.canvas.fit_zoom, "Ctrl+0", None, m_view)
        A(_("Actual size (100 %)"), lambda: self.canvas.set_zoom_percent(100), "Ctrl+1", None, m_view)
        A(_("Zoom in"), lambda: self.canvas.zoom_widget.step(+1), QKeySequence.ZoomIn, None, m_view)
        A(_("Zoom out"), lambda: self.canvas.zoom_widget.step(-1), QKeySequence.ZoomOut, None, m_view)
        m_view.addSeparator()
        self.m_language = m_view.addMenu(_("Language"))
        self._make_language_menu(self.m_language)

        # Format
        g = QActionGroup(self)
        self.act_tape12 = A(_("Tape {n} mm").format(n=12), lambda c: c and self.set_tape(12), None, None, m_fmt, True)
        self.act_tape24 = A(_("Tape {n} mm").format(n=24), lambda c: c and self.set_tape(24), None, None, m_fmt, True)
        for a in (self.act_tape12, self.act_tape24):
            g.addAction(a)
        m_fmt.addSeparator()
        A(_("Bold"), lambda: self._toggle_style("btn_bold"), "Ctrl+B", None, m_fmt)
        A(_("Italic"), lambda: self._toggle_style("btn_italic"), "Ctrl+I", None, m_fmt)
        A(_("Underline"), lambda: self._toggle_style("btn_underline"), "Ctrl+U", None, m_fmt)
        m_fmt.addSeparator()
        A(_("Cut line …"), self.etikett.cut_settings, None, None, m_fmt)

        # Layout
        A(_("Center horizontally"), lambda: self.center_selected(True, False), None, None, m_lay)
        A(_("Center vertically"), lambda: self.center_selected(False, True), None, None, m_lay)
        A(_("Center on label"), lambda: self.center_selected(True, True), None, None, m_lay)

        # Datenbank
        self.act_db = A(_("Connect database …"), lambda: self.later(_("Database")), None, icons.icon("database"),
                        m_db)
        m_db.addAction(self.act_batch)

        # ?
        A(_("About Etikettor …"), self.about, None, None, m_help)

    def _make_language_menu(self, menu: QMenu) -> None:
        """View → Language: system default plus every language with translations; applies after a restart."""
        group = QActionGroup(self)
        saved = i18n.saved_language()
        self.language_actions: dict = {}
        choices = [("", _("System default"))] + [(code, i18n.LANGUAGE_NAMES.get(code, code))
                                                  for code in i18n.available_languages()]
        for code, name in choices:
            a = QAction(name, self)
            a.setCheckable(True)
            a.setData(code)
            a.setChecked(code == (saved or ""))
            a.triggered.connect(lambda checked=False, code=code: self.choose_language(code))
            group.addAction(a)
            menu.addAction(a)
            self.language_actions[code] = a

    def preferences(self, dialog_class=None) -> None:
        """Edit → Preferences …: settings shared with the command line and the MCP server (settingsdialog.py)."""
        from . import settings, settingsdialog
        dlg = (dialog_class or settingsdialog.SettingsDialog)(self, queues=list_printers())
        if dlg.exec_():
            PRINT_SETTINGS["auto_cut"] = settings.auto_cut_default()
            self.etikett.refresh_cut_info()
            a = self.language_actions.get(i18n.saved_language() or "")
            if a is not None:
                a.setChecked(True)

    def choose_language(self, code: str) -> None:
        """Store the UI language ('' = follow the system); takes effect on the next start."""
        i18n.save_language(code or None)
        a = self.language_actions.get(code)
        if a is not None:
            a.setChecked(True)
        QMessageBox.information(self, _("Language"), _("The language will change after restarting Etikettor."))

    def _make_toolbar(self):
        from . import icons
        tb = QToolBar(_("Tools"))
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(28, 28))
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        tb.setStyleSheet("QToolBar { background: white; border-bottom: 1px solid #d4d4d8; spacing: 4px; "
                         "padding: 4px 8px; } QToolButton { min-width: 58px; padding: 2px 4px; }")
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.toolbar = tb

        self.btn_start = QToolButton()
        self.btn_start.setText(_("Home"))
        self.btn_start.setIcon(icons.icon("home"))
        self.btn_start.setToolTip(_("New label, open, recent files"))
        self.btn_start.clicked.connect(self.show_start)
        m = QMenu(self.btn_start)
        m.addAction(self.act_new)
        m.addAction(self.act_from_template)
        m.addAction(self.act_open)
        m.addMenu(self.m_recent)
        m.addAction(self.act_save)
        self.btn_start.setMenu(m)
        self.btn_start.setPopupMode(QToolButton.MenuButtonPopup)
        self.btn_start.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        tb.addWidget(self.btn_start)
        a = QAction(icons.icon("print"), _("Print"), self)
        a.setToolTip(_("Print (with preview and tape confirmation)"))
        a.triggered.connect(lambda _=False: self.file_print())
        tb.addAction(a)

        def spacer():
            w = QWidget()
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            return w

        tb.addWidget(spacer())
        for act in (self.act_text, self.act_frame):
            tb.addAction(act)
        a = QAction(icons.icon("symbol"), _("Symbol"), self)
        a.setToolTip(self.act_symbol.toolTip())
        a.triggered.connect(lambda _=False: self.insert_symbol())
        tb.addAction(a)
        a = QAction(icons.icon("image"), _("Image"), self)
        a.setToolTip(_("Insert image"))
        a.triggered.connect(lambda _=False: self.insert_image())
        tb.addAction(a)
        tb.addAction(self.act_line)
        self.btn_shape = self._menu_button(_("Shape"), "shape", self.m_shape)
        tb.addWidget(self.btn_shape)
        tb.addAction(self.act_table)
        a = QAction(icons.icon("barcode"), _("Barcode"), self)
        a.setToolTip(self.act_barcode.toolTip())
        a.triggered.connect(lambda _=False: self.insert_barcode_dialog())
        tb.addAction(a)
        tb.addAction(self.act_datetime)
        tb.addWidget(spacer())
        a = QAction(icons.icon("database"), _("Database"), self)
        a.triggered.connect(lambda checked=False: self.file_batch_print())
        tb.addAction(a)

    def _menu_button(self, text, icon_name, menu) -> QToolButton:
        from . import icons
        b = QToolButton()
        b.setText(text)
        b.setIcon(icons.icon(icon_name))
        b.setMenu(menu)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        return b

    def later(self, what: str) -> None:
        QMessageBox.information(self, what, _(LATER).format(feature=what))

    def about(self) -> None:
        QMessageBox.about(self, _("About Etikettor"), _(
            "<b>Etikettor</b> – label editor for Brother P-touch printers on Linux.<br>Reads and writes "
            ".lbx files.<br>License: GPL-3.0-or-later. Brother and P-touch are trademarks of Brother "
            "Industries, Ltd.; Etikettor is an independent project."))

    # Zuletzt geöffnet ---------------------------------------------------------
    @staticmethod
    def _settings() -> QSettings:
        return QSettings("etikettor", "etikettor")

    def recent_files(self) -> list[str]:
        v = self._settings().value("recent", [])
        if isinstance(v, str):
            v = [v]
        return [p for p in (v or []) if isinstance(p, str)]

    def _add_recent(self, path: str) -> None:
        path = os.path.abspath(path)
        lst = [p for p in self.recent_files() if p != path]
        self._settings().setValue("recent", ([path] + lst)[:10])

    def _fill_recent(self) -> None:
        self.m_recent.clear()
        files = [p for p in self.recent_files() if os.path.exists(p)]
        if not files:
            a = self.m_recent.addAction(_("(none)"))
            a.setEnabled(False)
        for p in files:
            self.m_recent.addAction(os.path.basename(p), lambda p=p: self.maybe_save() and self.open_path(p))

    def show_start(self) -> None:
        dlg = StartDialog(self.recent_files(), self)
        if dlg.exec_() != QDialog.Accepted or not dlg.choice:
            return
        kind = dlg.choice[0]
        if kind == "new":
            self.file_new(dlg.choice[1])
        elif kind == "dialog":
            self.file_open()
        elif kind == "open" and self.maybe_save():
            self.open_path(dlg.choice[1])

    # Zustand --------------------------------------------------------------
    def set_label(self, label: Label, path: Optional[str]) -> None:
        self.label = label
        self.path = path
        self.undo_stack.clear()
        self.canvas.set_label(label)
        self.etikett.set_label(label)
        self.props.label = label
        self.props.show_object(None)
        # erst nach dem Aufbau: die Arbeitsfläche rundet Maße beim Anlegen der Objekte
        self._undo_base = undo.snapshot(label)
        self.dirty = False
        self._sync_tape_actions()
        self._update_title()
        self.update_preview()

    def _sync_tape_actions(self):
        (self.act_tape12 if self.label.tape_mm == 12 else self.act_tape24).setChecked(True)

    def set_tape(self, tape_mm: int) -> None:
        if self.label.tape_mm != tape_mm:
            self.etikett.tape.setCurrentIndex(0 if tape_mm == 12 else 1)

    def _update_title(self, *_args):
        name = os.path.basename(self.path) if self.path else _("Untitled")
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} – {APP_TITLE}")

    @property
    def dirty(self) -> bool:
        """Geändert seit Öffnen/Speichern: folgt dem „sauberen“ Stand des Undo-Stapels."""
        return self._force_dirty or not self.undo_stack.isClean()

    @dirty.setter
    def dirty(self, on: bool) -> None:
        self._force_dirty = bool(on)
        if not on:
            self.undo_stack.setClean()
        self._update_title()

    def mark_dirty(self, undo_text: Optional[str] = None):
        """Nach jeder Änderung am Label: als Undo-Schritt aufzeichnen, Titel und Vorschau nachziehen.
        undo_text: eigene Beschreibung (englischer Quelltext, wird übersetzt) statt der automatisch ermittelten."""
        self.record_undo(undo_text)
        self._update_title()
        self.schedule_preview()

    # Undo/Redo --------------------------------------------------------------
    def _new_undo_group(self, *_args) -> None:
        self._undo_seq += 1

    def record_undo(self, text: Optional[str] = None) -> None:
        """Änderung seit dem letzten Schritt als Undo-Schritt auf den Stapel legen (gleichartige Folgeschritte
        an derselben Auswahl werden zusammengefasst)."""
        if self._restoring:
            return
        after = undo.snapshot(self.label)
        if after == self._undo_base:
            return
        cmd = undo.make_command(self._undo_base, after, self.canvas.selected_indices(), self._undo_seq,
                                self._restore_snapshot, text)
        self._undo_base = after
        self.undo_stack.push(cmd)

    def _restore_snapshot(self, snap: Label, selection: list[int]) -> None:
        """Undo/Redo: Labelstand übernehmen, Arbeitsfläche neu aufbauen, Auswahl wiederherstellen."""
        self._restoring = True
        try:
            undo.restore_into(self.label, snap)
            self.canvas.set_label(self.label, fit=False)
            self.etikett.set_label(self.label, keep_confirmation=True)
            self.canvas.select_indices(selection)
            self.props.show_object(self.canvas.selected_object())
            self._sync_tape_actions()
            self._undo_base = undo.snapshot(self.label)
        finally:
            self._restoring = False
        self._new_undo_group()
        self._update_title()
        self.update_preview()

    def schedule_preview(self):
        self._timer.start()

    def update_preview(self):
        self._timer.stop()
        self.preview.show_render(self.label)

    def _on_canvas_changed(self):
        self.panel.refresh_geometry()
        self.etikett.refresh_length_info()
        self.mark_dirty()

    def _toggle_style(self, btn: str) -> None:
        """Strg+B/I/U: Stilknopf im Text-Reiter umschalten (nur bei ausgewähltem Text)."""
        if isinstance(self.canvas.selected_object(), TextObject) and panels.kind_of(
                self.canvas.selected_object()) == "text":
            getattr(self.panel.text_tab, btn).toggle()

    def _on_object_edited(self, obj):
        if obj is None:
            return
        # AUTOLEN: Rahmen folgt dem Text (Symbole setzt symbols.set_symbol_char schon passend zum Druckbild)
        if isinstance(obj, TextObject) and obj.control == "AUTOLEN" and panels.kind_of(obj) != "symbol":
            nat = natural_text_size(obj)
            obj.box.width = round(max(nat.width() + 1.0, 2.0), 3)
        it = self.canvas.item_for(obj)
        if it:
            it.sync_from_model()
        self.canvas.update_tape()
        self.panel.refresh_geometry()
        self.etikett.refresh_length_info()
        self.mark_dirty()

    def _on_label_edited(self):
        if self.label.tape_mm != self._undo_base.tape_mm:
            # Bandwechsel hat Objekte umgelegt (change_tape): alle Objekte und den Eigenschaften-Reiter nachziehen
            for it in self.canvas.items_by_id.values():
                it.sync_from_model()
            self.props.show_object(self.canvas.selected_object())
        self.canvas.update_tape()
        self.canvas.scene().update()
        self._sync_tape_actions()
        self.mark_dirty()

    def center_selected(self, along: bool, across: bool) -> None:
        o = self.canvas.selected_object()
        if o is None:
            self.statusBar().showMessage(_("Select an object first."), 3000)
            return
        lb = self.label
        if along:
            o.box.x = round((lb.effective_length() - o.box.width) / 2, 3)
        if across:
            o.box.y = round((lb.tape_width - o.box.height) / 2, 3)
        self._on_object_edited(o)

    # Datei ----------------------------------------------------------------
    def maybe_save(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(self, _("Save changes?"),
                                 _("The label has been modified. Save changes?"),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.file_save()
        return r == QMessageBox.Discard

    def file_new(self, tape_mm: Optional[int] = None):
        if not self.maybe_save():
            return
        if tape_mm is None:
            item, ok = QInputDialog.getItem(self, _("New label"), _("Which tape width?"), ["12 mm", "24 mm"], 0,
                                            False)
            if not ok:
                return
            tape_mm = 12 if item.startswith("12") else 24
        self.set_label(new_label(tape_mm), None)

    def file_new_from_template(self):
        if not self.maybe_save():
            return
        dlg = templatedialog.TemplateDialog(self)
        if dlg.exec_() == QDialog.Accepted and dlg.result_label() is not None:
            self.set_label(dlg.result_label(), None)

    def file_open(self):
        if not self.maybe_save():
            return
        start = os.path.dirname(self.path) if self.path else os.getcwd()
        p, _filter = QFileDialog.getOpenFileName(self, _("Open label"), start,
                                                 _("P-touch labels (*.lbx);;All files (*)"))
        if p:
            self.open_path(p)

    def open_path(self, path: str) -> bool:
        lbx = _module("lbx")
        if lbx is None or not hasattr(lbx, "load"):
            QMessageBox.warning(self, _("Cannot open"), _("Module etikettor.lbx is missing, .lbx files cannot be "
                                                          "read. An empty label is shown instead."))
            self.set_label(new_label(12), None)
            return False
        try:
            label = lbx.load(path)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, _("Error opening file"), f"{path}\n\n{type(e).__name__}: {e}")
            if not self.label.objects:
                self.set_label(new_label(12), None)
            return False
        self.set_label(label, os.path.abspath(path))
        self._add_recent(path)
        self.statusBar().showMessage(_("Opened: {path} ({n} objects)").format(path=path, n=len(label.objects)), 5000)
        self.offer_clipart_replacement()
        return True

    def offer_clipart_replacement(self) -> int:
        """Brother-Symbole (ClipartObject) gibt es unter Linux nicht: einmal fragen, ob eigene ähnliche Symbole
        sie ersetzen sollen. Liefert die Anzahl ersetzter Objekte."""
        n_clip = sum(isinstance(o, ClipartObject) for o in self.label.objects)
        if not n_clip:
            return 0
        r = QMessageBox.question(self, _("Brother symbols"), _(CLIPART_QUESTION),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r != QMessageBox.Yes:
            return 0
        n = symbols.replace_cliparts(self.label)
        if n:
            self.canvas.set_label(self.label)
            self.props.show_object(None)
            self.etikett.refresh_length_info()
            self.mark_dirty(undo.REPLACE_SYMBOLS)
            self.update_preview()
        rest = n_clip - n
        if rest:
            msg = _("{n} Brother symbol(s) replaced, {rest} without a matching substitute (placeholder).").format(
                n=n, rest=rest)
        else:
            msg = _("{n} Brother symbol(s) replaced.").format(n=n)
        self.statusBar().showMessage(msg, 8000)
        return n

    def file_save(self) -> bool:
        if not self.path:
            return self.file_save_as()
        return self.save_to(self.path)

    def file_save_as(self) -> bool:
        start = self.path or os.path.join(os.getcwd(), "Label.lbx")
        p, _filter = QFileDialog.getSaveFileName(self, _("Save label"), start, _("P-touch labels (*.lbx)"))
        if not p:
            return False
        if not p.lower().endswith(".lbx"):
            p += ".lbx"
        return self.save_to(p)

    def save_to(self, path: str) -> bool:
        lbx = _module("lbx")
        if lbx is None or not hasattr(lbx, "save"):
            QMessageBox.warning(self, _("Cannot save"), _("Module etikettor.lbx is missing."))
            return False
        try:
            lbx.save(self.label, path)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, _("Error saving file"), f"{path}\n\n{type(e).__name__}: {e}")
            return False
        self.path = os.path.abspath(path)
        self.dirty = False
        self._add_recent(path)
        self._update_title()
        self.statusBar().showMessage(_("Saved: {path}").format(path=path), 5000)
        return True

    def make_print_dialog(self, render_module=None) -> "printdialog.PrintDialog":
        """Druckdialog mit Drucker aus dem Feld „Etikett“, Autoschnitt aus PRINT_SETTINGS und der
        Bandbestätigung im Gleichlauf mit dem Warnsymbol bei „Druckmedium“ (in beide Richtungen)."""
        dlg = printdialog.PrintDialog(self.label, self, queue=self.etikett.printer_queue(),
                                      render_module=render_module, printer_status=self.etikett.printer_status,
                                      query_status=self.etikett.query_printer)
        dlg.auto_cut.setChecked(PRINT_SETTINGS.get("auto_cut", True))
        # Regel: Bandbreite vor JEDEM Druck bestätigen, daher nie vorab ankreuzen.
        dlg.confirm.toggled.connect(self.etikett.set_tape_confirmed)

        def cut_changed(on: bool) -> None:
            PRINT_SETTINGS["auto_cut"] = on
            self.etikett.refresh_cut_info()
        dlg.auto_cut.toggled.connect(cut_changed)
        return dlg

    def file_print(self):
        self.update_preview()
        dlg = self.make_print_dialog()
        dlg.exec_()

    def file_batch_print(self):
        """Datei/Datenbank → Seriendruck aus CSV: aktuelles Label als Vorlage, Druck über den normalen Druckdialog."""
        from . import batchdialog
        self.update_preview()
        start = os.path.dirname(self.path) if self.path else os.getcwd()
        batchdialog.BatchDialog(self.label, self, print_dialog_factory=self.make_print_dialog, start_dir=start).exec_()

    # Einfügen -------------------------------------------------------------
    def _free_x(self) -> float:
        lb = self.label
        end = max((o.box.x + o.box.width for o in lb.objects), default=lb.margin_along)
        return max(end + pt(1), lb.margin_along) if lb.objects else lb.margin_along

    def _next_name(self, prefix: str) -> str:
        used = {o.box.name for o in self.label.objects}
        n = 1
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    def add_object(self, o):
        """Neues Modellobjekt ins Label, auf die Arbeitsfläche, auswählen."""
        if o not in self.label.objects:
            self.label.objects.append(o)
        self.canvas.add_object(o)
        self.props.show_object(o)
        self.mark_dirty()
        return o

    def insert_from(self, fn_name: str, *args, **kwargs):
        """Objekt über etikettor.inserts erzeugen (Rahmen, Form, Barcode, Datum)."""
        try:
            o = call_insert(fn_name, self.label, *args, **kwargs)
        except NotAvailable:
            QMessageBox.information(self, _("Insert"), _("This function is not available yet."))
            return None
        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, _("Insert"), _("Error: {error}").format(error=f"{type(e).__name__}: {e}"))
            return None
        if o is None:
            return None
        return self.add_object(o)

    def insert_barcode_dialog(self):
        """Knopf „Barcode“: Protokoll wählen (QR-Code vorn), Daten eingeben, einfügen und auswählen."""
        try:
            o = barcodedialog.insert_barcode_flow(self, self.label)
        except Exception as e:
            traceback.print_exc()
            QMessageBox.critical(self, _("Barcode"), _("Error: {error}").format(error=f"{type(e).__name__}: {e}"))
            return None
        return self.add_object(o) if o is not None else None

    def insert_barcode(self, kind: str, data: str):
        """Barcode ohne Dialog einfügen (z. B. aus Skripten)."""
        return self.insert_from("make_barcode", data.strip(), kind)

    def insert_symbol(self, char: Optional[str] = None):
        """Knopf „Symbol“: Symbol wählen, als eigenes Objekt (Druckbereichshöhe) hinten anfügen, auswählen."""
        if not char:
            char = symbolpanel.SymbolPicker.get_symbol(self, None)
            if not char:
                return None
        return self.add_object(symbols.make_symbol(self.label, char))

    def insert_datetime(self, fmt: str = "%d.%m.%Y"):
        return self.insert_from("make_datetime", fmt=fmt)

    def insert_line(self) -> LineObject:
        lb = self.label
        h = pt(2)
        o = LineObject(box=Box(self._free_x(), round((lb.tape_width - h) / 2, 3), round(pt(20), 3), round(h, 3),
                               name=self._next_name("Line")), width=0.75)
        return self.add_object(o)

    def insert_text(self) -> TextObject:
        lb = self.label
        h = lb.tape_width - 2 * lb.margin_across
        font = panels.default_font()
        if lb.tape_mm == 24 and not panels._settings().contains("default_font/size"):
            font.size = 20.0          # ohne eigene Vorgabe: auf 24 mm Band größer
        o = TextObject(box=Box(self._free_x(), lb.margin_across, pt(25), h, name=self._next_name("Text")),
                       text="Text", font=font)
        self.add_object(o)
        self.panel.text_tab.text.setFocus()
        self.panel.text_tab.text.selectAll()
        return o

    def insert_emoji(self, emoji: Optional[str] = None):
        """Emoji an den Textanfang des gewählten Textes (Regel: Emoji immer vorne)."""
        if not emoji:
            dlg = EmojiDialog(self)
            if dlg.exec_() != QDialog.Accepted or not dlg.result_emoji:
                return
            emoji = dlg.result_emoji
        o = self.canvas.selected_object()
        if not isinstance(o, TextObject):
            o = next((x for x in self.label.objects if isinstance(x, TextObject)), None)
            if o is None:
                o = self.insert_text()
                o.text = ""
            self.canvas.select_object(o)
        add = emoji + " "
        if o.text.startswith(add):
            return
        o.text = add + o.text
        if o.runs:
            o.runs[0].length += len(add)
        fix_runs(o)
        self.props.show_object(o)
        self._on_object_edited(o)

    def insert_image(self, path: Optional[str] = None):
        if not path:
            path, _filter = QFileDialog.getOpenFileName(self, _("Insert image"), os.getcwd(),
                                                        _("Images (*.png *.jpg *.jpeg *.bmp);;All files (*)"))
            if not path:
                return None
        try:
            from PIL import Image
            with Image.open(path) as im:
                im.load()
                w, h = im.size
                if im.mode not in ("L", "LA", "RGB", "RGBA", "1"):
                    im = im.convert("RGBA")
                buf = io.BytesIO()
                im.save(buf, "PNG")
        except Exception as e:
            QMessageBox.critical(self, _("Insert image"), _("Cannot read image:\n{error}").format(error=e))
            return None
        lb = self.label
        bh = lb.tape_width - 2 * lb.margin_across
        bw = bh * w / max(h, 1)
        o = ImageObject(box=Box(self._free_x(), lb.margin_across, round(bw, 3), round(bh, 3),
                                name=self._next_name("Image")),
                        png=buf.getvalue(), original_name=os.path.basename(path))
        return self.add_object(o)

    # Fenster --------------------------------------------------------------
    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self.canvas.fit_zoom)

    def closeEvent(self, ev):
        if self.maybe_save():
            ev.accept()
        else:
            ev.ignore()


def setup_language(app: QApplication, code: Optional[str] = None) -> str:
    """Load the UI language (default: i18n.choose_language()) and Qt's own translations for standard
    dialogs/buttons (qtbase_<lang>.qm, if installed). Call after creating the QApplication, before any window."""
    lang = i18n.set_language(code)
    QLocale.setDefault(QLocale(lang))          # number format in spin boxes follows the UI language (65.8 / 65,8)
    for old in getattr(app, "_etikettor_translators", []):
        app.removeTranslator(old)
    app._etikettor_translators = []
    if lang != i18n.SOURCE_LANGUAGE:
        path = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
        for base in ("qtbase", "qt"):
            tr = QTranslator(app)
            if tr.load(QLocale(lang), base, "_", path):
                app.installTranslator(tr)
                app._etikettor_translators.append(tr)
                break
    return lang


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    setup_language(app)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_NAME)
    icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "etikettor.svg")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    path = argv[1] if len(argv) > 1 else None
    w = MainWindow(path)
    w.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
