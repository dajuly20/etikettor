# SPDX-License-Identifier: GPL-3.0-or-later
"""Druckdialog (eigener Code), Aufbau angelehnt an den gewohnten Druckdialog von P-touch Editor:

  links   Drucker · Kopien · Qualität (fest 180 × 180 dpi) · Optionen (Schnitt-Skizze + Autoschnitt, Kettendruck,
          Spezialband (kein Schnitt), Spiegeldruck) · [Mehr: CUPS-Host]
  rechts  große Vorschau (render.render, exaktes Druckbild) mit „× N“, Zoom − 100 % +
  unten   Mehr · Probelauf · Anzahl der Etiketten · Drucken · Abbrechen

Zusätzlich unsere Druckregel (Bandbreite vor jedem Druck bestätigen): Drucken geht erst, wenn „Ja, <12|24> mm Band ist eingelegt“
angehakt ist; nach jedem Druck wird der Haken zurückgesetzt. Liegt ein Druckerstatus vor (printerstatus.PrinterStatus,
„Band prüfen“ bzw. „Drucker fragen“), steht neben dem Haken „Drucker meldet 12 mm“; meldet der Drucker eine andere
Bandbreite als das Etikett, erscheint eine Warnung und Drucken bleibt gesperrt. Der Haken wird nie vorab gesetzt.
„Probelauf“ ruft print_label(dry_run=True) auf (ptouch-Treiber offline, druckt nichts) und zeigt das Ergebnis.

print_label bekommt queue, host, dry_run, copies, auto_cut, chain, mirror. Kennt die installierte Fassung einen
Parameter nicht (TypeError „unexpected keyword argument“), wird ohne ihn erneut aufgerufen und ein Hinweis gezeigt;
fehlt `copies`, gehen die Kopien als einzelne Aufträge raus.
"""
from __future__ import annotations

import inspect
import re
import subprocess
from typing import Callable

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QTransform
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from .barcodedialog import pil_to_pixmap
from .i18n import _
from .model import Label

PRINT_DPI = 180
OPTIONAL_KWARGS = ("copies", "auto_cut", "chain", "mirror")
ZOOM_STEPS = [25, 50, 75, 100, 150, 200, 300, 400, 600, 800]


def list_queues() -> list[str]:
    """CUPS-Warteschlangen (lpstat -e); PT-P700 steht immer drin und vorne."""
    names: list[str] = []
    try:
        r = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=3)
        names = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    except Exception:
        pass
    return ["PT-P700"] + [n for n in names if n != "PT-P700"]


def call_print_label(fn: Callable, label: Label, **kwargs):
    """fn(label, **kwargs); unbekannte optionale Parameter weglassen. Liefert (Ergebnis, weggelassene Namen)."""
    dropped: list[str] = []
    try:
        params = inspect.signature(fn).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            for k in OPTIONAL_KWARGS:
                if k in kwargs and k not in params:
                    kwargs.pop(k)
                    dropped.append(k)
    except (TypeError, ValueError):
        pass
    while True:
        try:
            return fn(label, **kwargs), dropped
        except TypeError as e:
            m = re.search(r"unexpected keyword argument '(\w+)'", str(e))
            if not m or m.group(1) not in kwargs or m.group(1) not in OPTIONAL_KWARGS:
                raise
            kwargs.pop(m.group(1))
            dropped.append(m.group(1))


class CutSketch(QWidget):
    """Kleine Skizze: Vorlauf + drei Labels „ABC“, Schnittlinien je nach Optionen, gespiegelt bei Spiegeldruck."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.auto_cut = True
        self.chain = False
        self.special = False
        self.mirror = False
        self.setFixedHeight(64)
        self.setMinimumWidth(200)

    def set_options(self, auto_cut: bool, chain: bool, special: bool, mirror: bool) -> None:
        self.auto_cut, self.chain, self.special, self.mirror = auto_cut, chain, special, mirror
        self.update()

    def cut_positions(self) -> list[int]:
        """Indizes der Schnitte: 0 = nach Vorlauf, 1..3 = nach Label 1..3 (für Tests und Zeichnen)."""
        if self.special:
            return []
        cuts = [0]
        if self.auto_cut:
            cuts += [1, 2]
        if not self.chain:
            cuts.append(3)
        return cuts

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        lab_w, lead_w, gap = 46, 12, 6
        total = lead_w + 3 * (lab_w + gap) + 14
        x0 = (w - total) / 2
        y, bh = h / 2 - 11, 22
        # Band als hellgrauer Streifen
        p.fillRect(QRectF(x0 - 4, y - 5, total + 8, bh + 10), QColor("#f2f2f4"))
        pen = QPen(QColor("#303034"), 1.4)
        p.setPen(pen)
        p.drawRect(QRectF(x0, y + 4, lead_w, bh - 8))            # Vorlauf
        f = QFont()
        f.setBold(True)
        f.setPointSizeF(8)
        p.setFont(f)
        xs = []
        x = x0 + lead_w + gap
        for _i in range(3):
            r = QRectF(x, y, lab_w, bh)
            p.drawRect(r)
            if self.mirror:
                p.save()
                p.translate(r.center())
                p.setTransform(QTransform().scale(-1, 1), True)
                p.translate(-r.center())
                p.drawText(r, Qt.AlignCenter, "ABC")
                p.restore()
            else:
                p.drawText(r, Qt.AlignCenter, "ABC")
            xs.append(x)
            x += lab_w + gap
        # Schnittpositionen: zwischen Vorlauf und Label 1, zwischen Labels, nach dem letzten
        cut_x = [x0 + lead_w + gap / 2] + [xs[i] + lab_w + gap / 2 for i in range(3)]
        cut_pen = QPen(QColor("#c0392b"), 1.6, Qt.DashLine)
        p.setPen(cut_pen)
        for i in self.cut_positions():
            cx = cut_x[i]
            p.drawLine(QPointF(cx, y - 7), QPointF(cx, y + bh + 7))
        if self.chain and not self.special:
            # Kettendruck: Band läuft weiter (Klammer am Ende wie „nicht abgeschnitten“)
            p.setPen(QPen(QColor("#303034"), 1.4))
            ex = cut_x[3] + 2
            p.drawArc(QRectF(ex - 6, y - 6, 10, bh + 12), -90 * 16, 180 * 16)
        p.end()


class PreviewView(QWidget):
    """Grauer Hintergrund, „× N“ und das Label-Bild in der gewählten Zoomstufe (100 % = Originalgröße)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("PreviewView { background: #ececee }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        canvas = QWidget()
        canvas.setStyleSheet("background: #ececee")
        cl = QVBoxLayout(canvas)
        cl.setContentsMargins(16, 16, 16, 16)
        row = QHBoxLayout()
        self.count = QLabel("× 1")
        self.count.setStyleSheet("color: #303034; font-weight: bold")
        row.addWidget(self.count, 0, Qt.AlignTop)
        self.image = QLabel()
        self.image.setStyleSheet("background: white; border: 1px solid #c8c8cc")
        row.addWidget(self.image, 0, Qt.AlignTop)
        row.addStretch(1)
        cl.addLayout(row)
        cl.addStretch(1)
        self.scroll.setWidget(canvas)
        lay.addWidget(self.scroll, 1)
        zr = QHBoxLayout()
        zr.setContentsMargins(8, 4, 12, 8)
        zr.addStretch(1)
        self.btn_minus = QToolButton()
        self.btn_minus.setText("−")
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(56)
        self.zoom_label.setStyleSheet("background: white; border: 1px solid #c8c8cc; padding: 2px")
        self.btn_plus = QToolButton()
        self.btn_plus.setText("+")
        for wdg in (self.btn_minus, self.zoom_label, self.btn_plus):
            zr.addWidget(wdg)
        lay.addLayout(zr)
        self.btn_minus.clicked.connect(lambda: self.step_zoom(-1))
        self.btn_plus.clicked.connect(lambda: self.step_zoom(+1))
        self.img = None
        self.zoom = 100
        self.mirror = False

    def set_mirror(self, on: bool) -> None:
        self.mirror = on
        self._apply()

    def set_image(self, img) -> None:
        self.img = img
        self._apply()

    def set_error(self, text: str) -> None:
        self.img = None
        self.image.setText(text)

    def set_count(self, n: int) -> None:
        self.count.setText(f"× {n}")

    def step_zoom(self, d: int) -> None:
        i = min(range(len(ZOOM_STEPS)), key=lambda k: abs(ZOOM_STEPS[k] - self.zoom))
        self.zoom = ZOOM_STEPS[max(0, min(len(ZOOM_STEPS) - 1, i + d))]
        self._apply()

    def _apply(self) -> None:
        self.zoom_label.setText(f"{self.zoom} %")
        if self.img is None:
            return
        screen_dpi = self.logicalDpiX() or 96
        scale = screen_dpi / PRINT_DPI * self.zoom / 100
        img = self.img.transpose(0) if self.mirror else self.img      # 0 = FLIP_LEFT_RIGHT
        pm = pil_to_pixmap(img, scale, smooth=scale < 1)
        self.image.setPixmap(pm)
        self.image.setFixedSize(pm.width() + 2, pm.height() + 2)


def _heading(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet("font-weight: bold; margin-top: 6px")
    return lab


def _hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: #dcdce0")
    return line


class PrintDialog(QDialog):
    """Druckdialog. Drucken erst nach Bandbestätigung; Probelauf druckt nie."""

    def __init__(self, label: Label, parent=None, queue: str = "PT-P700", render_module=None,
                 printer_status=None, query_status: Callable | None = None):
        super().__init__(parent)
        self.label = label
        self.printer_status = None
        self._tape_mismatch = False
        self._query_status = query_status
        self.setWindowTitle(_("Print"))
        self.resize(980, 620)
        self.printed = False
        self.failed = False
        self.last_result = ""
        self.notes: list[str] = []
        if render_module is None:
            try:
                from . import render as render_module
            except Exception:
                render_module = None
        self.render = render_module
        can_print = self.render is not None and hasattr(self.render, "print_label")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        root.addLayout(body, 1)

        # ---- linke Spalte
        left = QWidget()
        left.setFixedWidth(320)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(16, 10, 14, 10)
        ll.setSpacing(4)

        ll.addWidget(_heading(_("Printer")))
        self.queue = QComboBox()
        self.queue.setEditable(True)
        qs = list_queues()
        if queue and queue not in qs:
            qs.insert(0, queue)
        self.queue.addItems(qs)
        self.queue.setCurrentText(queue or "PT-P700")
        self.queue.setToolTip(_("CUPS queue (lpstat -e)"))
        ll.addWidget(self.queue)
        ll.addWidget(_hline())

        ll.addWidget(_heading(_("Copies")))
        self.copies = QSpinBox()
        self.copies.setRange(1, 200)
        self.copies.setValue(1)
        self.copies.setFixedWidth(100)
        ll.addWidget(self.copies)
        ll.addWidget(_hline())

        ll.addWidget(_heading(_("Quality")))
        self.quality = QComboBox()
        self.quality.addItem(_("Standard 180 × 180 dpi"))
        self.quality.setEnabled(False)
        self.quality.setToolTip(_("The PT-P700 prints at 180 dpi."))
        ll.addWidget(self.quality)
        ll.addWidget(_hline())

        ll.addWidget(_heading(_("Options")))
        self.sketch = CutSketch()
        ll.addWidget(self.sketch)
        self.auto_cut = QCheckBox(_("Auto cut"))
        self.auto_cut.setChecked(True)
        self.auto_cut.setToolTip(_("Cut after each label"))
        self.chain = QCheckBox(_("Chain printing"))
        self.chain.setToolTip(_("Do not cut or feed after the last label (saves tape on the next print)"))
        self.special = QCheckBox(_("Special tape (no cut)"))
        self.special.setToolTip(_("For tapes that must not be cut (e.g. fabric, heat-shrink tubing)"))
        self.mirror = QCheckBox(_("Mirror printing"))
        self.mirror.setToolTip(_("Print mirror-inverted (for clear tape, readable from the back)"))
        for c in (self.auto_cut, self.chain, self.special):
            ll.addWidget(c)
        ll.addSpacing(8)
        ll.addWidget(self.mirror)
        ll.addWidget(_hline())

        # Mehr: CUPS-Host
        self.more = QWidget()
        ml = QVBoxLayout(self.more)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(_heading(_("CUPS host")))
        self.host = QLineEdit()
        self.host.setPlaceholderText(_("empty = local CUPS"))
        ml.addWidget(self.host)
        self.more.hide()
        ll.addWidget(self.more)
        ll.addStretch(1)

        sa = QScrollArea()
        sa.setWidget(left)
        sa.setWidgetResizable(True)
        sa.setFixedWidth(336)
        sa.setFrameShape(QFrame.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Bandbestätigung (unsere Regel), auffällig
        self.tape_box = QFrame()
        self.tape_box.setStyleSheet("QFrame#tape { background: #fff4ce; border: 1px solid #e0b500; "
                                    "border-radius: 4px; }")
        self.tape_box.setObjectName("tape")
        tl = QVBoxLayout(self.tape_box)
        tl.setContentsMargins(8, 6, 8, 6)
        q = QLabel("<b>{}</b><br>{}".format(_("Is {mm} mm tape loaded?").format(mm=label.tape_mm),
                                            _("Check the preview, then confirm.")))
        q.setWordWrap(True)
        tl.addWidget(q)
        self.confirm = QCheckBox(_("Yes, {mm} mm tape is loaded").format(mm=label.tape_mm))
        self.confirm.setStyleSheet("font-weight: bold")
        tl.addWidget(self.confirm)
        # Druckerstatus (nur Hinweis; der Haken oben bleibt immer Sache des Benutzers)
        prow = QHBoxLayout()
        prow.setContentsMargins(0, 0, 0, 0)
        self.printer_note = QLabel()
        self.printer_note.setWordWrap(True)
        self.printer_note.hide()
        prow.addWidget(self.printer_note, 1)
        self.btn_ask = QToolButton()
        self.btn_ask.setText(_("Ask printer"))
        self.btn_ask.setToolTip(_("Ask the printer which tape is loaded (USB, never prints)"))
        self.btn_ask.setVisible(query_status is not None)
        self.btn_ask.clicked.connect(self.ask_printer)
        prow.addWidget(self.btn_ask, 0, Qt.AlignTop)
        tl.addLayout(prow)

        # Bandbestätigung steht fest unter den Optionen (scrollt nie weg)
        lcol = QVBoxLayout()
        lcol.setContentsMargins(0, 0, 0, 0)
        lcol.addWidget(sa, 1)
        tw = QWidget()
        twl = QVBoxLayout(tw)
        twl.setContentsMargins(12, 4, 12, 8)
        twl.addWidget(self.tape_box)
        tw.setFixedWidth(336)
        lcol.addWidget(tw)
        body.addLayout(lcol)

        # ---- Vorschau rechts
        right = QVBoxLayout()
        right.setSpacing(0)
        self.preview = PreviewView()
        self.preview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        right.addWidget(self.preview, 1)
        self.output = QLabel()
        self.output.setWordWrap(True)
        self.output.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.output.setStyleSheet("background: #ececee; padding: 4px 16px; color: #303034")
        self.output.hide()
        right.addWidget(self.output)
        body.addLayout(right, 1)

        # ---- untere Leiste
        root.addWidget(_hline())
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 8, 16, 10)
        self.btn_more = QPushButton(_("More"))
        self.btn_more.setCheckable(True)
        self.btn_more.toggled.connect(self._toggle_more)
        self.btn_dry = QPushButton(_("Dry run"))
        self.btn_dry.setToolTip(_("Run the printer driver offline, print nothing"))
        bar.addWidget(self.btn_more)
        bar.addWidget(self.btn_dry)
        bar.addStretch(1)
        self.count_label = QLabel()
        bar.addWidget(self.count_label)
        bar.addSpacing(8)
        self.btn_print = QPushButton(_("Print"))
        self.btn_print.setDefault(True)
        self.btn_print.setStyleSheet("QPushButton:enabled { background: #1f6feb; color: white; "
                                     "padding: 4px 14px; border-radius: 3px; }")
        self.btn_cancel = QPushButton(_("Cancel"))
        bar.addWidget(self.btn_print)
        bar.addWidget(self.btn_cancel)
        root.addLayout(bar)

        # ---- Verbindungen
        for c in (self.auto_cut, self.chain, self.special, self.mirror):
            c.toggled.connect(self._options_changed)
        self.copies.valueChanged.connect(self._count_changed)
        self.confirm.toggled.connect(self._sync_buttons)
        self.btn_dry.clicked.connect(self.dry_run)
        self.btn_print.clicked.connect(self.do_print)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_dry.setEnabled(can_print)
        self.confirm.setEnabled(can_print)
        self._can_print = can_print

        self._render_preview()
        self._options_changed()
        self._count_changed()
        self.set_printer_status(printer_status)
        self._sync_buttons()

    # ---- Anzeige
    def _render_preview(self) -> None:
        if self.render is None or not hasattr(self.render, "render"):
            self.preview.set_error(_("Module etikettor.render is missing: no preview, printing not possible."))
            return
        try:
            self.preview.set_image(self.render.render(self.label))
        except Exception as e:
            self.preview.set_error(_("Rendering error: {error}").format(error=e))

    def _toggle_more(self, on: bool) -> None:
        self.more.setVisible(on)
        self.btn_more.setText(_("Less") if on else _("More"))

    def _options_changed(self, *_a) -> None:
        special = self.special.isChecked()
        self.auto_cut.setEnabled(not special)
        self.chain.setEnabled(not special)
        self.sketch.set_options(self.auto_cut.isChecked() and not special, self.chain.isChecked() and not special,
                                special, self.mirror.isChecked())
        self.preview.set_mirror(self.mirror.isChecked())

    def _count_changed(self, *_a) -> None:
        n = self.copies.value()
        self.preview.set_count(n)
        self.count_label.setText(_("Number of labels (1-200): {n}").format(n=f"<b>{n}</b>"))

    def _sync_buttons(self, *_a) -> None:
        self.btn_print.setEnabled(self._can_print and self.confirm.isChecked() and not self._tape_mismatch)

    # ---- Druckerstatus
    def set_printer_status(self, st) -> None:
        """Zeigt, was der Drucker meldet. Andere Bandbreite -> Warnung, Drucken gesperrt. Setzt nie den Haken."""
        self.printer_status = st
        self._tape_mismatch = False
        width = getattr(st, "tape_mm", None)
        if st is None:
            self.printer_note.hide()
        elif width is None:
            self.printer_note.setText(_("Printer reports: {status}").format(status=st.summary()))
            self.printer_note.setStyleSheet("color: #8a5a00")
            self.printer_note.show()
        elif width != self.label.tape_mm:
            self._tape_mismatch = True
            self.printer_note.setText("<b>{}</b>".format(
                _("The printer reports {loaded} mm tape, but this label is for {mm} mm tape. "
                  "Change the tape (or the label) before printing.").format(loaded=width, mm=self.label.tape_mm)))
            self.printer_note.setStyleSheet("color: #b3261e")
            self.printer_note.show()
        else:
            self.printer_note.setText(_("Printer reports {mm} mm").format(mm=width))
            self.printer_note.setStyleSheet("color: #2e7d32")
            self.printer_note.show()
        self._sync_buttons()

    def ask_printer(self) -> None:
        """Drucker erneut fragen (kurzer Timeout); Fehler erscheinen als Hinweis, der Dialog bleibt benutzbar."""
        if self._query_status is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            st = self._query_status()
        except Exception as e:
            st = None
            # alte Meldung (auch eine Warnung „falsches Band“) bleibt stehen, Fehler kommt dazu
            old = self.printer_note.text() if self.printer_status is not None else ""
            self.printer_note.setText((old + "<br>" if old else "") + _("Printer not asked: {error}").format(
                error=str(e).replace("<", "&lt;")))
            if not self._tape_mismatch:
                self.printer_note.setStyleSheet("color: #8a5a00")
            self.printer_note.show()
        finally:
            QApplication.restoreOverrideCursor()
        if st is not None:
            self.set_printer_status(st)

    def _show(self, text: str) -> None:
        self.output.setText(text)
        self.output.show()

    # ---- Einstellungen
    @property
    def settings(self) -> dict:
        special = self.special.isChecked()
        return {
            "queue": self.queue.currentText().strip() or "PT-P700",
            "host": self.host.text().strip() or None,
            "copies": self.copies.value(),
            "auto_cut": self.auto_cut.isChecked() and not special,
            "chain": self.chain.isChecked() and not special,
            "special_tape": special,
            "mirror": self.mirror.isChecked(),
            "tape_mm": self.label.tape_mm,
            "tape_confirmed": self.confirm.isChecked(),
        }

    def _kwargs(self, dry: bool) -> dict:
        s = self.settings
        return {"queue": s["queue"], "host": s["host"], "dry_run": dry, "copies": s["copies"],
                "auto_cut": s["auto_cut"], "chain": s["chain"], "mirror": s["mirror"]}

    # ---- Aktionen
    def _call(self, dry: bool) -> str:
        kw = self._kwargs(dry)
        copies = kw["copies"]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.failed = False
        try:
            res, dropped = call_print_label(self.render.print_label, self.label, **kw)
            results = [str(res)]
            if "copies" in dropped and not dry and copies > 1:
                for _i in range(copies - 1):
                    results.append(str(self.render.print_label(self.label, **{k: v for k, v in kw.items()
                                                                            if k not in dropped})))
            self.notes = []
            for k in dropped:
                if k == "copies":
                    if copies > 1:
                        self.notes.append(_("Copies: sent as separate jobs") if not dry
                                          else _("Copies: the print function does not know this parameter yet"))
                elif kw.get(k):
                    self.notes.append(_("{option}: not supported by the print function yet, ignored").format(option=k))
            result = "; ".join(results)
            text = (_("Dry run (nothing printed): {result}") if dry else _("Printed: {result}")).format(result=result)
            if self.notes:
                text += "\n" + _("Note: {notes}").format(notes="; ".join(self.notes))
        except Exception as e:
            self.failed = True
            text = _("Error: {kind}: {message}").format(kind=type(e).__name__, message=e)
        finally:
            QApplication.restoreOverrideCursor()
        self.last_result = text
        self._show(text)
        return text

    def dry_run(self) -> str:
        if not self._can_print:
            return ""
        return self._call(dry=True)

    def do_print(self) -> str:
        if not (self._can_print and self.confirm.isChecked()) or self._tape_mismatch:
            return ""
        text = self._call(dry=False)
        if not self.failed:
            self.printed = True
            self.btn_cancel.setText(_("Close"))
        self.confirm.setChecked(False)          # nächster Druck braucht neue Bestätigung
        return text
