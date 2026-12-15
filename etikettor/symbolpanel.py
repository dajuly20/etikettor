# SPDX-License-Identifier: GPL-3.0-or-later
"""Symbol-Auswahl für den Editor: Reiter „Symbol“ im rechten Feld und Dialog „Symbol einfügen“.

Aufbau angelehnt an die Symbol-Auswahl von P-touch Editor (eigene Umsetzung): Kategorie-Auswahl, darunter
ein großes Raster aus Knöpfen, gruppiert unter Überschriften. Die Knöpfe zeigen das Symbol so, wie render.py es druckt
(einfarbig, gleiche Schriften). Katalog: symbols.CATEGORIES (eigene Bibliothek aus Unicode-Zeichen).

    tab = SymbolTab();  tab.set_target(obj, label);  tab.changed.connect(...)
        Klick auf ein Symbol ersetzt das Zeichen des gewählten Symbol-Objekts (obj wird direkt geändert).
    ch = SymbolPicker.get_symbol(parent)       -> Zeichen oder None
        dann: o = symbols.make_symbol(label, ch); label.objects.append(o)
"""
from __future__ import annotations

from typing import Optional

from PIL import ImageOps
from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget, QFrame)

from . import symbols as S
from .i18n import _
from .model import Box, Font, TextObject

ICON_PX = 30            # Symbolgröße im Knopf
BUTTON_PX = 40          # Knopfgröße
GAP_PX = 2

_IMG_CACHE: dict[tuple[str, int], QImage] = {}


def symbol_image(char: str, px: int = ICON_PX) -> QImage:
    """Symbol wie gedruckt (render.py, Schwelle 128), auf Tinte zugeschnitten und in px×px eingepasst."""
    key = (char, px)
    img = _IMG_CACHE.get(key)
    if img is not None:
        return img
    from . import render as R
    o = TextObject(box=Box(0, 0, 1, 1), text=char, font=Font(name=S.font_name_for(char), size=40), shrink=False)
    laid, wpx = R._layout_text(o, R.DPI, 1, 1)
    w, h = max(1, round(max(wpx, laid.width)) + 4), max(1, round(laid.height) + 4)
    tile = R._draw_text(o, R.DPI, w, h, laid).point(lambda v: 0 if v < 128 else 255)
    bbox = ImageOps.invert(tile).getbbox()
    if bbox:
        tile = tile.crop(bbox)
    tile = tile.convert("RGBA")
    # weiß -> durchsichtig, damit Hover-/Auswahlfarbe des Knopfs durchscheint
    alpha = ImageOps.invert(tile.convert("L"))
    tile = tile.convert("RGB").convert("RGBA")
    tile.putalpha(alpha)
    data = tile.tobytes("raw", "RGBA")
    q = QImage(data, tile.width, tile.height, 4 * tile.width, QImage.Format_RGBA8888).copy()
    q = q.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    from PyQt5.QtGui import QPainter
    p = QPainter(out)
    p.drawImage((px - q.width()) // 2, (px - q.height()) // 2, q)
    p.end()
    _IMG_CACHE[key] = out
    return out


BUTTON_CSS = """
QToolButton { border: 1px solid transparent; border-radius: 3px; background: white; }
QToolButton:hover { border: 1px solid #9ec5f0; background: #eef5fd; }
QToolButton:checked { border: 1px solid #2563be; background: #d6e7fb; }
"""


class SymbolGrid(QWidget):
    """Raster aus Symbolknöpfen mit Überschriften je Abschnitt; Spaltenzahl folgt der Breite."""

    picked = pyqtSignal(str)

    def __init__(self, parent=None, button_px: int = BUTTON_PX, icon_px: int = ICON_PX):
        super().__init__(parent)
        self.button_px, self.icon_px = button_px, icon_px
        self.setStyleSheet(BUTTON_CSS)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(6, 4, 6, 6)
        self.lay.setSpacing(4)
        self.sections: list[tuple[str, QLabel, QGridLayout, list[QToolButton]]] = []
        self.buttons: dict[str, list[QToolButton]] = {}
        self._cols = 0
        self.current: Optional[str] = None
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def set_sections(self, sections: list[tuple[str, list[tuple[str, str]]]]) -> None:
        """sections: [(Überschrift, [(Zeichen, Quellname), …])]; Überschrift schon übersetzt, Namen über _()."""
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget()
            if w is not None:         # sofort weg (deleteLater allein läuft erst in der Ereignisschleife)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.sections, self.buttons = [], {}
        for title, items in sections:
            head = QLabel(title)
            head.setStyleSheet("color: #3f3f46; font-size: 9pt; padding-top: 6px;")
            self.lay.addWidget(head)
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(GAP_PX)
            grid.setVerticalSpacing(GAP_PX)
            grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            btns = []
            for ch, name in items:
                b = QToolButton()
                b.setCheckable(True)
                b.setFixedSize(self.button_px, self.button_px)
                b.setIconSize(QSize(self.icon_px, self.icon_px))
                b.setIcon(QIcon(QPixmap.fromImage(symbol_image(ch, self.icon_px))))
                cp = " ".join(f"U+{ord(c):04X}" for c in ch if c not in "️︎")
                shown = _(name)
                b.setToolTip(f"{shown}  ({cp})")
                b.setProperty("symbol", ch)
                b.setProperty("symbol_name", shown)
                b.clicked.connect(lambda _=False, c=ch: self._clicked(c))
                btns.append(b)
                self.buttons.setdefault(ch, []).append(b)
            if not items:
                empty = QLabel(_("Nothing found."))
                empty.setStyleSheet("color: #71717a;")
                grid.addWidget(empty, 0, 0)
            self.lay.addWidget(box)
            self.sections.append((title, head, grid, btns))
        self.lay.addStretch(1)
        self._cols = 0
        self._relayout()
        self.set_current(self.current)

    def _columns(self) -> int:
        w = self.width() - 12
        return max(1, (w + GAP_PX) // (self.button_px + GAP_PX))

    def _relayout(self) -> None:
        cols = self._columns()
        if cols == self._cols:
            return
        self._cols = cols
        for _t, _h, grid, btns in self.sections:
            for b in btns:
                grid.removeWidget(b)
            for i, b in enumerate(btns):
                grid.addWidget(b, i // cols, i % cols)
        self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    def heightForWidth(self, w):          # noqa: N802 (Qt)
        cols = max(1, (w - 12 + GAP_PX) // (self.button_px + GAP_PX))
        h = 10
        for _t, head, _g, btns in self.sections:
            rows = max(1, -(-len(btns) // cols))
            h += head.sizeHint().height() + 4 + rows * (self.button_px + GAP_PX) + 4
        return h

    def hasHeightForWidth(self):          # noqa: N802
        return True

    def sizeHint(self):                   # noqa: N802
        w = 5 * (self.button_px + GAP_PX) + 12
        return QSize(w, self.heightForWidth(max(self.width(), w)))

    def minimumSizeHint(self):            # noqa: N802
        return QSize(self.button_px + 12, self.heightForWidth(max(self.width(), self.button_px + 12)))

    def _clicked(self, ch: str) -> None:
        self.set_current(ch)
        self.picked.emit(ch)

    def set_current(self, ch: Optional[str]) -> None:
        self.current = ch
        for c, bl in self.buttons.items():
            for b in bl:
                b.setChecked(c == ch)

    def heading(self, title: str) -> Optional[QLabel]:
        for t, head, _g, _b in self.sections:
            if t == title:
                return head
        return None


class SymbolBrowser(QWidget):
    """Kategorie-Auswahl (+ optional Suche) und scrollbares Symbolraster."""

    picked = pyqtSignal(str)

    def __init__(self, parent=None, with_search: bool = False, button_px: int = BUTTON_PX, icon_px: int = ICON_PX):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.search_edit: Optional[QLineEdit] = None
        if with_search:
            self.search_edit = QLineEdit()
            self.search_edit.setPlaceholderText(_("Search… (e.g. arrow, laptop, wine, warning)"))
            self.search_edit.setClearButtonEnabled(True)
            self.search_edit.textChanged.connect(self._on_search)
            lay.addWidget(self.search_edit)
        cat_head = QLabel(_("▾ Category"))
        cat_head.setStyleSheet("font-weight: bold;")
        lay.addWidget(cat_head)
        self.combo = QComboBox()
        for name, items in S.CATEGORIES:
            self.combo.addItem(_(name))
        self.combo.currentIndexChanged.connect(self._on_category)
        lay.addWidget(self.combo)
        self.grid = SymbolGrid(button_px=button_px, icon_px=icon_px)
        self.grid.picked.connect(self.picked)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.grid)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.StyledPanel)
        self.scroll.setStyleSheet("QScrollArea { background: white; border: 1px solid #e4e4e7; }"
                                  "QScrollArea > QWidget > QWidget { background: white; }")
        self.scroll.setMinimumHeight(260)
        self.scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay.addWidget(self.scroll, 1)
        self.grid.set_sections(self._category_sections())

    @staticmethod
    def _category_sections():
        return [(_(name), items) for name, items in S.CATEGORIES]

    def sizeHint(self):                   # noqa: N802
        return QSize(320, 560)

    def _on_category(self, idx: int) -> None:
        if idx < 0 or (self.search_edit is not None and self.search_edit.text().strip()):
            return
        head = self.grid.heading(_(S.CATEGORIES[idx][0]))
        if head is not None:
            QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(head.y()))

    def _on_search(self, text: str) -> None:
        q = text.strip()
        if q:
            res = S.search(q)
            self.grid.set_sections([(_("Search results ({n})").format(n=len(res)), res)])
            self.combo.setEnabled(False)
        else:
            self.grid.set_sections(self._category_sections())
            self.combo.setEnabled(True)
        self.scroll.verticalScrollBar().setValue(0)

    def set_current(self, ch: Optional[str]) -> None:
        self.grid.set_current(ch)
        if ch:
            for i, (_cat, items) in enumerate(S.CATEGORIES):
                if any(c == ch for c, _n in items):
                    self.combo.blockSignals(True)
                    self.combo.setCurrentIndex(i)
                    self.combo.blockSignals(False)
                    btn = self.grid.buttons.get(ch, [None])[0]
                    if btn is not None:
                        QTimer.singleShot(0, lambda b=btn: self.scroll.ensureWidgetVisible(b, 0, 40))
                    break


class SymbolTab(QWidget):
    """Reiter „Symbol“ im rechten Feld: Klick ersetzt das Zeichen des gewählten Symbol-Objekts."""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        self.browser = SymbolBrowser(with_search=False)
        self.browser.picked.connect(self._picked)
        lay.addWidget(self.browser, 1)
        self.obj: Optional[TextObject] = None
        self.label = None
        self.setEnabled(False)

    def set_target(self, obj, label=None) -> None:
        """obj: Symbol-TextObject (siehe symbols.is_symbol) oder None."""
        self.obj = obj if isinstance(obj, TextObject) else None
        self.label = label
        self.setEnabled(self.obj is not None)
        self.browser.set_current(self.obj.text if self.obj is not None else None)

    def _picked(self, ch: str) -> None:
        if self.obj is None or ch == self.obj.text:
            return
        S.set_symbol_char(self.obj, ch)
        self.changed.emit()


class SymbolPicker(QDialog):
    """Dialog „Symbol einfügen“: Suche, Kategorie, Raster. Ein Klick wählt und schließt."""

    def __init__(self, parent=None, current: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle(_("Insert symbol"))
        self.chosen: Optional[str] = None
        lay = QVBoxLayout(self)
        self.browser = SymbolBrowser(with_search=True, button_px=44, icon_px=34)
        self.browser.picked.connect(self._picked)
        lay.addWidget(self.browser, 1)
        row = QHBoxLayout()
        self.hint = QLabel(_("Click a symbol to insert it. It prints exactly like this (single colour)."))
        self.hint.setStyleSheet("color: #52525b;")
        row.addWidget(self.hint, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        lay.addLayout(row)
        self.resize(600, 620)
        if current:
            self.browser.set_current(current)
        if self.browser.search_edit is not None:
            self.browser.search_edit.setFocus()

    def _picked(self, ch: str) -> None:
        self.chosen = ch
        self.accept()

    @classmethod
    def get_symbol(cls, parent=None, current: Optional[str] = None) -> Optional[str]:
        dlg = cls(parent, current)
        if dlg.exec_() == QDialog.Accepted:
            return dlg.chosen
        return None
