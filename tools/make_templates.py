#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the built-in label templates in etikettor/templates/ with Etikettor's own writer (lbx.save).

    python3 tools/make_templates.py          # writes etikettor/templates/*.lbx, index.json, _strings.py

Everything is built from the data model; no file or artwork from Brother is involved. Placeholder content is
generic (example.org, the 192.0.2.0/24 documentation range).

index.json lists the templates in display order: file, title, description (English, translated at runtime) and
the fillable fields ``{"object": <pt:expanded@objectName>, "label": ..., "default": ...}``. A field fills the text
of a text object or the data of a barcode with that object name. _strings.py repeats title, description and field
labels as N_() calls so that tools/i18n_extract.py picks them up.

Sample texts in TRANSLATED_DEFAULTS (the default without its emoji prefix) get ``"translate": true`` in index.json
and are listed in _strings.py too; the template dialog then shows them in the UI language. Technical samples
(hostname, IP address, URL, "2 TB") stay as they are.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from etikettor import inserts, lbx  # noqa: E402
from etikettor.model import Box, Font, Label, TextObject  # noqa: E402
from etikettor.templatedialog import apply_fields, split_prefix  # noqa: E402

TEMPLATES = ROOT / "etikettor" / "templates"


def _text(lab: Label, name: str, text: str, x: float, y: float, w: float, h: float, size: float,
          bold: bool = False, h_align: str = "LEFT") -> TextObject:
    return TextObject(Box(x, y, w, h, name=name), text, font=Font(size=size, bold=bold), h_align=h_align,
                      control="AUTOLEN")


def cable() -> Label:
    lab = Label(tape_mm=12, title="Cable")
    lab.objects.append(_text(lab, "Name", "🔌 Cable name", 5.6, 2.8, 90.0, 28.0, 12))
    return lab


def host_ip() -> Label:
    lab = Label(tape_mm=12, title="Host / IP")
    lab.objects.append(_text(lab, "Host", "🖥️ hostname", 5.6, 2.8, 70.0, 14.0, 9, bold=True))
    lab.objects.append(_text(lab, "IP", "🌐 192.0.2.10", 5.6, 16.8, 70.0, 14.0, 9))
    return lab


def usb_drive() -> Label:
    lab = Label(tape_mm=24, title="USB drive")
    lab.objects.append(_text(lab, "Name", "💾 Drive name", 5.6, 8.4, 130.0, 30.0, 20, bold=True))
    lab.objects.append(_text(lab, "Capacity", "2 TB", 5.6, 38.4, 60.0, 21.2, 14))
    return lab


def qr_link() -> Label:
    lab = Label(tape_mm=24, title="QR link")
    qr = inserts.make_barcode(lab, "https://example.org", "qr")
    qr.box.name = "QR"
    lab.objects.append(qr)
    x = round(qr.box.x + qr.box.width + 4, 3)
    lab.objects.append(_text(lab, "Caption", "Scan me", x, 8.4, 70.0, 51.2, 16))
    return lab


def plain(tape_mm: int):
    def build() -> Label:
        lab = Label(tape_mm=tape_mm, title=f"Plain text {tape_mm} mm")
        h = lab.tape_width - 2 * lab.margin_across
        lab.objects.append(_text(lab, "Text", "Text", 5.6, lab.margin_across, 40.0, round(h, 3),
                                 11 if tape_mm == 12 else 20))
        return lab
    return build


# (file, builder, title, description, fields)
TEMPLATE_DEFS = [
    ("cable-12mm.lbx", cable, "Cable", "Cable or plug name with a plug symbol",
     [("Name", "Name", "🔌 Cable name")]),
    ("host-ip-12mm.lbx", host_ip, "Host / IP", "Two lines: host name and IP address",
     [("Host", "Host name", "🖥️ hostname"), ("IP", "IP address", "🌐 192.0.2.10")]),
    ("usb-drive-24mm.lbx", usb_drive, "USB drive", "Drive name and capacity",
     [("Name", "Name", "💾 Drive name"), ("Capacity", "Capacity", "2 TB")]),
    ("qr-link-24mm.lbx", qr_link, "QR link", "QR code with a link and a caption",
     [("QR", "Link", "https://example.org"), ("Caption", "Caption", "Scan me")]),
    ("plain-12mm.lbx", plain(12), "Plain text 12 mm", "A single line of text",
     [("Text", "Text", "Text")]),
    ("plain-24mm.lbx", plain(24), "Plain text 24 mm", "A single line of large text",
     [("Text", "Text", "Text")]),
]


# sample texts translated at runtime (without emoji prefix)
TRANSLATED_DEFAULTS = {"Cable name", "Drive name", "Scan me", "Text"}


def _field(o: str, lab: str, dft: str) -> dict:
    d = {"object": o, "label": lab, "default": dft}
    if split_prefix(dft)[1] in TRANSLATED_DEFAULTS:
        d["translate"] = True
    return d


def index_data() -> list[dict]:
    return [{"file": f, "title": t, "description": d,
             "fields": [_field(o, lab, dft) for o, lab, dft in fields]}
            for f, _b, t, d, fields in TEMPLATE_DEFS]


def strings_py(index: list[dict]) -> str:
    seen: list[str] = []
    for t in index:
        samples = [split_prefix(f["default"])[1] for f in t["fields"] if f.get("translate")]
        for s in [t["title"], t["description"]] + [f["label"] for f in t["fields"]] + samples:
            if s not in seen:
                seen.append(s)
    lines = ["# SPDX-License-Identifier: GPL-3.0-or-later",
             '"""Generated by tools/make_templates.py: template titles, descriptions, field labels and sample texts for',
             'tools/i18n_extract.py (xgettext). Not imported at runtime; do not edit by hand."""',
             "from etikettor.i18n import N_", "", "STRINGS = ["]
    lines += [f"    N_({json.dumps(s, ensure_ascii=False)})," for s in seen]
    lines += ["]", ""]
    return "\n".join(lines)


def main() -> int:
    TEMPLATES.mkdir(exist_ok=True)
    for name, build, _t, _d, fields in TEMPLATE_DEFS:
        lab = build()
        apply_fields(lab, {o: dft for o, _lab, dft in fields})     # AUTOLEN boxes as wide as their text
        lbx.save(lab, TEMPLATES / name)
        print("wrote", TEMPLATES / name)
    index = index_data()
    (TEMPLATES / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (TEMPLATES / "_strings.py").write_text(strings_py(index), encoding="utf-8")
    print("wrote", TEMPLATES / "index.json", "and _strings.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
