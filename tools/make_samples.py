#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the synthetic example labels in samples/ with Etikettor's own writer (lbx.save).

    python3 tools/make_samples.py            # writes samples/*.lbx

The files are neutral demo content; the test suite loads and round-trips them.
"""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from etikettor import inserts, lbx, symbols  # noqa: E402
from etikettor.model import PT_PER_MM, Box, Font, ImageObject, Label, Run, TextObject  # noqa: E402

SAMPLES = ROOT / "samples"


def _two_line_runs(text: str, size: float) -> list[Run]:
    first = text.split("\n", 1)[0]
    return [Run(len(first), Font(size=size, bold=True)), Run(len(text) - len(first), Font(size=size))]


def cable_label() -> Label:
    """12 mm, fixed length 50 mm: plug symbol + two lines "Desk" (bold) / "left"."""
    lab = Label(tape_mm=12, length=round(50 * PT_PER_MM, 3), title="Desk left")
    lab.objects.append(symbols.make_symbol(lab, "🔌"))
    x = lab.objects[0].box.x + lab.objects[0].box.width + 2
    text = "Desk\nleft"
    lab.objects.append(TextObject(Box(round(x, 3), 2.8, round(lab.length - x - 5.6, 3), 28.0, name="Text2"), text,
                                  font=Font(size=11), runs=_two_line_runs(text, 11)))
    return lab


def qr_label() -> Label:
    """24 mm, automatic length: QR code to https://example.org plus a caption."""
    lab = Label(tape_mm=24, title="QR example")
    lab.objects.append(inserts.make_barcode(lab, "https://example.org", "qr"))
    x = lab.objects[0].box.x + lab.objects[0].box.width + 4
    text = "example.org\nscan me"
    lab.objects.append(TextObject(Box(round(x, 3), 8.4, 120.0, 51.2, name="Text2"), text, font=Font(size=16),
                                  runs=_two_line_runs(text, 16), h_align="LEFT", control="AUTOLEN"))
    return lab


def _drawn_image() -> bytes:
    """A small house pictogram drawn with Pillow (RGBA, black on transparent)."""
    im = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.polygon([(60, 6), (114, 56), (6, 56)], fill=(0, 0, 0, 255))
    d.rectangle((20, 56, 100, 114), fill=(0, 0, 0, 255))
    d.rectangle((48, 76, 72, 114), fill=(0, 0, 0, 0))
    d.rectangle((28, 64, 42, 78), fill=(255, 255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def image_label() -> Label:
    """12 mm, automatic length: Pillow-drawn image + text "Home office"."""
    lab = Label(tape_mm=12, title="Image example")
    lab.objects.append(ImageObject(Box(5.6, 2.8, 28.0, 28.0, name="Image1"), _drawn_image(),
                                   original_name="house.png"))
    lab.objects.append(TextObject(Box(36.0, 2.8, 70.0, 28.0, name="Text2"), "Home office", font=Font(size=12),
                                  control="AUTOLEN"))
    return lab


def symbol_label() -> Label:
    """12 mm, automatic length: three symbols from the built-in library and a word."""
    lab = Label(tape_mm=12, title="Symbols")
    for ch in ("☕", "🍷", "⚠"):
        lab.objects.append(symbols.make_symbol(lab, ch))
    x = inserts.free_x(lab)
    lab.objects.append(TextObject(Box(round(x, 3), 2.8, 40.0, 28.0, name="Text4"), "Kitchen", font=Font(size=12),
                                  control="AUTOLEN"))
    return lab


SAMPLE_BUILDERS = {
    "cable-desk-left.lbx": cable_label,
    "qr-example-24mm.lbx": qr_label,
    "image-house.lbx": image_label,
    "symbols-kitchen.lbx": symbol_label,
}


def main() -> int:
    SAMPLES.mkdir(exist_ok=True)
    for name, build in SAMPLE_BUILDERS.items():
        lbx.save(build(), SAMPLES / name)
        print("wrote", SAMPLES / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
