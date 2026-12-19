# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für model.change_tape (Bandwechsel 12 <-> 24 mm mit Neu-Layout), ohne Qt.

Start:  python3 -m unittest tests.test_tape_change   (oder python3 tests/test_tape_change.py)
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etikettor.model import (TAPES, BarcodeObject, Box, Font, FrameObject, ImageObject, Label, LineObject,  # noqa
                             Run, TextObject, change_tape)


def printable(lb: Label) -> tuple[float, float]:
    return lb.margin_across, lb.tape_width - lb.margin_across


def sample_12() -> Label:
    lb = Label(tape_mm=12)
    m = lb.margin_across
    p = lb.tape_width - 2 * m
    f = Font(size=11)
    lb.objects = [
        FrameObject(box=Box(lb.margin_along, m, 200.0, p, name="Frame1")),
        TextObject(box=Box(20.0, m, 60.0, p / 2, name="Text1"), text="Top", font=f, runs=[Run(3, f)]),
        TextObject(box=Box(20.0, m + p / 2, 60.0, p / 2, name="Text2"), text="Bottom", font=Font(size=9, bold=True)),
        BarcodeObject(box=Box(90.0, m, p, p, name="Barcode1"), symbology="qr", data="x"),
        LineObject(box=Box(130.0, 15.0, 40.0, 2.0, name="Line1")),
        ImageObject(box=Box(175.0, m, 20.0, p, name="Image1"), png=b"\x89PNG"),
    ]
    return lb


def inside(test: unittest.TestCase, lb: Label) -> None:
    top, bottom = printable(lb)
    for o in lb.objects:
        test.assertGreaterEqual(o.box.y, top - 1e-6, o.box.name)
        test.assertLessEqual(o.box.y + o.box.height, bottom + 1e-6, o.box.name)
        test.assertGreater(o.box.width, 0)
        test.assertGreater(o.box.height, 0)


class TapeChangeTest(unittest.TestCase):
    def test_12_to_24_scales_across(self):
        lb = sample_12()
        k = (TAPES[24]["width"] - 2 * TAPES[24]["margin_across"]) / (TAPES[12]["width"] - 2 * TAPES[12]["margin_across"])
        before = {o.box.name: (o.box.x, o.box.y, o.box.width, o.box.height) for o in lb.objects}
        change_tape(lb, 24)
        self.assertEqual(lb.tape_mm, 24)
        inside(self, lb)
        t1 = next(o for o in lb.objects if o.box.name == "Text1")
        t2 = next(o for o in lb.objects if o.box.name == "Text2")
        self.assertAlmostEqual(t1.box.y, lb.margin_across, places=3)
        self.assertAlmostEqual(t1.box.height, before["Text1"][3] * k, places=2)
        self.assertAlmostEqual(t2.box.y, t1.box.y + t1.box.height, places=2)      # gestapelt bleibt gestapelt
        self.assertEqual(t1.box.x, before["Text1"][0])                            # x unverändert
        self.assertEqual(t1.box.width, before["Text1"][2])
        # Schrift skaliert, auf 0,5 pt gerundet, geteilte Fonts bleiben geteilt
        self.assertEqual(t1.font.size, round(11 * k * 2) / 2)
        self.assertIs(t1.runs[0].font, t1.font)
        self.assertEqual(t2.font.size, round(9 * k * 2) / 2)
        self.assertTrue(t2.font.bold)
        # QR bleibt quadratisch; was rechts davon liegt, rückt nach
        qr = next(o for o in lb.objects if o.box.name == "Barcode1")
        self.assertAlmostEqual(qr.box.width, qr.box.height, places=2)
        grow = qr.box.width - before["Barcode1"][2]
        line = next(o for o in lb.objects if o.box.name == "Line1")
        self.assertAlmostEqual(line.box.x, before["Line1"][0] + grow, places=2)
        # Rahmen über allem wird mit verbreitert
        frame = next(o for o in lb.objects if o.box.name == "Frame1")
        self.assertGreater(frame.box.width, before["Frame1"][2])
        # keine Überlappung entlang des Bandes zwischen QR und Linie
        self.assertLessEqual(qr.box.x + qr.box.width, line.box.x + 1e-6)

    def test_24_to_12_inside(self):
        lb = Label(tape_mm=24)
        m = lb.margin_across
        p = lb.tape_width - 2 * m
        lb.objects = [TextObject(box=Box(20, m, 80, p), text="Big", font=Font(size=40)),
                      # ragt über den Druckbereich hinaus: muss danach drin liegen
                      TextObject(box=Box(110, 0, 50, lb.tape_width), text="Edge", font=Font(size=20)),
                      ImageObject(box=Box(170, m + 10, 30, 30), png=b"", original_name="i")]
        change_tape(lb, 12)
        self.assertEqual(lb.tape_mm, 12)
        inside(self, lb)
        self.assertLess(lb.objects[0].font.size, 40)
        self.assertGreaterEqual(lb.objects[0].font.size, 1.0)
        img = lb.objects[2].box
        self.assertAlmostEqual(img.width, img.height, places=2)    # Seitenverhältnis bleibt

    def test_round_trip_stable(self):
        lb = sample_12()
        lb.length = 300.0
        orig = [(o.box.x, o.box.y, o.box.width, o.box.height) for o in lb.objects]
        sizes = [o.font.size for o in lb.objects if isinstance(o, TextObject)]
        change_tape(lb, 24)
        self.assertGreater(lb.length, 300.0)            # feste Länge wächst mit dem breiteren QR-Code
        change_tape(lb, 12)
        self.assertEqual(lb.tape_mm, 12)
        self.assertAlmostEqual(lb.length, 300.0, delta=0.05)
        for o, (x, y, w, h) in zip(lb.objects, orig):
            for a, b in zip((o.box.x, o.box.y, o.box.width, o.box.height), (x, y, w, h)):
                self.assertAlmostEqual(a, b, delta=0.05, msg=o.box.name)
        self.assertEqual([o.font.size for o in lb.objects if isinstance(o, TextObject)], sizes)

    def test_same_tape_is_noop_and_unknown_rejected(self):
        lb = sample_12()
        before = [(o.box.x, o.box.y, o.box.width, o.box.height) for o in lb.objects]
        change_tape(lb, 12)
        self.assertEqual(before, [(o.box.x, o.box.y, o.box.width, o.box.height) for o in lb.objects])
        with self.assertRaises(ValueError):
            change_tape(lb, 18)


if __name__ == "__main__":
    unittest.main()
