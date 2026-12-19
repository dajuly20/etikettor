# SPDX-License-Identifier: GPL-3.0-or-later
"""Symbol-Auswahl für den Editor: Reiter „Symbol“ im rechten Feld und Dialog „Symbol einfügen“.

Aufbau angelehnt an die Symbol-Auswahl von P-touch Editor (eigene Umsetzung): Kategorie-Auswahl, darunter
ein großes Raster aus Knöpfen, gruppiert unter Überschriften. Die Knöpfe zeigen das Symbol so, wie render.py es druckt
(einfarbig, gleiche Schriften). Katalog: symbols.CATEGORIES (eigene Bibliothek aus Unicode-Zeichen).

    tab = SymbolTab();  tab.set_target(obj, label);  tab.changed.connect(...)
        Klick auf ein Symbol ersetzt das Zeichen des gewählten Symbol-Objekts (obj wird direkt geändert).
    ch = SymbolPicker.get_symbol(parent)       -> Zeichen oder None
        dann: o = symbols.make_symbol(label, ch); label.objects.append(o)

Oben im Raster stehen „Favoriten“ und „Zuletzt benutzt“ (symbols.favorites()/recent(), in QSettings gespeichert).
Rechtsklick auf ein Symbol: zu den Favoriten hinzufügen / daraus entfernen. Gewählte Symbole (Dialog und Reiter)
landen über symbols.note_used() in „Zuletzt benutzt“.
"""
from __future__ import annotations

from typing import Optional

from PIL import ImageOps
from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget, QFrame)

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
    favorites_changed = pyqtSignal()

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

    def set_sections(self, sections: list, quick: int = 0) -> None:
        """sections: [(Überschrift, [(Zeichen, Quellname), …]) oder (Überschrift, Liste, Text bei leerer Liste)];
        Überschrift schon übersetzt, Namen über _(). Die ersten `quick` Abschnitte (Favoriten, zuletzt benutzt)
        lassen sich mit replace_quick() einzeln austauschen."""
        while self.lay.count():
            it = self.lay.takeAt(0)
            self._drop(it.widget())
        self.sections = []
        for sec in sections:
            head, box, grid, btns = self._build_section(*sec)
            self.lay.addWidget(head)
            self.lay.addWidget(box)
            self.sections.append((sec[0], head, grid, btns))
        self.lay.addStretch(1)
        self.n_quick = min(quick, len(self.sections))
        self._finish()

    def replace_quick(self, sections: list) -> None:
        """Nur die oberen Schnell-Abschnitte neu aufbauen (Kategorien bleiben stehen, kein Neuaufbau des Rasters)."""
        for _i in range(2 * getattr(self, "n_quick", 0)):
            it = self.lay.takeAt(0)
            self._drop(it.widget())
        new = []
        for pos, sec in enumerate(sections):
            head, box, grid, btns = self._build_section(*sec)
            self.lay.insertWidget(2 * pos, head)
            self.lay.insertWidget(2 * pos + 1, box)
            new.append((sec[0], head, grid, btns))
        self.sections = new + self.sections[getattr(self, "n_quick", 0):]
        self.n_quick = len(new)
        self._finish()

    @staticmethod
    def _drop(w) -> None:
        if w is not None:         # sofort weg (deleteLater allein läuft erst in der Ereignisschleife)
            w.hide()
            w.setParent(None)
            w.deleteLater()

    def _finish(self) -> None:
        self.buttons = {}
        for _t, _h, _g, btns in self.sections:
            for b in btns:
                self.buttons.setdefault(b.property("symbol"), []).append(b)
        self._cols = 0
        self._relayout()
        self.set_current(self.current)

    def _build_section(self, title: str, items, empty_text: Optional[str] = None):
        head = QLabel(title)
        head.setStyleSheet("color: #3f3f46; font-size: 9pt; padding-top: 6px;")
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
            cp = " ".join(f"U+{ord(c):04X}" for c in ch if c not in "\ufe0f\ufe0e")
            shown = _(name)
            b.setToolTip(f"{shown}  ({cp})")
            b.setProperty("symbol", ch)
            b.setProperty("symbol_name", shown)
            b.clicked.connect(lambda _=False, c=ch: self._clicked(c))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, c=ch, btn=b: self._context_menu(c, btn, pos))
            btns.append(b)
        if not items:
            empty = QLabel(empty_text or _("Nothing found."))
            empty.setWordWrap(True)
            empty.setStyleSheet("color: #71717a;")
            grid.addWidget(empty, 0, 0)
        return head, box, grid, btns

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

    # -- Favoriten (Kontextmenü)
    def context_menu_for(self, ch: str) -> QMenu:
        """Menü für ein Symbol: „Zu Favoriten hinzufügen“ bzw. „Aus Favoriten entfernen“."""
        menu = QMenu(self)
        if S.is_favorite(ch):
            act = menu.addAction(_("Remove from favorites"))
        else:
            act = menu.addAction(_("Add to favorites"))
        act.triggered.connect(lambda _=False, c=ch: self.toggle_favorite(c))
        return menu

    def _context_menu(self, ch: str, btn: QToolButton, pos) -> None:
        menu = self.context_menu_for(ch)
        menu.exec_(btn.mapToGlobal(pos))
        menu.deleteLater()

    def toggle_favorite(self, ch: str) -> bool:
        """Favorit umschalten; liefert, ob das Symbol danach Favorit ist."""
        if S.is_favorite(ch):
            S.remove_favorite(ch)
            on = False
        else:
            S.add_favorite(ch)
            on = True
        # Neuaufbau erst nach dem Menü/Signal des (dann gelöschten) Knopfs
        QTimer.singleShot(0, self.favorites_changed.emit)
        return on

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
        self.grid.favorites_changed.connect(self.refresh_quick)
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
        self._show_all()

    @staticmethod
    def _category_sections():
        return [(_(name), items) for name, items in S.CATEGORIES]

    @staticmethod
    def quick_sections() -> list:
        """Favoriten und zuletzt benutzte Symbole (oberhalb der Kategorien)."""
        def named(chars):
            return [(c, S.symbol_name(c)) for c in chars]
        out = [(_("Favorites"), named(S.favorites()), _("Right-click a symbol to add it to the favorites."))]
        rec = S.recent()
        if rec:
            out.append((_("Recently used"), named(rec)))
        return out

    def _show_all(self) -> None:
        self._quick_state = (S.favorites(), S.recent())
        quick = self.quick_sections()
        self.grid.set_sections(quick + self._category_sections(), quick=len(quick))

    def _searching(self) -> bool:
        return self.search_edit is not None and bool(self.search_edit.text().strip())

    def refresh_quick(self, force: bool = True) -> None:
        """Favoriten/zuletzt benutzt neu aufbauen (Scrollposition bleibt); force=False: nur wenn sich etwas änderte."""
        if self._searching():
            return
        if not force and getattr(self, "_quick_state", None) == (S.favorites(), S.recent()):
            return
        self._quick_state = (S.favorites(), S.recent())
        sb = self.scroll.verticalScrollBar()
        pos, width = sb.value(), max(self.grid.width(), 1)
        before = self.grid.heightForWidth(width)
        self.grid.replace_quick(self.quick_sections())
        if pos > 0:
            # Inhalt oberhalb wurde höher/niedriger: so verschieben, dass dieselben Symbole sichtbar bleiben
            self._restore_pos = pos + self.grid.heightForWidth(width) - before
            QTimer.singleShot(0, self._restore_scroll)

    def _restore_scroll(self) -> None:
        pos, self._restore_pos = getattr(self, "_restore_pos", None), None
        if pos is not None:
            self.scroll.verticalScrollBar().setValue(pos)

    def sizeHint(self):                   # noqa: N802
        return QSize(320, 560)

    def _on_category(self, idx: int) -> None:
        if idx < 0 or (self.search_edit is not None and self.search_edit.text().strip()):
            return
        QTimer.singleShot(0, lambda: self._scroll_to_category(idx))

    def _scroll_to_category(self, idx: int, tries: int = 3) -> None:
        self._restore_pos = None          # Kategorie-Wahl gewinnt gegen ein ausstehendes Wiederherstellen
        head = self.grid.heading(_(S.CATEGORIES[idx][0]))   # erst jetzt suchen: Raster evtl. neu aufgebaut
        if head is None:
            return
        if self.grid.isVisible() and not head.isVisible() and tries > 0:
            # frisch aufgebautes Raster: Kinder werden erst in der Ereignisschleife gezeigt und gelayoutet
            QTimer.singleShot(0, lambda: self._scroll_to_category(idx, tries - 1))
            return
        self.grid.layout().activate()
        self.scroll.verticalScrollBar().setValue(head.y())

    def _on_search(self, text: str) -> None:
        q = text.strip()
        if q:
            res = S.search(q)
            self.grid.set_sections([(_("Search results ({n})").format(n=len(res)), res)])
            self.combo.setEnabled(False)
        else:
            self._show_all()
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
                    btn = self.grid.buttons.get(ch, [None])[-1]       # Knopf in der Kategorie (nach Favoriten)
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
        self.browser.refresh_quick(force=False)       # z. B. nach „Symbol einfügen“ im Dialog
        self.browser.set_current(self.obj.text if self.obj is not None else None)

    def _picked(self, ch: str) -> None:
        if self.obj is None or ch == self.obj.text:
            return
        S.set_symbol_char(self.obj, ch)
        S.note_used(ch)
        self.changed.emit()
        QTimer.singleShot(0, lambda: self.browser.refresh_quick(force=False))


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
        S.note_used(ch)
        self.accept()

    @classmethod
    def get_symbol(cls, parent=None, current: Optional[str] = None) -> Optional[str]:
        dlg = cls(parent, current)
        if dlg.exec_() == QDialog.Accepted:
            return dlg.chosen
        return None
