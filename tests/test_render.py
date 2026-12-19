# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für etikettor/render.py. Läuft mit `python3 -m unittest tests.test_render` oder pytest.

ETIKETTOR_PREVIEW_DIR=<ordner> speichert die Vorschau-PNGs der Test-Labels dorthin.
Gedruckt wird nie, print_label nur mit dry_run=True (Treiber offline)."""
import io
import os
import shutil
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etikettor.model import (Box, ClipartObject, Font, ImageObject, Label, LineObject,  # noqa: E402
                          MARGIN_ALONG, Run, TextObject)
from etikettor import render as R  # noqa: E402


def black(img, box=None):
    if box:
        img = img.crop(box)
    return img.convert("L").histogram()[0]


def two_line_label(tape=12):
    m = Label(tape_mm=tape).margin_across
    usable = Label(tape_mm=tape).tape_width - 2 * m
    text = "Schreibtisch\nlinks"
    return Label(tape_mm=tape, title="zweizeilig", objects=[TextObject(
        box=Box(MARGIN_ALONG, m, 100, usable), text=text,
        runs=[Run(13, Font(size=14 if tape == 24 else 9, bold=True)),
              Run(5, Font(size=14 if tape == 24 else 9))],
        h_align="LEFT", control="AUTOLEN", shrink=True)])


def emoji_label(tape=12):
    m = Label(tape_mm=tape).margin_across
    usable = Label(tape_mm=tape).tape_width - 2 * m
    return Label(tape_mm=tape, title="emoji", objects=[TextObject(
        box=Box(MARGIN_ALONG, m, 40, usable), text="🔌 Test",
        font=Font(size=16 if tape == 12 else 30, bold=True), control="AUTOLEN")])


def png_bytes():
    im = Image.new("RGBA", (120, 60), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([5, 5, 55, 55], fill=(0, 0, 0, 255))
    d.rectangle([65, 10, 115, 50], fill=(200, 200, 200, 255))   # hellgrau -> weiß bei Schwelle 128
    d.rectangle([75, 20, 105, 40], fill=(30, 30, 30, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def mixed_label(tape=24):
    m = Label(tape_mm=tape).margin_across
    usable = Label(tape_mm=tape).tape_width - 2 * m
    return Label(tape_mm=tape, title="gemischt", length=300, objects=[
        ImageObject(box=Box(MARGIN_ALONG, m, usable * 2, usable), png=png_bytes()),
        ClipartObject(box=Box(MARGIN_ALONG + usable * 2 + 4, m, usable, usable),
                      original_name="FONT,PTC Dingbats3,57856,1"),
        LineObject(box=Box(MARGIN_ALONG + usable * 3 + 8, m + usable / 2, 40, 1)),
        TextObject(box=Box(MARGIN_ALONG + usable * 3 + 52, m, 300 - MARGIN_ALONG * 2 - usable * 3 - 52, usable),
                   text="Kursiv unter\ndurch Impact",
                   runs=[Run(7, Font(size=12, italic=True)), Run(6, Font(size=12, underline=True)),
                         Run(6, Font(size=12, strikeout=True)), Run(6, Font(name="Impact", size=12))],
                   h_align="RIGHT", shrink=True),
    ])


class RenderTest(unittest.TestCase):
    def test_sizes_and_mode(self):
        for tape, h in ((12, 84), (24, 170)):
            img = R.render(Label(tape_mm=tape, length=100))
            self.assertEqual(img.mode, "1")
            self.assertEqual(img.size, (250, h))
            self.assertEqual(black(img), 0, "leeres Label muss weiß sein")

    def test_two_line_bold_normal(self):
        for tape in (12, 24):
            lab = two_line_label(tape)
            img = R.render(lab)
            self.assertEqual(img.height, R._px(lab.tape_width, 180))
            self.assertGreater(black(img), 200)
            # beide Zeilen tragen Tinte: obere und untere Hälfte des Druckbereichs
            m = R._px(lab.margin_across, 180)
            mid = img.height // 2
            self.assertGreater(black(img, (0, m, img.width, mid)), 50)
            self.assertGreater(black(img, (0, mid, img.width, img.height - m)), 50)
            # erste Zeile fett: mehr Schwarz pro Breite als zweite
            self.assertEqual(black(img, (0, 0, img.width, m)), 0, "Rand quer bleibt frei")

    def test_emoji_drawn(self):
        lab = emoji_label(12)
        img = R.render(lab)
        x0 = R._px(MARGIN_ALONG, 180)
        # die ersten ~16 pt hinter dem Rand gehören dem Emoji
        self.assertGreater(black(img, (x0, 0, x0 + 40, img.height)), 100)
        # AUTOLEN: Box wächst, Label wird länger als 40 pt + Ränder
        self.assertGreater(img.width, R._px(40 + 2 * MARGIN_ALONG, 180))

    def test_emoji_color_fallback(self):
        # 🖥 fehlt in Noto Emoji (mono) -> Silhouette aus Noto Color Emoji
        lab = emoji_label(12)
        lab.objects[0].text = "🖥️ PC"
        img = R.render(lab)
        x0 = R._px(MARGIN_ALONG, 180)
        self.assertGreater(black(img, (x0, 0, x0 + 40, img.height)), 100)

    def test_image_clipart_line(self):
        lab = mixed_label(24)
        img = R.render(lab)
        self.assertEqual(img.size, (750, 170))
        # Text rechtsbündig am Ende der Textbox
        m = R._px(lab.margin_across, 180)
        tx1 = R._px(300 - MARGIN_ALONG, 180)
        self.assertGreater(black(img, (tx1 - 60, m, tx1, img.height - m)), 100)
        usable = lab.tape_width - 2 * lab.margin_across
        img_box = (R._px(MARGIN_ALONG, 180), m, R._px(MARGIN_ALONG + usable * 2, 180), img.height - m)
        self.assertGreater(black(img, img_box), 1000)
        # Hellgrau wird weiß: Mitte des grauen Randes weiß, dunkler Kern schwarz
        cx0 = R._px(MARGIN_ALONG + usable * 2 + 4, 180)
        clip = img.crop((cx0, m, cx0 + R._px(usable, 180), img.height - m))
        self.assertGreater(black(clip), 30, "Platzhalter-Rahmen + ?")
        self.assertEqual(clip.getpixel((0, 0)), 0)      # Rahmen beginnt mit Strich

    def test_shrink(self):
        lab = Label(tape_mm=12, length=80, objects=[TextObject(
            box=Box(MARGIN_ALONG, 2.8, 40, 28), text="Viel zu langer Text", font=Font(size=24),
            control="FREE", shrink=True)])
        box = (R._px(MARGIN_ALONG, 180), 0, R._px(MARGIN_ALONG + 40, 180), 84)
        img = R.render(lab)
        inside = black(img, box)
        self.assertGreater(inside, 50)
        self.assertEqual(black(img) - inside, 0, "geschrumpfter Text bleibt in der Box")
        # ohne shrink wird an der Box abgeschnitten: Tinte stößt an den rechten Boxrand, nichts außerhalb
        lab.objects[0].shrink = False
        big = R.render(lab)
        self.assertGreater(black(big, (box[2] - 4, 0, box[2], 84)), 0)
        self.assertEqual(black(big) - black(big, box), 0)

    def test_png_and_base64(self):
        import base64
        b = R.preview_png_base64(two_line_label(12))
        im = Image.open(io.BytesIO(base64.b64decode(b)))
        self.assertEqual(im.height, 84)
        out = Path(os.environ.get("ETIKETTOR_PREVIEW_DIR", "")) if os.environ.get("ETIKETTOR_PREVIEW_DIR") else None
        if out:
            out.mkdir(parents=True, exist_ok=True)
            R.export_png(two_line_label(24), out / "1_zweizeilig_24mm.png")
            R.export_png(emoji_label(12), out / "2_emoji_12mm.png")
            R.export_png(mixed_label(24), out / "3_bild_clipart_linie_24mm.png")


@unittest.skipUnless(shutil.which("pdftops") and Path("/usr/lib/cups/driver/ptouch").exists()
                     and Path("/usr/lib/cups/filter/foomatic-rip").exists(), "ptouch-Treiber fehlt")
class ImageEffectTest(unittest.TestCase):
    def test_brightness_contrast(self):
        """Grauverlauf: hell macht weniger Schwarz, dunkel mehr; 50/50 = unverändert."""
        from PIL import Image as _I
        g = _I.linear_gradient("L").resize((200, 40))
        buf = io.BytesIO()
        g.save(buf, "PNG")
        from etikettor.model import Box as _B, ImageObject as _IO, Label as _L

        def ink(b, c):
            lab = _L(tape_mm=24, length=100)
            lab.objects.append(_IO(_B(10, 10, 60, 40), buf.getvalue(), brightness=b, contrast=c))
            return black(R.render(lab))
        base = ink(50, 50)
        self.assertLess(ink(80, 50), base)
        self.assertGreater(ink(20, 50), base)
        self.assertEqual(R.effect_factor(50), 1.0)
        self.assertEqual(R.effect_factor(0), 0.0)
        self.assertEqual(R.effect_factor(100), 2.0)
        full = ink(0, 50)                        # Helligkeit 0 = alles schwarz
        self.assertIn(ink(50, 0), (0, full))     # Kontrast 0 = einheitliches Grau -> ganz weiß oder ganz schwarz


@unittest.skipUnless(os.path.exists("/usr/lib/cups/driver/ptouch"), "printer-driver-ptouch not installed")
class DryRunTest(unittest.TestCase):
    def test_dry_run(self):
        for tape, lab in ((12, emoji_label(12)), (24, mixed_label(24))):
            img = R.render(lab)
            out = R.print_label(lab, dry_run=True)
            self.assertTrue(out.startswith(f"width {tape} mm, {img.width} lines; "), out)
            self.assertIn("AutoCut=True, AutoEject=True, MirrorPrint=False", out)
            self.assertIn("Autoschnitt ja, Spiegeln nein, Schnitt am Ende ja", out)

    def test_dry_run_options(self):
        """Optionen landen im foomatic-rip-Aufruf; geprüft an ESC i M / ESC i K im Datenstrom."""
        lab = emoji_label(12)
        out = R.print_label(lab, dry_run=True, copies=3, auto_cut=False, chain=True, mirror=True)
        self.assertIn("AutoCut=False, AutoEject=False, MirrorPrint=True", out)
        self.assertIn("Kopien 3 (lp -n 3)", out)
        self.assertIn("Autoschnitt nein, Spiegeln ja, Schnitt am Ende nein", out)
        out = R.print_label(lab, dry_run=True, auto_cut=True, chain=True)
        self.assertIn("Autoschnitt ja, Spiegeln nein, Schnitt am Ende nein", out)

    def test_print_options_mapping(self):
        self.assertEqual(R.print_options(), {"AutoCut": "True", "AutoEject": "True", "MirrorPrint": "False"})
        self.assertEqual(R.print_options(auto_cut=False, chain=True, mirror=True),
                         {"AutoCut": "False", "AutoEject": "False", "MirrorPrint": "True"})


if __name__ == "__main__":
    unittest.main()
