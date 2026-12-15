# SPDX-License-Identifier: GPL-3.0-or-later
"""Fabriken für neue Objekte, wie die Knöpfe Rahmen, Form, Datum/Uhrzeit und Barcode in P-touch Editor.

Die Funktionen fügen nichts ins Label ein, sie liefern nur das fertige Objekt (Position hinter dem letzten Objekt bzw.
über den ganzen Druckbereich, eindeutiger Name wie P-touch: Rahmen1, Form1, Datum1, Barcode1). Einfügen, Szene und
Auswahl macht editor.py:

    o = make_barcode(label, "https://example.org")
    label.objects.append(o)
"""
from __future__ import annotations

from typing import Literal

from .i18n import _
from .model import (PT_PER_MM, BarcodeObject, Box, Font, FrameObject, Label, ShapeObject, TextObject)

GAP = 1 * PT_PER_MM               # Abstand zum vorigen Objekt (wie editor._free_x)
MIN_FRAME_LENGTH = 10 * PT_PER_MM
CODE128_MODULE = 0.8              # pt je Modul (2 px bei 180 dpi)


def next_name(label: Label, prefix: str) -> str:
    """Erster freier Name prefix1, prefix2, …"""
    used = {o.box.name for o in label.objects}
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def free_x(label: Label) -> float:
    """x hinter dem am weitesten reichenden Objekt (Rahmen zählen nicht, die umfassen ja alles)."""
    ends = [o.box.x + o.box.width for o in label.objects if o.kind != "frame"]
    return max(ends) + GAP if ends else label.margin_along


def printable_height(label: Label) -> float:
    return label.tape_width - 2 * label.margin_across


def _centered_y(label: Label, h: float) -> float:
    return label.margin_across + max(0.0, (printable_height(label) - h) / 2)


def make_frame(label: Label, line_width: float = 1.0,
               style: Literal["plain", "rounded"] = "plain") -> FrameObject:
    """Rahmen um den Druckbereich: x = Rand längs, y = Rand quer, Breite = Länge − 2·Rand längs,
    Höhe = Bandbreite − 2·Rand quer. Bei automatischer Länge zählt der jetzige Inhalt (mindestens 10 mm)."""
    m = label.margin_along
    if label.length is not None:
        width = label.length - 2 * m
    else:
        ends = [o.box.x + o.box.width for o in label.objects if o.kind != "frame"]
        width = (max(ends) if ends else m) - m
    width = max(width, MIN_FRAME_LENGTH)
    return FrameObject(box=Box(m, label.margin_across, round(width, 3), round(printable_height(label), 3),
                               name=next_name(label, "Rahmen")),
                       line_width=line_width, style=style)


def make_shape(label: Label, kind: Literal["rect", "roundrect", "ellipse"] = "rect",
               size_mm: float = 8.0, line_width: float = 1.0, filled: bool = False) -> ShapeObject:
    """Form ~8×8 mm hinter dem letzten Objekt, quer mittig (auf 12 mm Band höchstens so hoch wie der Druckbereich)."""
    if kind not in ("rect", "roundrect", "ellipse"):
        raise ValueError(_("Unknown shape {kind!r} (rect, roundrect, ellipse)").format(kind=kind))
    s = min(size_mm * PT_PER_MM, printable_height(label))
    return ShapeObject(box=Box(round(free_x(label), 3), round(_centered_y(label, s), 3), round(s, 3), round(s, 3),
                               name=next_name(label, "Form")),
                       shape=kind, line_width=line_width, filled=filled)


def make_datetime(label: Label, fmt: str = "%d.%m.%Y") -> TextObject:
    """Text mit Datum/Uhrzeit. `text` enthält schon das heutige Datum (für Anzeige/Messung im Editor),
    gedruckt wird immer das Datum zum Druckzeitpunkt (render.py setzt es ein)."""
    h = printable_height(label)
    size = 9.0 if label.tape_mm == 12 else 16.0
    o = TextObject(box=Box(round(free_x(label), 3), label.margin_across, round(20 * PT_PER_MM, 3), round(h, 3),
                           name=next_name(label, "Datum")),
                   text="", font=Font(size=size), control="AUTOLEN", datetime_format=fmt)
    o.text = o.display_text()
    # Breite = gemessene Textbreite (AUTOLEN wie render.py), damit die Box zum Druckbild passt
    from .render import DPI, _plan
    plan, _ = _plan(Label(tape_mm=label.tape_mm, objects=[o]), DPI)
    o.box.width = round(max(plan[0][1], 5 * PT_PER_MM) + 1, 3)
    return o


def code128_width(data: str, module: float = CODE128_MODULE) -> float:
    """Breite in pt für Code 128 inkl. Ruhezonen bei `module` pt je Modul."""
    from .render import code128_modules
    return len(code128_modules(data)) * module


def make_barcode(label: Label, data: str, kind: Literal["qr", "code128"] = "qr") -> BarcodeObject:
    """Barcode in Druckbereichshöhe hinter dem letzten Objekt. QR quadratisch, ohne Klartext;
    Code 128 so breit, dass jedes Modul 0,8 pt (2 Druckpunkte) hat, mit Klartext."""
    h = printable_height(label)
    x = round(free_x(label), 3)
    if kind == "qr":
        return BarcodeObject(box=Box(x, label.margin_across, round(h, 3), round(h, 3),
                                     name=next_name(label, "Barcode")),
                             symbology="qr", data=data, show_text=False)
    if kind == "code128":
        try:
            w = code128_width(data)
        except ValueError:
            w = 30 * PT_PER_MM          # ungültige Daten: Platzhalterbreite, render zeigt ein Kreuz
        return BarcodeObject(box=Box(x, label.margin_across, round(w, 3), round(h, 3),
                                     name=next_name(label, "Barcode")),
                             symbology="code128", data=data, show_text=True)
    raise ValueError(_("Unknown barcode type {kind!r} (qr, code128)").format(kind=kind))
