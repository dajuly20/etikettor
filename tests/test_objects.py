# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für Rahmen, Formen, Datum/Uhrzeit und Barcodes (model/render/lbx/inserts).

Läuft mit `python3 -m unittest tests.test_objects` oder `python3 tests/test_objects.py`.
ETIKETTOR_PREVIEW_DIR=<ordner> speichert Vorschau-PNGs dorthin. Gedruckt wird nie."""
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etikettor import inserts as I  # noqa: E402
from etikettor import lbx  # noqa: E402
from etikettor import render as R  # noqa: E402
from etikettor.model import (BarcodeObject, Box, Font, FrameObject, Label, ShapeObject,  # noqa: E402
                          TextObject)

try:
    import cv2
    import numpy as np
except ImportError:          # Decoder optional
    cv2 = None

DPI = 180
NOW = datetime(2026, 12, 14, 9, 30)


def black(img, box=None):
    if box:
        img = img.crop(box)
    return img.convert("L").histogram()[0]


def px_box(b: Box):
    """Pixelbox wie render.render sie belegt (Ursprung gerundet, Größe gerundet)."""
    x0, y0 = R._px(b.x, DPI), R._px(b.y, DPI)
    return (x0, y0, x0 + max(1, R._px(b.width, DPI)), y0 + max(1, R._px(b.height, DPI)))


def assert_ink_inside(tc, label, obj, min_ink=20):
    """Objekt allein rendern: Tinte vorhanden und nur innerhalb seiner Box."""
    solo = Label(tape_mm=label.tape_mm, length=label.length, objects=[obj])
    img = R.render(solo, now=NOW)
    inside = black(img, px_box(obj.box))
    tc.assertGreater(inside, min_ink, f"{obj.kind} {obj.box.name}: keine Tinte")
    tc.assertEqual(black(img) - inside, 0, f"{obj.kind} {obj.box.name}: Tinte außerhalb der Box")
    return img


def decode_qr(img):
    a = np.array(img.convert("L"))
    a = cv2.copyMakeBorder(a, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255)
    a = cv2.resize(a, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST)
    # the classic detector of OpenCV 5 misses some valid symbols; the ArUco-based one reads them
    for det in (cv2.QRCodeDetector, getattr(cv2, "QRCodeDetectorAruco", None)):
        if det is None:
            continue
        text = det().detectAndDecode(a)[0]
        if text:
            return text
    return ""


def read_code128_row(img, y):
    """Einfacher eigener Leser für eine Bildzeile: Laufweiten -> Module -> Symbolwerte (prüft Geometrie + Prüfzeichen)."""
    row = [1 if img.getpixel((x, y)) == 0 else 0 for x in range(img.width)]
    first = row.index(1)
    last = len(row) - 1 - row[::-1].index(1)
    runs, cur, n = [], row[first], 0
    for v in row[first:last + 1]:
        if v == cur:
            n += 1
        else:
            runs.append(n)
            cur, n = v, 1
    runs.append(n)
    unit = min(runs)
    widths = "".join(str(round(r / unit)) for r in runs)
    table = {p: i for i, p in enumerate(R.CODE128_PATTERNS)}
    vals = [table[widths[i:i + 6]] for i in range(0, len(widths) - 7, 6)]
    assert widths[-7:] == R.CODE128_PATTERNS[106], "Stoppzeichen"
    return vals


def full_label(tape=12):
    lb = Label(tape_mm=tape, length=None)
    lb.objects.append(I.make_shape(lb, "rect"))
    lb.objects.append(I.make_shape(lb, "roundrect", filled=True))
    lb.objects.append(I.make_shape(lb, "ellipse", line_width=1.5))
    lb.objects.append(I.make_barcode(lb, "PT-P700", "code128"))
    lb.objects.append(I.make_barcode(lb, "https://example.org/etikettor"))
    lb.objects.append(I.make_datetime(lb, "%d.%m.%Y"))
    lb.objects.insert(0, I.make_frame(lb, style="rounded"))
    return lb


class Code128Test(unittest.TestCase):
    def test_table(self):
        P = R.CODE128_PATTERNS
        self.assertEqual(len(P), 107)
        self.assertEqual(len(set(P)), 107)
        for p in P[:106]:
            self.assertEqual(sum(map(int, p)), 11, p)
            self.assertEqual(sum(int(p[i]) for i in (0, 2, 4)) % 2, 0, f"Balken-Parität {p}")
        self.assertEqual(P[104], "211214")      # Start B
        self.assertEqual(P[106], "2331112")     # Stopp

    def test_known_vectors(self):
        # Prüfzeichen von Hand gerechnet: (104 + 48·1 + 52·2 + 13·3 + 48·4 + 23·5 + 16·6 + 16·7) mod 103 = 89
        self.assertEqual(R.code128_values("PT-P700"), [104, 48, 52, 13, 48, 23, 16, 16, 89, 106])
        # Ziffern gerade -> Satz C: (105 + 12 + 34·2 + 56·3 + 78·4) mod 103 = 47
        self.assertEqual(R.code128_values("12345678"), [105, 12, 34, 56, 78, 47, 106])
        # Wechsel B -> C für Ziffern am Ende: (104 + 33 + 34·2 + 99·3 + 12·4 + 34·5 + 56·6) mod 103 = 26
        self.assertEqual(R.code128_values("AB123456"), [104, 33, 34, 99, 12, 34, 56, 26, 106])
        # Ungerade Ziffernfolge: erste Ziffer in B, dann C
        v = R.code128_values("X1234567")
        self.assertEqual(v[:4], [104, 56, 17, 99])
        with self.assertRaises(ValueError):
            R.code128_values("Größe")
        with self.assertRaises(ValueError):
            R.code128_values("")

    def test_rendered_bars_readable(self):
        for tape in (12, 24):
            lb = Label(tape_mm=tape)
            o = I.make_barcode(lb, "PT-P700", "code128")
            img = R.render(Label(tape_mm=tape, objects=[o]))
            y = R._px(o.box.y + 2, DPI)
            self.assertEqual(read_code128_row(img, y), R.code128_values("PT-P700")[:-1])


class RenderObjectsTest(unittest.TestCase):
    def test_each_type_ink_inside_box(self):
        for tape in (12, 24):
            lb = full_label(tape)
            lb.length = lb.content_length()
            for o in lb.objects:
                with self.subTest(tape=tape, obj=o.box.name):
                    assert_ink_inside(self, lb, o)

    def test_frame_covers_printable_area(self):
        for tape in (12, 24):
            lb = Label(tape_mm=tape, length=200)
            f = I.make_frame(lb, line_width=1.0)
            self.assertEqual((f.box.x, f.box.y), (lb.margin_along, lb.margin_across))
            self.assertAlmostEqual(f.box.width, 200 - 2 * lb.margin_along)
            self.assertAlmostEqual(f.box.height, lb.tape_width - 2 * lb.margin_across)
            self.assertEqual(f.box.name, "Rahmen1")
            img = assert_ink_inside(self, lb, f)
            x0, y0, x1, y1 = px_box(f.box)
            self.assertEqual(img.getpixel((x0, (y0 + y1) // 2)), 0)            # linke Kante
            self.assertEqual(img.getpixel(((x0 + x1) // 2, y1 - 1)), 0)        # untere Kante
            self.assertEqual(img.getpixel(((x0 + x1) // 2, (y0 + y1) // 2)), 255)   # innen leer
            # abgerundet: Ecke frei
            f.style = "rounded"
            img = R.render(Label(tape_mm=tape, length=200, objects=[f]))
            self.assertEqual(img.getpixel((x0, y0)), 255)

    def test_shape_filled_vs_outline(self):
        lb = Label(tape_mm=24, length=100)
        for kind in ("rect", "roundrect", "ellipse"):
            s = I.make_shape(lb, kind)
            cx, cy = [(a + b) // 2 for a, b in zip(px_box(s.box)[:2], px_box(s.box)[2:])]
            img = R.render(Label(tape_mm=24, length=100, objects=[s]))
            self.assertEqual(img.getpixel((cx, cy)), 255, kind)
            s.filled = True
            img = R.render(Label(tape_mm=24, length=100, objects=[s]))
            self.assertEqual(img.getpixel((cx, cy)), 0, kind)

    def test_datetime_substituted(self):
        lb = Label(tape_mm=12)
        d = I.make_datetime(lb, "%d.%m.%Y")
        self.assertEqual(d.box.name, "Datum1")
        self.assertEqual(d.text, datetime.now().strftime("%d.%m.%Y"))
        self.assertEqual(d.display_text(NOW), "14.12.2026")
        a = R.render(Label(tape_mm=12, objects=[d]), now=NOW)
        plain = TextObject(box=d.box, text="14.12.2026", font=d.font, control="AUTOLEN")
        b = R.render(Label(tape_mm=12, objects=[plain]))
        self.assertEqual(a.tobytes(), b.tobytes(), "Datum wird wie normaler Text gezeichnet")
        c = R.render(Label(tape_mm=12, objects=[d]), now=datetime(2027, 1, 1))
        self.assertNotEqual(a.tobytes(), c.tobytes())
        self.assertEqual(TextObject(Box(0, 0, 1, 1), "x").display_text(), "x")

    @unittest.skipIf(cv2 is None, "kein QR-Decoder (opencv) installiert")
    def test_qr_decodes(self):
        for tape in (12, 24):
            for data in ("PT-P700", "https://example.org/etikettor?x=1"):
                with self.subTest(tape=tape, data=data):
                    lb = Label(tape_mm=tape)
                    q = I.make_barcode(lb, data)
                    self.assertEqual(q.box.width, q.box.height)
                    lb.objects.append(q)
                    self.assertEqual(decode_qr(R.render(lb)), data)
        # auch mit Rahmen drumherum (Ruhezone in der Box)
        lb = full_label(24)
        self.assertEqual(decode_qr(R.render(lb).crop(px_box(lb.objects[5].box))), "https://example.org/etikettor")

    def test_qr_crisp_integer_modules(self):
        lb = Label(tape_mm=24)
        q = I.make_barcode(lb, "PT-P700")
        img = R.render(Label(tape_mm=24, objects=[q])).crop(px_box(q.box))
        bbox = img.convert("L").point(lambda v: 255 - v).getbbox()
        n = len(R.qr_matrix("PT-P700"))
        self.assertEqual((bbox[2] - bbox[0]) % n, 0, "Modulgröße ganzzahlig")
        self.assertGreaterEqual((bbox[2] - bbox[0]) // n, 2)

    def test_invalid_code128_draws_cross(self):
        o = BarcodeObject(Box(5.6, 2.8, 40, 28), "code128", "Ä")
        assert_ink_inside(self, Label(tape_mm=12, length=60), o)

    def test_inserts_names_and_placement(self):
        lb = Label(tape_mm=12)
        lb.objects.append(TextObject(Box(5.6, 2.8, 30, 28, name="Text1"), "A"))
        s1 = I.make_shape(lb, "rect")
        self.assertGreater(s1.box.x, 5.6 + 30)
        self.assertLessEqual(s1.box.height, lb.tape_width - 2 * lb.margin_across)
        lb.objects.append(s1)
        s2 = I.make_shape(lb, "ellipse")
        self.assertEqual((s1.box.name, s2.box.name), ("Form1", "Form2"))
        self.assertGreater(s2.box.x, s1.box.x + s1.box.width)
        b = I.make_barcode(lb, "1234", "code128")
        self.assertEqual(b.box.name, "Barcode1")
        self.assertAlmostEqual(b.box.width, len(R.code128_modules("1234")) * 0.8)
        with self.assertRaises(ValueError):
            I.make_shape(lb, "star")
        with self.assertRaises(ValueError):
            I.make_barcode(lb, "x", "ean13")
        # Rahmen bei automatischer Länge = bisheriger Inhalt
        lb.objects.append(s2)
        f = I.make_frame(lb)
        self.assertAlmostEqual(f.box.x + f.box.width, s2.box.x + s2.box.width)

    def test_previews(self):
        out = os.environ.get("ETIKETTOR_PREVIEW_DIR")
        if not out:
            self.skipTest("ETIKETTOR_PREVIEW_DIR nicht gesetzt")
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        for tape in (12, 24):
            lb = Label(tape_mm=tape)
            t = TextObject(Box(lb.margin_along + 3, lb.margin_across, 0, lb.tape_width - 2 * lb.margin_across,
                               name="Text1"), "WLAN Gast", font=Font(size=9 if tape == 12 else 18, bold=True),
                           control="AUTOLEN")
            lb.objects.append(t)
            # AUTOLEN-Breite wie der Editor übernehmen, damit der QR-Code dahinter landet
            plan, _ = R._plan(lb, DPI)
            t.box.width = round(plan[0][1], 2)
            lb.objects.append(I.make_barcode(lb, "WIFI:T:WPA;S:Gast;P:beispiel;;"))
            lb.length = I.free_x(lb) + 2 + lb.margin_along
            lb.objects.insert(0, I.make_frame(lb))
            R.export_png(lb, out / f"frame_qr_text_{tape}mm.png")
            sh = Label(tape_mm=tape)
            for k in ("rect", "roundrect", "ellipse"):
                sh.objects.append(I.make_shape(sh, k, filled=(k == "ellipse")))
            sh.objects.append(I.make_barcode(sh, "PT-P700", "code128"))
            sh.objects.append(I.make_datetime(sh))
            R.export_png(sh, out / f"shapes_code128_date_{tape}mm.png")


class LbxObjectsTest(unittest.TestCase):
    def test_roundtrip_all_new_types(self):
        for tape in (12, 24):
            a = full_label(tape)
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "neu.lbx"
                lbx.save(a, p)
                with zipfile.ZipFile(p) as zf:
                    xml = zf.read("label.xml").decode()
                ET.fromstring(xml)
                # Ellipse wie P-touch als draw:rect shape="ELLIPSE", Datum als text:datetime
                self.assertNotIn("<draw:ellipse>", xml)
                for tag in ("<draw:frame>", "<draw:rect>", 'shape="ELLIPSE"', "<barcode:barcode>", "<text:datetime>",
                            'protocol="QRCODE"', 'protocol="CODE128"', 'category="ROUND"',
                            'shape="ROUNDRECTANGLE"'):
                    self.assertIn(tag, xml)
                b = lbx.load(p)
                self.assertEqual(b.raw_objects, [])
                self.assertEqual([o.kind for o in b.objects], [o.kind for o in a.objects])
                for oa, ob in zip(a.objects, b.objects):
                    if isinstance(oa, TextObject) and oa.datetime_format:
                        # Datum: P-touch-Datumsobjekt, Format bleibt erhalten
                        self.assertEqual(ob.datetime_format, oa.datetime_format)
                        self.assertEqual(ob.text, oa.display_text())
                        self.assertEqual(ob.box, oa.box)
                        self.assertEqual(ob.font, oa.font)
                        self.assertEqual(ob.control, oa.control)
                    else:
                        self.assertEqual(oa, ob)
                lbx.save(b, p)
                c = lbx.load(p)
                self.assertEqual(b.objects, c.objects)

    def test_unknown_variants_stay_raw(self):
        ns = " ".join(f'xmlns:{k}="{v}"' for k, v in lbx.NAMESPACES.items())
        raws = [
            '<draw:frame><pt:objectStyle x="5.6pt" y="2.8pt" width="50pt" height="28pt"/>'
            '<draw:frameStyle category="DECO" style="17"/></draw:frame>',
            '<barcode:barcode><pt:objectStyle x="5.6pt" y="2.8pt" width="50pt" height="28pt"/>'
            '<barcode:barcodeStyle protocol="EAN13"/><pt:data>4006381333931</pt:data></barcode:barcode>',
        ]
        xml = (f'<?xml version="1.0" encoding="UTF-8"?><pt:document {ns} version="1.11"><pt:body>'
               '<style:sheet name="Blatt 1"><style:paper width="33.6pt" height="100pt" format="259" '
               f'autoLength="false" marginTop="5.6pt"/><pt:objects>{"".join(raws)}</pt:objects>'
               '</style:sheet></pt:body></pt:document>')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "raw.lbx"
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("label.xml", xml)
            lab = lbx.load(p)
            self.assertEqual(lab.objects, [])
            self.assertEqual(lab.raw_objects, raws)
            lbx.save(lab, p)
            self.assertEqual(lbx.load(p).raw_objects, raws)

    def test_samples_unchanged(self):
        """Dateien im P-touch-Editor-Aufbau ohne Rahmen/Form/Barcode -> keine solchen Objekte beim Laden."""
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import ptouch_fixture
        with tempfile.TemporaryDirectory() as td:
            for f in ptouch_fixture.make_all(Path(td)):
                kinds = {o.kind for o in lbx.load(f).objects}
                self.assertFalse(kinds & {"frame", "shape", "barcode"}, f.name)
        # eigenes Beispiel mit QR-Code wird als Barcode gelesen
        qr = lbx.load(Path(__file__).resolve().parent.parent / "samples" / "qr-example-24mm.lbx")
        self.assertEqual([o.kind for o in qr.objects], ["barcode", "text"])


if __name__ == "__main__":
    unittest.main()
