# SPDX-License-Identifier: GPL-3.0-or-later
"""Eigenschaften-Reiter für die rechte Leiste (eigener Code).

Aufbau angelehnt an das gewohnte Programm (Reiter „Text | Layout | Mehr“ bzw. „Bild | Layout | Mehr“),
gezeichnet und formuliert in unserem eigenen Stil; keine fremden Grafiken.

Gemeinsame Schnittstelle aller Reiter (auch der Symbol-/Barcode-Reiter anderer Module):
    set_target(obj, label)      Objekt + Label anzeigen (obj None = leer)
    changed = pyqtSignal()      nach jeder Änderung am Modellobjekt (in place)

Klassen:
    TextTab, ImageTab, LayoutTab, MehrTab   einzelne Reiter
    ObjectPropertiesWidget                  Reiterkopf + Seiten, Auswahl je Objektart (kind_of)

Formatierung wie bisher im Editor: Schrift/Größe/Stil gelten für den ganzen Text und heben die Formatierung
je Abschnitt (runs) auf (Hinweis inline); reine Textänderungen behalten die Abschnitte und passen ihre Längen an.
"""
from __future__ import annotations

import io
import os
from typing import Callable, Optional

from PyQt5.QtCore import QPointF, QRectF, QSettings, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                             QSlider, QStackedWidget, QStyle, QTabBar, QToolButton, QVBoxLayout, QWidget)

from .i18n import N_, _
from .model import PT_PER_MM, Font, ImageObject, Run, TextObject

ACCENT = QColor(37, 99, 190)
FONT_CHOICES = ["Helsinki", "Liberation Sans", "Noto Sans", "DejaVu Sans", "Impact", "Arial",
                "Segoe UI Emoji", "Liberation Serif", "Liberation Mono"]
FONT_SIZES = [5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 28, 32, 36, 42, 48, 56, 64, 72]
# Font style names (OpenType subfamily names); source strings for _(), shown translated in the style combo.
STYLES = [(N_("Regular"), False, False), (N_("Bold"), True, False), (N_("Italic"), False, True),
          (N_("Bold Italic"), True, True)]
PANEL_WIDTH = 340        # Breite der rechten Leiste im Editor; der Text-Reiter muss ohne Querscrollen hineinpassen
H_ALIGNS = [("LEFT", N_("Align left")), ("CENTER", N_("Align center")), ("RIGHT", N_("Align right")),
            ("JUSTIFY", N_("Justify"))]
V_ALIGNS = [("TOP", N_("Align top")), ("CENTER", N_("Align middle")), ("BOTTOM", N_("Align bottom"))]
ANGLES = [0, 90, 180, 270]
SETTINGS_ORG = SETTINGS_APP = "etikettor"


# ---------------------------------------------------------------- Hilfen

def mm(v: float) -> float:
    return v / PT_PER_MM


def pt(v: float) -> float:
    return v * PT_PER_MM


def fix_runs(obj: TextObject) -> None:
    """Abschnittslängen an geänderten Text anpassen (Summe = Textlänge). Wie editor.fix_runs."""
    if not obj.runs:
        return
    rest = len(obj.text)
    new: list[Run] = []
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


def kind_of(obj) -> str:
    """Objektart für die Reiterwahl: text, symbol, image, barcode, clipart, line, frame, shape …"""
    if obj is None:
        return ""
    if isinstance(obj, TextObject) and (obj.box.name or "").startswith("Symbol"):
        return "symbol"
    return getattr(obj, "kind", type(obj).__name__.lower())


def _settings() -> QSettings:
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def default_font() -> Font:
    """Standardschrift für neue Texte (gesetzt mit „Als Standard festlegen“), sonst Font()."""
    s = _settings()
    f = Font()
    try:
        f.name = str(s.value("default_font/name", f.name))
        f.size = float(s.value("default_font/size", f.size))
        for k in ("bold", "italic", "underline"):
            v = s.value(f"default_font/{k}", getattr(f, k))
            setattr(f, k, v in (True, "true", "1", 1))
    except (TypeError, ValueError):
        return Font()
    return f


def save_default_font(f: Font) -> None:
    s = _settings()
    s.setValue("default_font/name", f.name)
    s.setValue("default_font/size", float(f.size))
    for k in ("bold", "italic", "underline"):
        s.setValue(f"default_font/{k}", bool(getattr(f, k)))
    s.sync()


# ---------------------------------------------------------------- eigene kleine Symbole (QPainter)

def _draw_icon(name: str, size: int = 24, color: QColor = ACCENT) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 24.0, size / 24.0)
    pen = QPen(color, 2.0)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    lines = {
        "h_LEFT": [(4, 16), (4, 10), (4, 16), (4, 12)],
        "h_CENTER": [(4, 16), (7, 10), (4, 16), (6, 12)],
        "h_RIGHT": [(4, 16), (10, 10), (4, 16), (8, 12)],
        "h_JUSTIFY": [(4, 16), (4, 16), (4, 16), (4, 16)],
    }
    if name in lines:
        for i, (x0, w) in enumerate(lines[name]):
            y = 6 + i * 4
            p.drawLine(QPointF(x0, y), QPointF(x0 + w, y))
    elif name.startswith("v_"):
        y0 = {"v_TOP": 5, "v_CENTER": 10, "v_BOTTOM": 15}[name]
        thin = QPen(QColor(150, 150, 160), 1.0)
        p.setPen(thin)
        p.drawRect(QRectF(3, 3, 18, 18))
        p.setPen(pen)
        p.drawLine(QPointF(7, y0), QPointF(17, y0))
        p.drawLine(QPointF(7, y0 + 4), QPointF(17, y0 + 4))
    elif name in ("dir_h", "dir_v"):
        p.drawRoundedRect(QRectF(2.5, 2.5, 19, 19), 2, 2)
        f = QFont("DejaVu Sans")
        f.setPixelSize(9)
        f.setBold(True)
        p.setFont(f)
        if name == "dir_h":
            p.drawText(QRectF(3, 5, 10, 14), Qt.AlignCenter, "A")
            p.drawLine(QPointF(13, 12), QPointF(19, 12))
            p.drawPolyline(QPolygonF([QPointF(16.5, 9.5), QPointF(19, 12), QPointF(16.5, 14.5)]))
        else:
            p.drawText(QRectF(7, 2, 10, 11), Qt.AlignCenter, "A")
            p.drawLine(QPointF(12, 13), QPointF(12, 19))
            p.drawPolyline(QPolygonF([QPointF(9.5, 16.5), QPointF(12, 19), QPointF(14.5, 16.5)]))
    elif name in ("grow", "shrink"):
        f = QFont("DejaVu Sans")
        f.setPixelSize(15 if name == "grow" else 12)
        p.setFont(f)
        p.drawText(QRectF(1, 5, 15, 18), Qt.AlignCenter, "A")
        if name == "grow":
            p.drawPolyline(QPolygonF([QPointF(16, 8), QPointF(19, 4), QPointF(22, 8)]))
        else:
            p.drawPolyline(QPolygonF([QPointF(16, 4), QPointF(19, 8), QPointF(22, 4)]))
    elif name in ("center_h", "center_v"):
        thin = QPen(QColor(150, 150, 160), 1.0, Qt.DashLine)
        p.setPen(thin)
        if name == "center_h":
            p.drawLine(QPointF(12, 2), QPointF(12, 22))
            p.setPen(pen)
            p.drawRect(QRectF(6, 7, 12, 10))
        else:
            p.drawLine(QPointF(2, 12), QPointF(22, 12))
            p.setPen(pen)
            p.drawRect(QRectF(7, 6, 10, 12))
    p.end()
    return pm


def _icon(name: str, color: QColor = ACCENT) -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48):
        ic.addPixmap(_draw_icon(name, s, color))
    ic.addPixmap(_draw_icon(name, 24, QColor(170, 170, 175)), QIcon.Disabled)
    return ic


_TOGGLE_CSS = ("QToolButton { border: 1px solid transparent; border-radius: 4px; padding: 2px; }"
               "QToolButton:hover { border-color: #b8c8e6; }"
               "QToolButton:checked { background: #dce8fa; border-color: #2563be; }")


def _tool(icon: Optional[QIcon] = None, text: str = "", tip: str = "", checkable: bool = False,
          size: int = 30) -> QToolButton:
    b = QToolButton()
    if icon is not None:
        b.setIcon(icon)
        b.setIconSize(QSize(size - 8, size - 8))
    if text:
        b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setFixedSize(size, size)
    b.setStyleSheet(_TOGGLE_CSS)
    return b


class Section(QWidget):
    """Aufklappbarer Abschnitt mit fetter Überschrift (▾ Titel), Trennlinie darunter."""

    def __init__(self, title: str, open_: bool = True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 4)
        lay.setSpacing(4)
        self.toggle = QToolButton()
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setStyleSheet("QToolButton { font-weight: bold; border: none; }")
        self.toggle.toggled.connect(self.set_open)
        lay.addWidget(self.toggle)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(14, 0, 2, 2)
        self.body_lay.setSpacing(6)
        lay.addWidget(self.body)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #dcdce0")
        lay.addWidget(line)
        self.toggle.setChecked(open_)
        self.set_open(open_)

    def set_open(self, on: bool) -> None:
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.body.setVisible(on)

    def is_open(self) -> bool:
        return self.body.isVisibleTo(self)

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body_lay.addWidget(w)
        else:
            self.body_lay.addLayout(w)


class _CheckRow(QWidget):
    """Kästchen mit umbrechendem Text (QCheckBox selbst bricht nicht um und verbreitert sonst die Leiste).
    Klick auf den Text schaltet wie bei einer normalen QCheckBox; `box` ist die eigentliche QCheckBox."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.box = QCheckBox()
        self.box.setAccessibleName(text)
        self.text_label = QLabel(text)
        self.text_label.setWordWrap(True)
        self.text_label.mousePressEvent = lambda _e: self.box.isEnabled() and self.box.toggle()
        lay.addWidget(self.box, 0, Qt.AlignTop)
        lay.addWidget(self.text_label, 1)

    def setToolTip(self, tip: str) -> None:  # noqa: N802 (Qt)
        super().setToolTip(tip)
        self.box.setToolTip(tip)
        self.text_label.setToolTip(tip)


def _narrow_combo(combo: QComboBox, chars: int) -> QComboBox:
    """Breite nicht nach dem längsten Eintrag richten (schmale rechte Leiste)."""
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return combo


def _hint_label(color: str = "#6e6e73") -> QLabel:
    lab = QLabel()
    lab.setWordWrap(True)
    lab.setStyleSheet(f"color: {color}")
    return lab


class _Tab(QWidget):
    """Basis: Ziel halten, Rückkopplung beim Laden unterdrücken."""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.obj = None
        self.label = None
        self._loading = False
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(8, 4, 8, 6)
        self.lay.setSpacing(2)

    def set_target(self, obj, label=None) -> None:
        self.obj = obj
        self.label = label
        self._loading = True
        try:
            self._load()
        finally:
            self._loading = False

    def refresh(self) -> None:
        """Anzeige aus dem Modell neu lesen (z. B. nach Verschieben im Canvas)."""
        self.set_target(self.obj, self.label)

    def _load(self) -> None:  # pragma: no cover - überschrieben
        pass

    def _emit(self) -> None:
        self.changed.emit()


# ---------------------------------------------------------------- Text

class TextTab(_Tab):
    """Reiter „Text“: Inhalt, Schriftart, Ausrichtung, Textrichtung, Abstand, Textfeld, Nummerierung."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._runs_warned = False

        # Inhalt (eigene Ergänzung: Text direkt hier bearbeiten)
        self.sec_content = Section(_("Content"))
        self.text = QPlainTextEdit()
        self.text.setMinimumHeight(56)
        self.text.setMaximumHeight(96)
        self.text.setPlaceholderText(_("Enter text"))
        self.sec_content.add(self.text)
        self.lay.addWidget(self.sec_content)

        # Schriftart
        self.sec_font = Section(_("Font"))
        self.font_name = QComboBox()
        self.font_name.setEditable(True)
        self.font_name.addItems(FONT_CHOICES)
        self.font_name.setToolTip(_("Font"))
        _narrow_combo(self.font_name, 12)
        self.font_style = QComboBox()
        for name, _b, _i in STYLES:
            self.font_style.addItem(_(name))
        self.font_style.setToolTip(_("Font style"))
        _narrow_combo(self.font_style, 6)
        self.font_size = QComboBox()
        self.font_size.setEditable(True)
        self.font_size.addItems([_fmt_size(s) for s in FONT_SIZES])
        self.font_size.setToolTip(_("Font size in pt"))
        _narrow_combo(self.font_size, 3)
        self.font_size.setMinimumWidth(64)
        self.btn_grow = _tool(_icon("grow"), tip=_("Increase font size"))
        self.btn_shrink = _tool(_icon("shrink"), tip=_("Decrease font size"))
        # Zeile 1: Schriftart allein; Zeile 2: Stil + Größe + größer/kleiner; Zeile 3: B I U A
        size_row = QHBoxLayout()
        size_row.setSpacing(4)
        size_row.addWidget(self.font_style, 3)
        size_row.addWidget(self.font_size, 2)
        size_row.addWidget(self.btn_grow)
        size_row.addWidget(self.btn_shrink)
        bold_f, it_f, ul_f = QFont(), QFont(), QFont()
        bold_f.setBold(True)
        it_f.setItalic(True)
        ul_f.setUnderline(True)
        self.btn_bold = _tool(text="B", tip=_("Bold"), checkable=True)
        self.btn_italic = _tool(text="I", tip=_("Italic"), checkable=True)
        self.btn_underline = _tool(text="U", tip=_("Underline"), checkable=True)
        self.btn_color = _tool(text="A", tip=_("Text color: the PT-P700 prints black only"))
        self.btn_color.setEnabled(False)
        for b, f in ((self.btn_bold, bold_f), (self.btn_italic, it_f), (self.btn_underline, ul_f),
                     (self.btn_color, QFont())):
            f.setPointSize(14)
            b.setFont(f)
            b.setStyleSheet(_TOGGLE_CSS + "QToolButton { color: #2563be; } QToolButton:disabled { color: #a8a8b0; }")
        style_row = QHBoxLayout()
        for b in (self.btn_bold, self.btn_italic, self.btn_underline, self.btn_color):
            style_row.addWidget(b)
        style_row.addStretch(1)
        self.sec_font.add(self.font_name)
        self.sec_font.add(size_row)
        self.sec_font.add(style_row)
        self.runs_hint = _hint_label("#a06000")
        self.runs_hint.hide()
        self.sec_font.add(self.runs_hint)
        self.lay.addWidget(self.sec_font)

        # Ausrichtung (waagerecht / senkrecht)
        self.sec_align = Section(_("Alignment"))
        self.h_group = QButtonGroup(self)
        self.h_buttons: dict[str, QToolButton] = {}
        hrow = QHBoxLayout()
        for k, tip in H_ALIGNS:
            b = _tool(_icon(f"h_{k}"), tip=_(tip), checkable=True, size=32)
            self.h_group.addButton(b)
            self.h_buttons[k] = b
            hrow.addWidget(b)
        hrow.addStretch(1)
        self.v_group = QButtonGroup(self)
        self.v_buttons: dict[str, QToolButton] = {}
        vrow = QHBoxLayout()
        for k, tip in V_ALIGNS:
            b = _tool(_icon(f"v_{k}"), tip=_(tip), checkable=True, size=32)
            self.v_group.addButton(b)
            self.v_buttons[k] = b
            vrow.addWidget(b)
        vrow.addStretch(1)
        self.sec_align.add(hrow)
        self.sec_align.add(vrow)
        self.lay.addWidget(self.sec_align)

        # Textrichtung (im Original zweite „Ausrichtung“)
        self.sec_dir = Section(_("Orientation"))
        self.sec_dir.toggle.setToolTip(_("Text direction"))
        self.btn_dir_h = _tool(_icon("dir_h"), tip=_("Horizontal text"), checkable=True, size=32)
        self.btn_dir_v = _tool(_icon("dir_v"), tip=_("Vertical text – coming later."), checkable=True, size=32)
        self.btn_dir_h.setChecked(True)
        self.btn_dir_h.setEnabled(False)          # einzige Möglichkeit, bleibt gedrückt
        self.btn_dir_v.setEnabled(False)
        drow = QHBoxLayout()
        drow.addWidget(self.btn_dir_h)
        drow.addWidget(self.btn_dir_v)
        drow.addStretch(1)
        self.sec_dir.add(drow)
        self.lay.addWidget(self.sec_dir)

        # Abstand
        self.sec_space = Section(_("Spacing"), open_=False)
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        self.char_space = _spin(-20, 100, 0.5, "")
        self.line_space = _spin(-20, 100, 0.5, " pt")
        for row, (text, spin) in enumerate(((_("Character spacing"), self.char_space),
                                            (_("Line spacing"), self.line_space))):
            lab = QLabel(text)
            lab.setWordWrap(True)
            grid.addWidget(lab, row, 0)
            grid.addWidget(spin, row, 1)
        self.sec_space.add(grid)
        sp_hint = _hint_label()
        sp_hint.setText(_("Character spacing is saved but not yet applied to the printed label."))
        self.sec_space.add(sp_hint)
        self.lay.addWidget(self.sec_space)

        # Textfeld
        self.sec_field = Section(_("Text box"), open_=False)
        shrink_row = _CheckRow(_("Shrink text to fit"))
        autolen_row = _CheckRow(_("Automatic length (box grows with the text)"))
        autolen_row.setToolTip(_("Off: fixed box. On: the box is as long as the text."))
        self.shrink, self.autolen = shrink_row.box, autolen_row.box
        for w in (shrink_row, autolen_row):
            self.sec_field.add(w)
        self.lay.addWidget(self.sec_field)

        # Nummerierung
        self.sec_number = Section(_("Numbering"), open_=False)
        nl = _hint_label()
        nl.setText(_("Sequential numbers when printing. Coming later."))
        self.sec_number.add(nl)
        self.sec_number.setEnabled(False)
        self.lay.addWidget(self.sec_number)

        self.lay.addStretch(1)
        brow = QHBoxLayout()
        brow.addStretch(1)
        self.btn_default = QPushButton(_("Set as default"))
        self.btn_default.setToolTip(_("Save font, size and style as the default for new text"))
        self.btn_default.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        brow.addWidget(self.btn_default)
        self.lay.addLayout(brow)
        self.default_info = _hint_label()
        self.default_info.hide()
        self.lay.addWidget(self.default_info)

        # Signale
        self.text.textChanged.connect(self._on_text)
        self.font_name.currentTextChanged.connect(self._on_font)
        self.font_style.currentIndexChanged.connect(self._on_style_combo)
        self.font_size.lineEdit().editingFinished.connect(self._on_font)
        self.font_size.activated.connect(lambda *_a: self._on_font())
        for b in (self.btn_bold, self.btn_italic, self.btn_underline):
            b.toggled.connect(self._on_style_buttons)
        self.btn_grow.clicked.connect(lambda: self.step_size(+1))
        self.btn_shrink.clicked.connect(lambda: self.step_size(-1))
        self.h_group.buttonClicked.connect(self._on_align)
        self.v_group.buttonClicked.connect(self._on_align)
        self.char_space.valueChanged.connect(self._on_space)
        self.line_space.valueChanged.connect(self._on_space)
        self.shrink.toggled.connect(self._on_field)
        self.autolen.toggled.connect(self._on_field)
        self.btn_default.clicked.connect(self.store_default)
        self.setEnabled(False)

    # ---- Anzeige
    def _load(self) -> None:
        o = self.obj
        ok = isinstance(o, TextObject)
        self.setEnabled(ok)
        self.default_info.hide()
        self._runs_warned = False
        if not ok:
            self.text.setPlainText("")
            self.runs_hint.hide()
            return
        if self.text.toPlainText() != o.text:
            self.text.setPlainText(o.text)
        f = o.font
        if self.font_name.findText(f.name) < 0:
            self.font_name.addItem(f.name)
        self.font_name.setCurrentText(f.name)
        self.font_style.setCurrentIndex(_style_index(f.bold, f.italic))
        self.font_size.setCurrentText(_fmt_size(f.size))
        self.btn_bold.setChecked(f.bold)
        self.btn_italic.setChecked(f.italic)
        self.btn_underline.setChecked(f.underline)
        for k, b in self.h_buttons.items():
            b.setChecked(k == o.h_align)
        for k, b in self.v_buttons.items():
            b.setChecked(k == o.v_align)
        self.char_space.setValue(getattr(o, "char_space", 0.0))
        self.line_space.setValue(getattr(o, "line_space", 0.0))
        self.shrink.setChecked(o.shrink)
        self.autolen.setChecked(o.control == "AUTOLEN")
        self._update_runs_hint()

    def _update_runs_hint(self) -> None:
        o = self.obj
        if isinstance(o, TextObject) and len(o.runs) > 1:
            self.runs_hint.setText(_("The text has {n} differently formatted sections. Changing the font, size or "
                                     "style applies to the whole text.").format(n=len(o.runs)))
            self.runs_hint.show()
        elif not self._runs_warned:
            self.runs_hint.hide()

    # ---- Werte lesen
    def current_size(self) -> float:
        txt = self.font_size.currentText().replace(",", ".").replace("pt", "").strip()
        try:
            v = float(txt)
        except ValueError:
            v = self.obj.font.size if isinstance(self.obj, TextObject) else 11.0
        return max(4.0, min(200.0, v))

    def current_font(self) -> Font:
        o = self.obj
        return Font(name=self.font_name.currentText().strip() or "Helsinki", size=self.current_size(),
                    bold=self.btn_bold.isChecked(), italic=self.btn_italic.isChecked(),
                    underline=self.btn_underline.isChecked(),
                    strikeout=o.font.strikeout if isinstance(o, TextObject) else False)

    # ---- Änderungen
    def _on_text(self) -> None:
        if self._loading or not isinstance(self.obj, TextObject):
            return
        self.obj.text = self.text.toPlainText()
        fix_runs(self.obj)
        self._emit()

    def _on_style_combo(self, idx: int) -> None:
        if self._loading or idx < 0:
            return
        _n, b, i = STYLES[idx]
        self._loading = True
        self.btn_bold.setChecked(b)
        self.btn_italic.setChecked(i)
        self._loading = False
        self._on_font()

    def _on_style_buttons(self, *_a):
        if self._loading:
            return
        self._loading = True
        self.font_style.setCurrentIndex(_style_index(self.btn_bold.isChecked(), self.btn_italic.isChecked()))
        self._loading = False
        self._on_font()

    def _on_font(self, *_a):
        if self._loading or not isinstance(self.obj, TextObject):
            return
        o = self.obj
        new = self.current_font()
        if new == o.font and not o.runs:
            return
        had_runs = len(o.runs) > 1
        o.font = new
        o.runs = []
        self._loading = True
        self.font_size.setCurrentText(_fmt_size(new.size))
        self._loading = False
        if had_runs and not self._runs_warned:
            self._runs_warned = True
            self.runs_hint.setText(_("Per-section formatting was removed: the whole text now uses the same font."))
            self.runs_hint.show()
        self._emit()

    def step_size(self, d: int) -> None:
        """Schrift um eine Stufe der Größenliste vergrößern (+1) oder verkleinern (-1)."""
        cur = self.current_size()
        if d > 0:
            nxt = next((s for s in FONT_SIZES if s > cur + 1e-6), FONT_SIZES[-1])
        else:
            nxt = next((s for s in reversed(FONT_SIZES) if s < cur - 1e-6), FONT_SIZES[0])
        self.font_size.setCurrentText(_fmt_size(nxt))
        self._on_font()

    def _on_align(self, *_a):
        if self._loading or not isinstance(self.obj, TextObject):
            return
        o = self.obj
        o.h_align = next((k for k, b in self.h_buttons.items() if b.isChecked()), o.h_align)
        o.v_align = next((k for k, b in self.v_buttons.items() if b.isChecked()), o.v_align)
        self._emit()

    def _on_space(self, *_a):
        if self._loading or not isinstance(self.obj, TextObject):
            return
        self.obj.char_space = round(self.char_space.value(), 2)
        self.obj.line_space = round(self.line_space.value(), 2)
        self._emit()

    def _on_field(self, *_a):
        if self._loading or not isinstance(self.obj, TextObject):
            return
        o = self.obj
        o.shrink = self.shrink.isChecked()
        if self.autolen.isChecked():
            o.control = "AUTOLEN"
        elif o.control == "AUTOLEN":
            o.control = "FREE"            # LONGTEXTFIXED u. a. bleiben, solange man den Haken nicht setzt
        self._emit()

    def store_default(self) -> Font:
        f = self.current_font()
        save_default_font(f)
        parts = [f.name, _("{size} pt").format(size=_fmt_size(f.size))]
        parts += [word for on, word in ((f.bold, _("bold")), (f.italic, _("italic")),
                                        (f.underline, _("underlined"))) if on]
        self.default_info.setText(_("New text: {font}").format(font=", ".join(parts)))
        self.default_info.show()
        return f


def _fmt_size(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def _style_index(bold: bool, italic: bool) -> int:
    return next(i for i, (_n, b, it) in enumerate(STYLES) if b == bold and it == italic)


def _spin(lo: float, hi: float, step: float, suffix: str, decimals: int = 1) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setMinimumWidth(80)
    s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return s


# ---------------------------------------------------------------- Bild

class _EffectSlider(QWidget):
    """Titel links, Wert rechts, darunter Schieberegler 0–100 mit Teilstrichen."""

    valueChanged = pyqtSignal(int)

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QHBoxLayout()
        t = QLabel(title)
        t.setStyleSheet("font-weight: bold")
        self.value_label = QLabel("50")
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(self.value_label)
        lay.addLayout(head)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(50)
        self.slider.setTickPosition(QSlider.TicksBelow)
        self.slider.setTickInterval(10)
        self.slider.setPageStep(10)
        lay.addWidget(self.slider)
        self.slider.valueChanged.connect(self._changed)

    def _changed(self, v: int) -> None:
        self.value_label.setText(str(v))
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, v: int) -> None:  # noqa: N802 (Qt-Stil)
        self.slider.setValue(int(v))
        self.value_label.setText(str(int(v)))


class ImageTab(_Tab):
    """Reiter „Bild“: Datei (Name + Ändern…), Effekt (Helligkeit, Kontrast), Schwarz-Weiß (Schwelle)."""

    IMAGE_FILTER = N_("Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp);;All files (*)")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sec_file = Section(_("File"))
        self.file_name = QLabel("–")
        self.file_name.setWordWrap(True)
        self.btn_change = QPushButton(_("Change…"))
        self.btn_change.setToolTip(_("Choose another image; position and size stay the same"))
        self.sec_file.add(self.file_name)
        self.sec_file.add(self.btn_change)
        self.file_error = _hint_label("#b00020")
        self.file_error.hide()
        self.sec_file.add(self.file_error)
        self.lay.addWidget(self.sec_file)

        self.sec_effect = Section(_("Effect"))
        self.brightness = _EffectSlider(_("Brightness"))
        self.contrast = _EffectSlider(_("Contrast"))
        self.sec_effect.add(self.brightness)
        self.sec_effect.add(self.contrast)
        self.btn_reset = QPushButton(_("Reset"))
        self.btn_reset.setToolTip(_("Set brightness and contrast to 50"))
        rrow = QHBoxLayout()
        rrow.addStretch(1)
        rrow.addWidget(self.btn_reset)
        self.sec_effect.add(rrow)
        self.lay.addWidget(self.sec_effect)

        self.sec_mono = Section(_("Black and white"), open_=False)
        self.threshold = _EffectSlider(_("Threshold"))
        self.threshold.slider.setRange(1, 254)
        self.threshold.slider.setTickInterval(32)
        self.sec_mono.add(self.threshold)
        th = _hint_label()
        th.setText(_("Gray values below the threshold are printed black (default 128)."))
        self.sec_mono.add(th)
        self.lay.addWidget(self.sec_mono)
        self.lay.addStretch(1)

        self.btn_change.clicked.connect(self._choose_file)
        self.brightness.valueChanged.connect(self._on_effect)
        self.contrast.valueChanged.connect(self._on_effect)
        self.threshold.valueChanged.connect(self._on_effect)
        self.btn_reset.clicked.connect(self.reset_effect)
        self.setEnabled(False)

    def _load(self) -> None:
        o = self.obj
        ok = isinstance(o, ImageObject)
        self.setEnabled(ok)
        self.file_error.hide()
        if not ok:
            self.file_name.setText("–")
            return
        self.file_name.setText(o.original_name or _("(unnamed)"))
        self.brightness.setValue(getattr(o, "brightness", 50))
        self.contrast.setValue(getattr(o, "contrast", 50))
        self.threshold.setValue(o.threshold)

    def _on_effect(self, *_a):
        if self._loading or not isinstance(self.obj, ImageObject):
            return
        self.obj.brightness = self.brightness.value()
        self.obj.contrast = self.contrast.value()
        self.obj.threshold = self.threshold.value()
        self._emit()

    def reset_effect(self) -> None:
        self._loading = True
        self.brightness.setValue(50)
        self.contrast.setValue(50)
        self._loading = False
        self._on_effect()

    def _choose_file(self) -> None:
        start = os.path.expanduser("~")
        path, _filter = QFileDialog.getOpenFileName(self, _("Choose image"), start, _(self.IMAGE_FILTER))
        if path:
            self.replace_image(path)

    def replace_image(self, path: str) -> bool:
        """Bilddatei laden und ins Objekt übernehmen (als PNG). Box bleibt. False bei Fehler (Hinweis inline)."""
        if not isinstance(self.obj, ImageObject):
            return False
        try:
            from PIL import Image
            img = Image.open(path)
            img.load()
            if img.mode not in ("RGBA", "RGB", "L", "LA"):
                img = img.convert("RGBA")
            buf = io.BytesIO()
            img.save(buf, "PNG")
        except Exception as e:  # noqa: BLE001 - Meldung im Feld statt Absturz
            self.file_error.setText(_("Cannot read image: {error}").format(error=e))
            self.file_error.show()
            return False
        self.obj.png = buf.getvalue()
        self.obj.original_name = os.path.basename(path)
        self.file_error.hide()
        self.file_name.setText(self.obj.original_name)
        self._emit()
        return True


# ---------------------------------------------------------------- Layout

class LayoutTab(_Tab):
    """Reiter „Layout“: Position/Größe in mm, Seitenverhältnis (Bilder), Drehung, Zentrieren, Sperren."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sec_geo = Section(_("Position and size"))
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        self.gx, self.gy = _spin(-50, 2000, 0.5, " mm"), _spin(-50, 200, 0.5, " mm")
        self.gw, self.gh = _spin(0.5, 2000, 0.5, " mm"), _spin(0.5, 200, 0.5, " mm")
        g.setVerticalSpacing(2)
        # Beschriftung über dem Feld, zwei Spalten: passt in die schmale Leiste
        for row, pair in enumerate(((("X", self.gx), ("Y", self.gy)), ((_("Width"), self.gw), (_("Height"), self.gh)))):
            for col, (t, w) in enumerate(pair):
                w.setMinimumWidth(60)
                g.addWidget(QLabel(t), row * 2, col)
                g.addWidget(w, row * 2 + 1, col)
        self.sec_geo.add(g)
        self.keep_aspect = QCheckBox(_("Keep aspect ratio"))
        self.keep_aspect.setChecked(True)
        self.sec_geo.add(self.keep_aspect)
        self.lay.addWidget(self.sec_geo)

        self.sec_rot = Section(_("Rotate"))
        self.angle = QComboBox()
        for a in ANGLES:
            self.angle.addItem(f"{a}°", a)
        rrow = QHBoxLayout()
        rrow.addWidget(QLabel(_("Angle")))
        rrow.addWidget(self.angle, 1)
        self.sec_rot.add(rrow)
        self.rot_hint = _hint_label()
        self.rot_hint.setText(_("The preview below shows rotated objects the way they will be printed."))
        self.sec_rot.add(self.rot_hint)
        self.lay.addWidget(self.sec_rot)

        self.sec_pos = Section(_("Align on tape"))
        self.btn_center_h = QPushButton(_icon("center_h"), _("Center horizontally"))
        self.btn_center_h.setToolTip(_("Center along the label"))
        self.btn_center_v = QPushButton(_icon("center_v"), _("Center vertically"))
        self.btn_center_v.setToolTip(_("Center across the tape"))
        self.sec_pos.add(self.btn_center_h)
        self.sec_pos.add(self.btn_center_v)
        self.lay.addWidget(self.sec_pos)

        self.sec_lock = Section(_("Lock"))
        self.locked = QCheckBox(_("Lock object"))
        self.locked.setToolTip(_("Locked objects cannot be moved or resized"))
        self.sec_lock.add(self.locked)
        self.lay.addWidget(self.sec_lock)
        self.lay.addStretch(1)

        for sp in (self.gx, self.gy, self.gw, self.gh):
            sp.valueChanged.connect(self._on_geometry)
        self.angle.currentIndexChanged.connect(self._on_angle)
        self.btn_center_h.clicked.connect(self.center_horizontally)
        self.btn_center_v.clicked.connect(self.center_vertically)
        self.locked.toggled.connect(self._on_lock)
        self.setEnabled(False)

    def _load(self) -> None:
        o = self.obj
        self.setEnabled(o is not None)
        is_img = isinstance(o, ImageObject)
        self.keep_aspect.setVisible(is_img)
        if o is None:
            for sp in (self.gx, self.gy, self.gw, self.gh):
                sp.setValue(0)
            return
        b = o.box
        for sp, v in ((self.gx, b.x), (self.gy, b.y), (self.gw, b.width), (self.gh, b.height)):
            if not sp.hasFocus():
                sp.setValue(mm(v))
        a = int(b.angle) % 360
        if self.angle.findData(a) < 0:
            self.angle.addItem(f"{a}°", a)
        self.angle.setCurrentIndex(self.angle.findData(a))
        self.locked.setChecked(bool(getattr(b, "locked", False)))
        self._set_geo_enabled(not getattr(b, "locked", False))

    def _set_geo_enabled(self, on: bool) -> None:
        for w in (self.gx, self.gy, self.gw, self.gh, self.btn_center_h, self.btn_center_v, self.angle):
            w.setEnabled(on)

    def _on_geometry(self, *_a):
        if self._loading or self.obj is None:
            return
        b = self.obj.box
        sender = self.sender()
        new_w, new_h = pt(max(self.gw.value(), 0.5)), pt(max(self.gh.value(), 0.5))
        if (isinstance(self.obj, ImageObject) and self.keep_aspect.isChecked() and b.width > 0 and b.height > 0
                and sender in (self.gw, self.gh)):
            ratio = b.width / b.height
            if sender is self.gw:
                new_h = new_w / ratio
            else:
                new_w = new_h * ratio
            self._loading = True
            self.gw.setValue(mm(new_w))
            self.gh.setValue(mm(new_h))
            self._loading = False
        b.x, b.y = round(pt(self.gx.value()), 3), round(pt(self.gy.value()), 3)
        b.width, b.height = round(new_w, 3), round(new_h, 3)
        self._emit()

    def _on_angle(self, *_a):
        if self._loading or self.obj is None:
            return
        self.obj.box.angle = int(self.angle.currentData())
        self._emit()

    def _on_lock(self, on: bool) -> None:
        if self._loading or self.obj is None:
            return
        self.obj.box.locked = bool(on)
        self._set_geo_enabled(not on)
        self._emit()

    def _label_length_for(self, obj) -> float:
        lab = self.label
        if lab is None:
            return obj.box.x * 2 + obj.box.width
        if lab.length is not None:
            return lab.length
        others = [o for o in lab.objects if o is not obj]
        end = max((o.box.x + o.box.width for o in others), default=0.0)
        return max(end + lab.margin_along, obj.box.width + 2 * lab.margin_along)

    def center_horizontally(self) -> None:
        """Entlang des Labels mittig (bei automatischer Länge: über die Länge der übrigen Objekte)."""
        o = self.obj
        if o is None or getattr(o.box, "locked", False):
            return
        o.box.x = round(max(0.0, (self._label_length_for(o) - o.box.width) / 2), 3)
        self.refresh()
        self._emit()

    def center_vertically(self) -> None:
        """Quer zum Band mittig."""
        o = self.obj
        if o is None or getattr(o.box, "locked", False):
            return
        tape = self.label.tape_width if self.label is not None else o.box.y * 2 + o.box.height
        o.box.y = round((tape - o.box.height) / 2, 3)
        self.refresh()
        self._emit()


# ---------------------------------------------------------------- Mehr

class MehrTab(_Tab):
    """Reiter „Mehr“: Objektname, Emoji vorne (Texte), Objekt löschen."""

    insert_emoji_requested = pyqtSignal()
    delete_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sec_obj = Section(_("Object"))
        nrow = QHBoxLayout()
        nrow.addWidget(QLabel(_("Name")))
        self.name = QLineEdit()
        self.name.setToolTip(_("Object name in the .lbx file (e.g. for templates: Text1, Image2)"))
        nrow.addWidget(self.name, 1)
        self.sec_obj.add(nrow)
        self.kind_info = _hint_label()
        self.sec_obj.add(self.kind_info)
        self.lay.addWidget(self.sec_obj)

        self.sec_emoji = Section(_("Emoji"))
        self.btn_emoji = QPushButton(_("Insert emoji at the start…"))
        self.btn_emoji.setToolTip(_("Put an emoji at the start of the text (rule: emoji first)"))
        self.sec_emoji.add(self.btn_emoji)
        self.lay.addWidget(self.sec_emoji)

        self.lay.addStretch(1)
        self.btn_delete = QPushButton(_("Delete object"))
        self.btn_delete.setIcon(self.style().standardIcon(QStyle.SP_TrashIcon))
        self.lay.addWidget(self.btn_delete)

        self.name.editingFinished.connect(self._on_name)
        self.btn_emoji.clicked.connect(self.insert_emoji_requested)
        self.btn_delete.clicked.connect(self.delete_requested)
        self.setEnabled(False)

    def _load(self) -> None:
        o = self.obj
        self.setEnabled(o is not None)
        is_text = isinstance(o, TextObject)
        self.sec_emoji.setVisible(is_text)
        if o is None:
            self.name.setText("")
            self.kind_info.setText("")
            return
        self.name.setText(o.box.name or "")
        kind = kind_of(o)
        if kind == "clipart":
            info = _("Symbol from a Brother font ({name}). It is not printed; better replace it with an emoji "
                     "or an image.").format(name=getattr(o, "original_name", ""))
        elif kind == "line":
            info = _("Line, width {width} pt").format(width=f"{getattr(o, 'width', 0):g}")
        else:
            info = ""
        self.kind_info.setText(info)
        self.kind_info.setVisible(bool(info))

    def _on_name(self) -> None:
        if self._loading or self.obj is None:
            return
        new = self.name.text().strip()
        if new != (self.obj.box.name or ""):
            self.obj.box.name = new
            self._emit()


# ---------------------------------------------------------------- Reiterkopf + Seiten

TAB_TITLES = {"text": N_("Text"), "image": N_("Image"), "symbol": N_("Symbol"), "barcode": N_("Barcode"),
              "layout": N_("Layout"), "mehr": N_("More")}

_TABBAR_CSS = ("QTabBar { qproperty-drawBase: 0; }"
               "QTabBar::tab { background: transparent; border: none; padding: 6px 10px 5px 10px;"
               " margin-right: 2px; color: #3c3c40; }"
               "QTabBar::tab:selected { color: #2563be; border-bottom: 2px solid #2563be; }"
               "QTabBar::tab:hover:!selected { color: #2563be; }")


class ObjectPropertiesWidget(QWidget):
    """Rechte Leiste bei ausgewähltem Objekt: Reiter je nach Objektart.

        text            Text | Layout | Mehr
        image           Bild | Layout | Mehr
        symbol          Symbol | Layout | Mehr   (Symbol-Reiter aus extra_tabs["symbol"], sonst Text)
        barcode         Barcode | Layout | Mehr  (aus extra_tabs["barcode"], sonst nur Layout | Mehr)
        sonst           Layout | Mehr

    extra_tabs: {"symbol": fabrik, "barcode": fabrik}; fabrik() -> QWidget mit set_target(obj, label) und
    Signal changed. Jede Fabrik wird höchstens einmal aufgerufen (Reiter werden wiederverwendet).
    """

    changed = pyqtSignal()                   # irgendein Reiter hat das Objekt geändert
    object_changed = pyqtSignal(object)      # dasselbe, mit dem Objekt
    delete_requested = pyqtSignal()
    insert_emoji_requested = pyqtSignal()

    def __init__(self, extra_tabs: Optional[dict[str, Callable[[], QWidget]]] = None, parent=None):
        super().__init__(parent)
        self.obj = None
        self.label = None
        self.kind = ""
        self.extra_factories = dict(extra_tabs or {})
        self.extra_widgets: dict[str, QWidget] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(8, 4, 8, 0)
        self.tabbar = QTabBar()
        self.tabbar.setExpanding(False)
        self.tabbar.setDrawBase(False)
        self.tabbar.setStyleSheet(_TABBAR_CSS)
        tf = self.tabbar.font()
        tf.setBold(True)                 # über setFont, damit die Reiterbreite zur fetten Schrift passt
        self.tabbar.setFont(tf)
        head.addWidget(self.tabbar)
        head.addStretch(1)
        lay.addLayout(head)
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #dcdce0")
        lay.addWidget(sep)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        self.text_tab = TextTab()
        self.image_tab = ImageTab()
        self.layout_tab = LayoutTab()
        self.mehr_tab = MehrTab()
        self._pages: dict[int, QScrollArea] = {}
        for t in (self.text_tab, self.image_tab, self.layout_tab, self.mehr_tab):
            self._register(t)
        self.mehr_tab.delete_requested.connect(self.delete_requested)
        self.mehr_tab.insert_emoji_requested.connect(self.insert_emoji_requested)
        self._tabs: list[tuple[str, QWidget]] = []
        self.tabbar.currentChanged.connect(self._on_tab)
        self.set_target(None, None)

    # ---- Aufbau
    def _register(self, w: QWidget) -> None:
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setWidget(w)
        self._pages[id(w)] = sa
        self.stack.addWidget(sa)
        sig = getattr(w, "changed", None)
        if sig is not None:
            sig.connect(lambda w=w: self._on_child_changed(w))

    def _extra(self, key: str) -> Optional[QWidget]:
        if key in self.extra_widgets:
            return self.extra_widgets[key]
        fac = self.extra_factories.get(key)
        if fac is None:
            return None
        w = fac()
        self.extra_widgets[key] = w
        self._register(w)
        return w

    def tabs_for(self, kind: str) -> list[tuple[str, QWidget]]:
        first: list[tuple[str, QWidget]] = []
        if kind == "text":
            first = [("text", self.text_tab)]
        elif kind == "image":
            first = [("image", self.image_tab)]
        elif kind == "symbol":
            w = self._extra("symbol")
            first = [("symbol", w)] if w is not None else [("text", self.text_tab)]
        elif kind == "barcode":
            w = self._extra("barcode")
            first = [("barcode", w)] if w is not None else []
        return first + [("layout", self.layout_tab), ("mehr", self.mehr_tab)]

    def tab_titles(self) -> list[str]:
        return [self.tabbar.tabText(i) for i in range(self.tabbar.count())]

    def current_tab(self) -> Optional[QWidget]:
        i = self.tabbar.currentIndex()
        return self._tabs[i][1] if 0 <= i < len(self._tabs) else None

    def select_tab(self, key_or_title: str) -> bool:
        for i, (k, _w) in enumerate(self._tabs):
            title = TAB_TITLES.get(k, k)
            if key_or_title in (k, title, _(title)):
                self.tabbar.setCurrentIndex(i)
                return True
        return False

    # ---- Schnittstelle
    def set_target(self, obj, label=None) -> None:
        self.obj = obj
        self.label = label
        kind = kind_of(obj)
        tabs = self.tabs_for(kind) if obj is not None else []
        if [k for k, _ in tabs] != [k for k, _ in self._tabs]:
            prev = self._tabs[self.tabbar.currentIndex()][0] if self._tabs and self.tabbar.currentIndex() >= 0 \
                else None
            self._tabs = tabs
            self.tabbar.blockSignals(True)
            while self.tabbar.count():
                self.tabbar.removeTab(0)
            for k, _w in tabs:
                self.tabbar.addTab(_(TAB_TITLES.get(k, k)))
            keys = [k for k, _ in tabs]
            # „Layout“/„Mehr“ bleiben gewählt, wenn man zwischen Objektarten wechselt; sonst erster Reiter
            idx = keys.index(prev) if prev in ("layout", "mehr") and prev in keys else 0
            self.tabbar.setCurrentIndex(idx if tabs else -1)
            self.tabbar.blockSignals(False)
        self.kind = kind
        for _k, w in tabs:
            w.set_target(obj, label)
        self._on_tab(self.tabbar.currentIndex())

    def refresh_geometry(self) -> None:
        """Nach Verschieben/Größe ändern im Canvas: Layout-Reiter neu lesen."""
        if self.obj is not None:
            self.layout_tab.refresh()

    def _on_tab(self, idx: int) -> None:
        if 0 <= idx < len(self._tabs):
            self.stack.setCurrentWidget(self._pages[id(self._tabs[idx][1])])

    def _on_child_changed(self, w: QWidget) -> None:
        # andere sichtbare Reiter nachziehen (z. B. Zentrieren -> Layout, Bild ändern -> Mehr)
        for _k, other in self._tabs:
            if other is not w and hasattr(other, "set_target"):
                other.set_target(self.obj, self.label)
        self.changed.emit()
        self.object_changed.emit(self.obj)
