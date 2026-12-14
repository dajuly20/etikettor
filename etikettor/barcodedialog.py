# SPDX-License-Identifier: GPL-3.0-or-later
"""Barcode-Dialoge (eigener Code): Protokoll wählen, Barcode-Eigenschaften bearbeiten, Einfüge-Ablauf.

Aufbau angelehnt an die Barcode-Dialoge von P-touch Editor 6, eigene Umsetzung:

  ProtocolDialog       Liste „Protokoll“ links, „Beispiel“ + Kurzinfo rechts, OK/Abbrechen.
                       QR-Code und CODE128 sind wählbar, der Rest steht ausgegraut da („kommt später“).
                       exec_() liefert "qr" | "code128" oder None (Abbrechen).
  BarcodeTab           Eigenschaften eines BarcodeObject (Protokoll + „Ändern…“, Fehlerkorrektur, Daten mit
                       Schnellfüllern URL/WLAN/Text, „Klartext anzeigen“, Mini-Vorschau). Ändert das Objekt direkt,
                       Signal `changed` nach jeder Änderung.
  BarcodeEditDialog    BarcodeTab in einem Dialog mit OK/Abbrechen (für den Einfüge-Ablauf).
  insert_barcode_flow  ProtocolDialog -> Daten eingeben -> inserts.make_barcode; fügt NICHT ins Label ein.

Helfer: wifi_string(ssid, password, security, hidden) baut den WLAN-QR-Inhalt `WIFI:T:WPA;S:…;P:…;;`.
"""
from __future__ import annotations

import dataclasses
from typing import Optional

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPixmap
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from .model import BarcodeObject, Box, Label

LATER = "kommt später"

# Protokolle in der Reihenfolge der Liste. QR-Code steht vorn (am häufigsten gebraucht).
# info: (Verwendung, Format, Zeichen, Anzahl von Stellen) – eigene Kurzbeschreibungen.
PROTOCOLS = [
    ("qr", "QR-Code", True,
     ("Allgemein (URLs, WLAN, Text)", "2D-Matrix", "Alle Zeichen (UTF-8)", "bis ca. 2300 (Stufe M)")),
    ("code128", "CODE128", True,
     ("Allgemein, Logistik", "Strichcode (1D)", "ASCII 32–126", "beliebig, Breite wächst mit")),
    ("code39", "CODE39", False, ("Industrie", "Strichcode (1D)", "0–9, A–Z, - . $ / + % Leerzeichen", "beliebig")),
    ("gs1-128", "GS1-128 (UCC/EAN-128)", False, ("Logistik, Handel", "Strichcode (1D)", "ASCII mit AI", "bis 48")),
    ("itf", "ITF (I-2/5)", False, ("Versandkartons", "Strichcode (1D)", "0–9", "gerade Anzahl")),
    ("codabar", "CODABAR (NW-7)", False, ("Bibliotheken, Labore", "Strichcode (1D)", "0–9, - $ : / . +", "beliebig")),
    ("upca", "UPC-A", False, ("Handel (Nordamerika)", "Strichcode (1D)", "0–9", "11 + Prüfziffer")),
    ("upce", "UPC-E", False, ("Handel, kleine Packungen", "Strichcode (1D)", "0–9", "6 + Prüfziffer")),
    ("ean13", "EAN13 (JAN13)", False, ("Handel", "Strichcode (1D)", "0–9", "12 + Prüfziffer")),
    ("ean8", "EAN8 (JAN8)", False, ("Handel, kleine Packungen", "Strichcode (1D)", "0–9", "7 + Prüfziffer")),
    ("isbn2", "ISBN-2 (EAN13 AddOn2)", False, ("Zeitschriften", "Strichcode (1D)", "0–9", "12 + 2")),
    ("isbn5", "ISBN-5 (EAN13 AddOn5)", False, ("Bücher", "Strichcode (1D)", "0–9", "12 + 5")),
    ("postnet", "POSTNET", False, ("Post (USA)", "Balkencode", "0–9", "5, 9 oder 11")),
    ("datamatrix", "Data Matrix", False, ("Industrie, Elektronik", "2D-Matrix", "Alle Zeichen", "bis ca. 2300")),
    ("pdf417", "PDF417", False, ("Ausweise, Tickets", "2D gestapelt", "Alle Zeichen", "bis ca. 1800")),
    ("maxicode", "MaxiCode", False, ("Paketdienste", "2D-Matrix", "ASCII", "bis 93")),
]
KIND_NAME = {k: name for k, name, _, _ in PROTOCOLS}
KIND_NAME["qr"] = "QR-Code"
SAMPLE_DATA = {"qr": "https://example.org", "code128": "ABC-123"}

# QR-Fehlerkorrektur. Das Modell (model.py, andere Zuständigkeit) hat dafür noch kein Feld; wir legen den Wert als
# zusätzliches Attribut `error_correction` am Objekt ab. TODO: render.qr_matrix nutzt bisher fest M und lbx.py
# speichert das Attribut nicht – sobald model.BarcodeObject ein Feld `error_correction` bekommt, passt der Name.
ECC_LEVELS = [("L", "L – 7 % (kleinster Code)"), ("M", "M – 15 % (Standard)"),
              ("Q", "Q – 25 %"), ("H", "H – 30 % (robust)")]
ECC_ATTR = "error_correction"

WIFI_SECURITY = [("WPA", "WPA/WPA2/WPA3"), ("WEP", "WEP"), ("nopass", "Offen (kein Passwort)")]


# ---------------------------------------------------------------- Helfer (ohne Qt testbar)

def wifi_escape(s: str) -> str:
    """Sonderzeichen im WLAN-QR-Format maskieren: \\ ; , : " bekommen einen Backslash."""
    out = []
    for ch in s:
        if ch in '\\;,:"':
            out.append("\\")
        out.append(ch)
    return "".join(out)


def wifi_string(ssid: str, password: str = "", security: str = "WPA", hidden: bool = False) -> str:
    """WLAN-Zugang als QR-Inhalt (Format der Handy-Kameras): WIFI:T:WPA;S:<ssid>;P:<passwort>;;"""
    sec = security if security in ("WPA", "WEP", "nopass") else "WPA"
    parts = [f"T:{sec}", f"S:{wifi_escape(ssid)}"]
    if sec != "nopass":
        parts.append(f"P:{wifi_escape(password)}")
    if hidden:
        parts.append("H:true")
    return "WIFI:" + ";".join(parts) + ";;"


def get_ecc(obj: BarcodeObject) -> str:
    v = getattr(obj, ECC_ATTR, "M")
    return v if v in ("L", "M", "Q", "H") else "M"


def set_ecc(obj: BarcodeObject, level: str) -> None:
    """Auf dem Objekt ablegen (Dataclass ohne __slots__, also geht setattr auch ohne Feld)."""
    try:
        setattr(obj, ECC_ATTR, level)
    except (AttributeError, TypeError):
        pass


def validate(kind: str, data: str) -> str:
    """'' wenn die Daten passen, sonst Fehlermeldung (deutsch)."""
    if not data:
        return "Keine Daten."
    try:
        if kind == "code128":
            from .render import code128_modules
            code128_modules(data)
        else:
            from .render import qr_matrix
            qr_matrix(data)
    except ValueError as e:
        return f"Ungültig für {KIND_NAME.get(kind, kind)}: {e}"
    except Exception as e:  # z. B. qrcode DataOverflowError
        return f"Ungültig für {KIND_NAME.get(kind, kind)}: {type(e).__name__}"
    return ""


def pil_to_pixmap(img, scale: float = 1.0, smooth: bool = False) -> QPixmap:
    """PIL-Bild (Modus 1/L/RGB) -> QPixmap, auf `scale` vergrößert (Standard: scharfe Pixel)."""
    im = img.convert("L")
    data = im.tobytes()
    qi = QImage(data, im.width, im.height, im.width, QImage.Format_Grayscale8).copy()
    if scale != 1.0:
        w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
        qi = qi.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation if smooth else Qt.FastTransformation)
    return QPixmap.fromImage(qi)


def render_object(obj: BarcodeObject, tape_mm: int = 12):
    """Nur dieses Objekt auf einem Label der Bandbreite rendern, Ruhezone links (für Vorschauen)."""
    from . import render
    lab = Label(tape_mm=tape_mm if tape_mm in (12, 24) else 12)
    o = dataclasses.replace(obj, box=dataclasses.replace(obj.box, x=lab.margin_along))
    if hasattr(obj, ECC_ATTR):
        set_ecc(o, get_ecc(obj))
    lab.objects.append(o)
    return render.render(lab)


def fit_box(obj: BarcodeObject, label: Optional[Label]) -> None:
    """Box nach Art/Daten anpassen: QR quadratisch (Kante = Höhe), Code 128 Breite nach Modulzahl."""
    if obj.symbology == "qr":
        obj.box.width = round(obj.box.height, 3)
        return
    try:
        from .inserts import code128_width
        obj.box.width = round(code128_width(obj.data), 3)
    except Exception:
        pass


class Section(QWidget):
    """Aufklappbarer Abschnitt: fette Überschrift mit Pfeil, eingerückter Inhalt, dünne Linie darunter."""

    def __init__(self, title: str, open_: bool = True, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 4)
        lay.setSpacing(3)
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
        self.body_lay.setContentsMargins(16, 0, 2, 2)
        self.body_lay.setSpacing(5)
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

    def add(self, w) -> None:
        if isinstance(w, QWidget):
            self.body_lay.addWidget(w)
        else:
            self.body_lay.addLayout(w)


# ---------------------------------------------------------------- Protokoll wählen

class ProtocolDialog(QDialog):
    """Barcode-Art wählen. exec_() -> "qr" | "code128" | None."""

    def __init__(self, parent=None, current: str = "qr"):
        super().__init__(parent)
        self.setWindowTitle("Barcode")
        self.kind: Optional[str] = None
        self.resize(680, 440)
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        t1 = QLabel("<b>Protokoll</b>")
        t2 = QLabel("<b>Beispiel</b>")
        grid.addWidget(t1, 0, 0)
        grid.addWidget(t2, 0, 1)

        self.list = QListWidget()
        self.list.setMinimumWidth(230)
        self.list.setSpacing(2)
        for kind, name, enabled, _info in PROTOCOLS:
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, kind)
            if not enabled:
                it.setFlags(it.flags() & ~(Qt.ItemIsEnabled | Qt.ItemIsSelectable))
                it.setToolTip(LATER)
                it.setForeground(QColor("#a0a0a8"))
            self.list.addItem(it)
        grid.addWidget(self.list, 1, 0, 2, 1)

        self.example = QLabel()
        self.example.setAlignment(Qt.AlignCenter)
        self.example.setMinimumSize(220, 170)
        self.example.setStyleSheet("background: white; border: 1px solid #dcdce0")
        grid.addWidget(self.example, 1, 1)

        self.info = QGridLayout()
        self.info.setHorizontalSpacing(8)
        self.info.setVerticalSpacing(4)
        self.info.setColumnStretch(1, 1)
        self.info_fields = {}
        for row, key in enumerate(("Verwendung", "Format", "Zeichen", "Anzahl von Stellen")):
            k = QLabel(f"{key}:")
            k.setStyleSheet("color: #505056")
            v = QLabel()
            v.setWordWrap(True)
            self.info_fields[key] = v
            self.info.addWidget(k, row, 0, Qt.AlignTop)
            self.info.addWidget(v, row, 1, Qt.AlignTop)
        iw = QWidget()
        iw.setMinimumWidth(280)
        iw.setLayout(self.info)
        grid.addWidget(iw, 2, 1, Qt.AlignTop)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 3)
        lay.addLayout(grid, 1)

        self.buttons = QDialogButtonBox()
        self.btn_ok = self.buttons.addButton("OK", QDialogButtonBox.AcceptRole)
        self.btn_ok.setDefault(True)
        self.buttons.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)

        self.list.currentItemChanged.connect(lambda cur, _prev: self._show(cur))
        self.list.itemDoubleClicked.connect(lambda it: self.accept() if it.flags() & Qt.ItemIsEnabled else None)
        self.select(current if current in ("qr", "code128") else "qr")

    def select(self, kind: str) -> None:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == kind:
                self.list.setCurrentRow(i)
                return

    def current_kind(self) -> Optional[str]:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it is not None and it.flags() & Qt.ItemIsEnabled else None

    def _show(self, it: Optional[QListWidgetItem]) -> None:
        kind = it.data(Qt.UserRole) if it is not None else None
        entry = next((p for p in PROTOCOLS if p[0] == kind), None)
        self.btn_ok.setEnabled(bool(entry and entry[2]))
        if entry is None:
            return
        for key, val in zip(self.info_fields, entry[3]):
            self.info_fields[key].setText(val)
        if not entry[2]:
            self.example.setText(LATER)
            return
        try:
            obj = _sample_object(kind)
            img = render_object(obj, 24)
            # Ruhezone längs wegschneiden, dann ganzzahlig vergrößern, bis es in die Fläche passt
            img = img.crop((0, 0, img.width, img.height))
            k = max(1, min(170 // max(1, img.height), 210 // max(1, img.width)))
            self.example.setPixmap(pil_to_pixmap(img, k))
        except Exception as e:  # Vorschau ist nur Beiwerk
            self.example.setText(f"(keine Vorschau: {type(e).__name__})")

    def accept(self) -> None:
        self.kind = self.current_kind()
        if self.kind is None:
            return
        super().accept()

    def exec_(self) -> Optional[str]:  # type: ignore[override]
        """Anders als QDialog: liefert die gewählte Art ("qr"/"code128") oder None bei Abbrechen."""
        self.kind = None
        r = super().exec_()
        return self.kind if r == QDialog.Accepted else None

    exec = exec_


def _sample_object(kind: str) -> BarcodeObject:
    lab = Label(tape_mm=24)
    from .inserts import make_barcode
    o = make_barcode(lab, SAMPLE_DATA.get(kind, "ABC"), kind)
    o.show_text = kind == "code128"
    return o


# ---------------------------------------------------------------- WLAN-Helfer

class WifiDialog(QDialog):
    """SSID, Passwort, Verschlüsselung -> wifi_string()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("WLAN-Zugang als QR-Code")
        f = QFormLayout(self)
        self.ssid = QLineEdit()
        self.ssid.setPlaceholderText("Netzwerkname")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.security = QComboBox()
        for key, text in WIFI_SECURITY:
            self.security.addItem(text, key)
        self.hidden = QCheckBox("Verstecktes Netz (SSID wird nicht gesendet)")
        f.addRow("SSID:", self.ssid)
        f.addRow("Verschlüsselung:", self.security)
        f.addRow("Passwort:", self.password)
        f.addRow("", self.hidden)
        note = QLabel("Achtung: Das Passwort steht danach lesbar im QR-Code und in der .lbx-Datei.")
        note.setWordWrap(True)
        note.setStyleSheet("color: gray")
        f.addRow(note)
        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton("OK", QDialogButtonBox.AcceptRole)
        bb.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.security.currentIndexChanged.connect(self._sync)
        self.ssid.textChanged.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        open_ = self.security.currentData() == "nopass"
        self.password.setEnabled(not open_)
        self.btn_ok.setEnabled(bool(self.ssid.text()))

    def result_string(self) -> str:
        return wifi_string(self.ssid.text(), self.password.text(), self.security.currentData(),
                           self.hidden.isChecked())


# ---------------------------------------------------------------- Eigenschaften

class BarcodeTab(QWidget):
    """Eigenschaften eines BarcodeObject; ändert das Objekt direkt und meldet `changed`."""

    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.obj: Optional[BarcodeObject] = None
        self.label: Optional[Label] = None
        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(0)
        sa.setWidget(inner)
        outer.addWidget(sa)

        # Protokoll
        s = Section("Protokoll")
        self.proto_name = QLabel("QR-Code")
        s.add(self.proto_name)
        self.btn_change = QPushButton("Ändern…")
        self.btn_change.clicked.connect(self.change_protocol)
        s.add(self.btn_change)
        self.ecc_row = QWidget()
        r = QHBoxLayout(self.ecc_row)
        r.setContentsMargins(0, 0, 0, 0)
        r.addWidget(QLabel("Fehlerkorrektur:"))
        self.ecc = QComboBox()
        for key, text in ECC_LEVELS:
            self.ecc.addItem(text, key)
        self.ecc.setToolTip("Wie viel vom Code beschädigt sein darf. Höher = mehr Module, also kleinere Punkte.\n"
                            "Hinweis: Druckbild nutzt vorerst immer M (TODO render.py).")
        self.ecc.currentIndexChanged.connect(self._ecc_changed)
        # schmale rechte Leiste im Editor: lange Einträge dürfen das Feld nicht verbreitern
        self.ecc.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.ecc.setMinimumContentsLength(3)
        r.addWidget(self.ecc, 1)
        s.add(self.ecc_row)
        lay.addWidget(s)

        # Daten
        s = Section("Daten")
        self.chars_info = QLabel("Zeichen: Alle Zeichen")
        s.add(self.chars_info)
        self.data = QPlainTextEdit()
        self.data.setPlaceholderText("Inhalt des Barcodes, z. B. https://…")
        self.data.setFixedHeight(80)
        self.data.textChanged.connect(self._data_changed)
        s.add(self.data)
        quick = QHBoxLayout()
        self.btn_url = QPushButton("URL")
        self.btn_url.setToolTip("Vorlage https:// einsetzen")
        self.btn_wifi = QPushButton("WLAN …")
        self.btn_wifi.setToolTip("WLAN-Zugang (SSID, Passwort) als QR-Code, Handys verbinden sich direkt")
        self.btn_text = QPushButton("Text")
        self.btn_text.setToolTip("Feld leeren für freien Text")
        self.btn_url.clicked.connect(self.fill_url)
        self.btn_wifi.clicked.connect(self.fill_wifi)
        self.btn_text.clicked.connect(lambda: self.set_data(""))
        for b in (self.btn_url, self.btn_wifi, self.btn_text):
            quick.addWidget(b)
        s.add(quick)
        self.error = QLabel()
        self.error.setStyleSheet("color: #c0392b")
        self.error.setWordWrap(True)
        self.error.hide()
        s.add(self.error)
        lay.addWidget(s)

        # Nummerierung: nur Platzhalter wie im Original (zugeklappt)
        s = Section("Nummerierung", open_=False)
        n = QLabel(f"Fortlaufende Nummern: {LATER}.")
        n.setStyleSheet("color: gray")
        n.setWordWrap(True)
        s.add(n)
        lay.addWidget(s)

        # Anzeige
        s = Section("Anzeige")
        self.show_text = QCheckBox("Klartext anzeigen")
        self.show_text.setToolTip("Inhalt lesbar unter den Code drucken")
        self.show_text.toggled.connect(self._show_text_changed)
        s.add(self.show_text)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(90)
        self.preview.setStyleSheet("background: #6e6e73; padding: 6px")
        s.add(self.preview)
        self.size_info = QLabel()
        self.size_info.setStyleSheet("color: gray")
        s.add(self.size_info)
        lay.addWidget(s)
        lay.addStretch(1)
        self.setEnabled(False)

    # -- Ziel setzen / anzeigen
    def set_target(self, obj: Optional[BarcodeObject], label: Optional[Label] = None) -> None:
        self.obj, self.label = obj, label
        self.setEnabled(obj is not None)
        if obj is None:
            return
        self._loading = True
        try:
            self.data.setPlainText(obj.data)
            self.show_text.setChecked(obj.show_text)
            self.ecc.setCurrentIndex([k for k, _ in ECC_LEVELS].index(get_ecc(obj)))
            self._sync_kind()
        finally:
            self._loading = False
        self._refresh()

    def _sync_kind(self) -> None:
        kind = self.obj.symbology if self.obj else "qr"
        self.proto_name.setText("QR-Code" if kind == "qr" else "CODE128")
        self.ecc_row.setVisible(kind == "qr")
        self.btn_wifi.setEnabled(kind == "qr")
        self.chars_info.setText("Zeichen: Alle Zeichen" if kind == "qr"
                                else "Zeichen: ASCII 32–126 (keine Umlaute, kein Emoji)")

    def _refresh(self) -> None:
        if self.obj is None:
            return
        err = validate(self.obj.symbology, self.obj.data)
        self.error.setText(err if self.obj.data else "")
        self.error.setVisible(bool(self.obj.data and err))
        tape = self.label.tape_mm if self.label is not None else 12
        try:
            img = render_object(self.obj, tape)
            k = max(1, min(4, 120 // max(1, img.height)))
            if img.width * k > 360:
                k = max(1, 360 // max(1, img.width))
            self.preview.setPixmap(pil_to_pixmap(img, k))
        except Exception as e:
            self.preview.setText(f"Fehler: {type(e).__name__}")
        b = self.obj.box
        mm = 25.4 / 72
        self.size_info.setText(f"Größe: {b.width * mm:.1f} × {b.height * mm:.1f} mm")

    def _emit(self) -> None:
        self._refresh()
        if not self._loading:
            self.changed.emit()

    # -- Änderungen
    def set_data(self, text: str) -> None:
        self.data.setPlainText(text)          # löst _data_changed aus
        self.data.setFocus()

    def _data_changed(self) -> None:
        if self.obj is None or self._loading:
            return
        self.obj.data = self.data.toPlainText()
        fit_box(self.obj, self.label)
        self._emit()

    def _show_text_changed(self, on: bool) -> None:
        if self.obj is None or self._loading:
            return
        self.obj.show_text = on
        self._emit()

    def _ecc_changed(self, _i: int) -> None:
        if self.obj is None or self._loading:
            return
        set_ecc(self.obj, self.ecc.currentData())
        self._emit()

    def set_kind(self, kind: str) -> None:
        if self.obj is None or kind not in ("qr", "code128") or kind == self.obj.symbology:
            return
        self.obj.symbology = kind
        fit_box(self.obj, self.label)
        self._sync_kind()
        self._emit()

    def change_protocol(self) -> Optional[str]:
        if self.obj is None:
            return None
        kind = ProtocolDialog(self, self.obj.symbology).exec_()
        if kind:
            self.set_kind(kind)
        return kind

    def fill_url(self) -> None:
        cur = self.data.toPlainText()
        if not cur.startswith(("http://", "https://")):
            self.set_data("https://")
        c = self.data.textCursor()
        c.movePosition(c.End)
        self.data.setTextCursor(c)

    def fill_wifi(self) -> Optional[str]:
        dlg = WifiDialog(self)
        if dlg.exec_() != QDialog.Accepted:
            return None
        s = dlg.result_string()
        self.set_data(s)
        return s


class BarcodeEditDialog(QDialog):
    """BarcodeTab mit OK/Abbrechen; OK erst bei gültigen Daten (wie das Original: OK grau ohne Daten)."""

    def __init__(self, obj: BarcodeObject, label: Optional[Label] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Barcode")
        self.resize(440, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 8)
        self.tab = BarcodeTab(self)
        lay.addWidget(self.tab, 1)
        bb = QDialogButtonBox()
        self.btn_ok = bb.addButton("OK", QDialogButtonBox.AcceptRole)
        bb.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.tab.changed.connect(self._sync)
        self.tab.set_target(obj, label)
        self._sync()

    def _sync(self) -> None:
        o = self.tab.obj
        self.btn_ok.setEnabled(bool(o and o.data and not validate(o.symbology, o.data)))

    def sizeHint(self) -> QSize:
        return QSize(440, 600)


def insert_barcode_flow(parent, label: Label, data: str = "") -> Optional[BarcodeObject]:
    """Wie der Knopf „Barcode“: Protokoll wählen, Daten eingeben, Objekt über inserts.make_barcode bauen.
    Liefert das fertige Objekt (noch NICHT in label.objects) oder None bei Abbrechen."""
    kind = ProtocolDialog(parent).exec_()
    if not kind:
        return None
    draft = BarcodeObject(box=Box(0, 0, 10, label.tape_width - 2 * label.margin_across),
                          symbology=kind, data=data, show_text=(kind == "code128"))
    dlg = BarcodeEditDialog(draft, label, parent)
    if dlg.exec_() != QDialog.Accepted:
        return None
    from .inserts import make_barcode
    o = dlg.tab.obj
    obj = make_barcode(label, o.data, o.symbology)
    obj.show_text = o.show_text
    if o.symbology == "qr":
        set_ecc(obj, get_ecc(o))
    return obj
