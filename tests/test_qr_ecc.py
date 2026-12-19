# SPDX-License-Identifier: GPL-3.0-or-later
"""QR-Fehlerkorrektur (L/M/Q/H): Modell, Rendern, Speichern/Laden. Gedruckt wird nie.

Läuft mit `python3 -m unittest tests.test_qr_ecc`."""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etikettor import inserts as I  # noqa: E402
from etikettor import lbx  # noqa: E402
from etikettor import render as R  # noqa: E402
from etikettor.model import BarcodeObject, Box, Label  # noqa: E402

try:
    import cv2
    import numpy as np
except ImportError:          # Decoder optional
    cv2 = None

DATA = "https://example.org/etikettor/qr-ecc"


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


class QrEccTest(unittest.TestCase):
    def test_default_is_m(self):
        self.assertEqual(BarcodeObject(Box(0, 0, 10, 10)).error_correction, "M")

    def test_higher_level_more_modules(self):
        sizes = {lv: len(R.qr_matrix(DATA, lv)) for lv in "LMQH"}
        self.assertLess(sizes["L"], sizes["H"])
        self.assertLessEqual(sizes["L"], sizes["M"])
        self.assertLessEqual(sizes["M"], sizes["Q"])
        self.assertLessEqual(sizes["Q"], sizes["H"])
        self.assertEqual(len(R.qr_matrix(DATA)), sizes["M"])

    def test_render_uses_level(self):
        """Gleiche Daten, gleiche Box: mit H werden die Module kleiner (mehr Module auf gleicher Kante)."""
        imgs = {}
        for lv in ("L", "H"):
            lb = Label(tape_mm=24)
            q = I.make_barcode(lb, DATA)
            q.error_correction = lv
            lb.objects.append(q)
            imgs[lv] = R.render(lb)
        self.assertNotEqual(imgs["L"].tobytes(), imgs["H"].tobytes())

    @unittest.skipIf(cv2 is None, "kein QR-Decoder (opencv) installiert")
    def test_decodes_each_level(self):
        for lv in "LMQH":
            with self.subTest(level=lv):
                lb = Label(tape_mm=24)
                q = I.make_barcode(lb, DATA)
                q.error_correction = lv
                lb.objects.append(q)
                self.assertEqual(decode_qr(R.render(lb)), DATA)

    def test_lbx_roundtrip(self):
        for lv in "LMQH":
            with self.subTest(level=lv), tempfile.TemporaryDirectory() as td:
                a = Label(tape_mm=12)
                q = I.make_barcode(a, DATA)
                q.error_correction = lv
                a.objects.append(q)
                p = Path(td) / "ecc.lbx"
                lbx.save(a, p)
                with zipfile.ZipFile(p) as zf:
                    xml = zf.read("label.xml").decode()
                self.assertIn(f'eccLevel="{lbx._QR_ECC[lv]}"', xml)
                b = lbx.load(p)
                self.assertEqual(b.objects[0].error_correction, lv)
                self.assertEqual(b.objects, a.objects)
                lbx.save(b, p)
                self.assertEqual(lbx.load(p).objects, a.objects)

    def test_code128_has_no_qr_style(self):
        with tempfile.TemporaryDirectory() as td:
            a = Label(tape_mm=12)
            a.objects.append(I.make_barcode(a, "ABC-123", "code128"))
            p = Path(td) / "c128.lbx"
            lbx.save(a, p)
            with zipfile.ZipFile(p) as zf:
                self.assertNotIn("qrcodeStyle", zf.read("label.xml").decode())
            self.assertEqual(lbx.load(p).objects[0].error_correction, "M")


if __name__ == "__main__":
    unittest.main()
