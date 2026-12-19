# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für etikettor/panels.py (Eigenschaften-Reiter), ohne Bildschirm.

Start:  QT_QPA_PLATFORM=offscreen python3 tests/test_panels.py   (oder python3 -m unittest tests.test_panels)
Screenshots nach $ETIKETTOR_PANEL_SHOTS (Standard: temporärer Ordner etikettor-tests/panels). Gedruckt wird nie.
"""
import io
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SHOTS = os.environ.get("ETIKETTOR_PANEL_SHOTS") or os.path.join(tempfile.gettempdir(), "etikettor-tests", "panels")

from PIL import Image  # noqa: E402
from PyQt5.QtCore import QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel  # noqa: E402

_SETTINGS_DIR = tempfile.mkdtemp(prefix="etikettor-panels-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS_DIR)   # nicht in ~/.config schreiben

from etikettor.i18n import set_language  # noqa: E402

set_language("de")          # tests below check the German UI; TranslationTest checks English


def setUpModule():
    # unittest discover imports all test modules first; another module may have switched the language since
    set_language("de")

from etikettor import panels as P  # noqa: E402
from etikettor.model import (BarcodeObject, Box, Font, FrameObject, ImageObject, Label, Run,  # noqa: E402
                          TextObject)

APP = QApplication.instance() or QApplication([])


def _png(w=40, h=20):
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), (0, 0, 0, 255)).save(buf, "PNG")
    return buf.getvalue()


def _label():
    lab = Label(tape_mm=12, length=None)
    t = TextObject(Box(5.6, 2.8, 100, 28, name="Text1"), "Host: demo\n192.0.2.10",
                   runs=[Run(10, Font(size=10, bold=True)), Run(11, Font(size=10))])
    im = ImageObject(Box(110, 2.8, 40, 20, name="Image2"), _png(), original_name="AV_input_source.png")
    fr = FrameObject(Box(5.6, 2.8, 150, 28, name="Rahmen3"))
    lab.objects += [t, im, fr]
    return lab, t, im, fr


class Counter:
    def __init__(self, sig):
        self.n = 0
        sig.connect(self)

    def __call__(self, *a):
        self.n += 1


def _shot(w, name, size=(300, 760)):
    os.makedirs(SHOTS, exist_ok=True)
    w.resize(*size)
    w.show()
    APP.processEvents()
    p = os.path.join(SHOTS, name)
    w.grab().save(p)
    return p


class TextTabTest(unittest.TestCase):
    def test_text_edit_keeps_runs(self):
        lab, t, *_ = _label()
        tab = P.TextTab()
        c = Counter(tab.changed)
        tab.set_target(t, lab)
        self.assertEqual(c.n, 0, "set_target darf nichts melden")
        self.assertEqual(tab.text.toPlainText(), t.text)
        tab.text.setPlainText("Host: demo\n192.0.2.1")
        self.assertEqual(t.text, "Host: demo\n192.0.2.1")
        self.assertEqual([r.length for r in t.runs], [10, 10])       # Abschnitte bleiben, Länge angepasst
        self.assertGreaterEqual(c.n, 1)
        self.assertTrue(tab.runs_hint.isVisibleTo(tab))

    def test_font_change_clears_runs_and_warns(self):
        lab, t, *_ = _label()
        tab = P.TextTab()
        c = Counter(tab.changed)
        tab.set_target(t, lab)
        tab.btn_bold.setChecked(True)
        self.assertEqual(t.runs, [])
        self.assertTrue(t.font.bold)
        self.assertEqual(tab.font_style.currentText(), "Fett")
        self.assertIn("aufgehoben", tab.runs_hint.text())
        n = c.n
        tab.font_style.setCurrentIndex(2)       # Italic
        self.assertTrue(t.font.italic and not t.font.bold)
        self.assertFalse(tab.btn_bold.isChecked())
        tab.font_size.setCurrentText("10,1")
        tab._on_font()
        self.assertAlmostEqual(t.font.size, 10.1)
        tab.step_size(+1)
        self.assertEqual(t.font.size, 11)
        tab.step_size(-1)
        tab.step_size(-1)
        self.assertEqual(t.font.size, 9)
        tab.font_name.setCurrentText("DejaVu Sans")
        self.assertEqual(t.font.name, "DejaVu Sans")
        self.assertGreater(c.n, n)

    def test_align_field_spacing(self):
        lab, t, *_ = _label()
        tab = P.TextTab()
        c = Counter(tab.changed)
        tab.set_target(t, lab)
        self.assertTrue(tab.h_buttons["CENTER"].isChecked())
        tab.h_buttons["LEFT"].click()
        tab.v_buttons["BOTTOM"].click()
        self.assertEqual((t.h_align, t.v_align), ("LEFT", "BOTTOM"))
        tab.autolen.setChecked(True)
        self.assertEqual(t.control, "AUTOLEN")
        tab.shrink.setChecked(False)
        self.assertFalse(t.shrink)
        tab.line_space.setValue(2)
        self.assertEqual(t.line_space, 2)
        self.assertEqual(c.n, 5)
        self.assertFalse(tab.btn_dir_v.isEnabled())
        self.assertFalse(tab.sec_number.isEnabled())
        self.assertFalse(tab.sec_space.is_open())

    def test_default_font(self):
        lab, t, *_ = _label()
        tab = P.TextTab()
        tab.set_target(t, lab)
        tab.font_name.setCurrentText("Noto Sans")
        tab.font_size.setCurrentText("14")
        tab._on_font()
        tab.btn_bold.setChecked(True)
        f = tab.store_default()
        self.assertEqual(P.default_font(), f)
        self.assertEqual((f.name, f.size, f.bold), ("Noto Sans", 14.0, True))

    def test_screenshot(self):
        lab = Label(tape_mm=12)
        t = TextObject(Box(5.6, 2.8, 60, 28, name="Text1"), "Host: example.lan\n192.0.2.108",
                       font=Font(size=10.1), h_align="LEFT", v_align="TOP")
        lab.objects.append(t)
        w = P.ObjectPropertiesWidget()
        w.set_target(t, lab)
        self.assertEqual(w.tab_titles(), ["Text", "Layout", "Mehr"])
        p = _shot(w, "text_tab.png")
        self.assertTrue(os.path.getsize(p) > 1000)


class ImageTabTest(unittest.TestCase):
    def test_effects(self):
        lab, _t, im, _fr = _label()
        tab = P.ImageTab()
        c = Counter(tab.changed)
        tab.set_target(im, lab)
        self.assertEqual(tab.file_name.text(), "AV_input_source.png")
        self.assertEqual((tab.brightness.value(), tab.contrast.value()), (50, 50))
        tab.brightness.setValue(70)
        tab.contrast.setValue(30)
        self.assertEqual((im.brightness, im.contrast), (70, 30))
        self.assertEqual(c.n, 2)
        tab.threshold.setValue(100)
        self.assertEqual(im.threshold, 100)
        tab.reset_effect()
        self.assertEqual((im.brightness, im.contrast), (50, 50))

    def test_replace_image(self):
        lab, _t, im, _fr = _label()
        tab = P.ImageTab()
        c = Counter(tab.changed)
        tab.set_target(im, lab)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "neu.png")
            Image.new("RGB", (64, 32), (255, 255, 255)).save(path)
            box = (im.box.x, im.box.width)
            self.assertTrue(tab.replace_image(path))
            self.assertEqual(im.original_name, "neu.png")
            self.assertEqual(Image.open(io.BytesIO(im.png)).size, (64, 32))
            self.assertEqual((im.box.x, im.box.width), box)
            bad = os.path.join(td, "kaputt.png")
            with open(bad, "wb") as fh:
                fh.write(b"kein Bild")
            self.assertFalse(tab.replace_image(bad))
            self.assertTrue(tab.file_error.isVisibleTo(tab))
        self.assertEqual(c.n, 1)

    def test_screenshot(self):
        lab, _t, im, _fr = _label()
        w = P.ObjectPropertiesWidget()
        w.set_target(im, lab)
        self.assertEqual(w.tab_titles(), ["Bild", "Layout", "Mehr"])
        _shot(w, "image_tab.png", (300, 520))
        w.select_tab("Layout")
        _shot(w, "image_layout_tab.png", (300, 560))
        w.select_tab("Mehr")
        w.set_target(_t, lab)
        _shot(w, "text_mehr_tab.png", (300, 400))


class LayoutTabTest(unittest.TestCase):
    def test_geometry_aspect_angle_lock_center(self):
        lab, t, im, fr = _label()
        tab = P.LayoutTab()
        c = Counter(tab.changed)
        tab.set_target(im, lab)
        self.assertTrue(tab.keep_aspect.isVisibleTo(tab))
        self.assertAlmostEqual(tab.gw.value(), P.mm(40), places=1)
        tab.gw.setValue(P.mm(80))                              # Seitenverhältnis 2:1 bleibt
        self.assertAlmostEqual(im.box.width, 80, delta=0.2)    # Feld rechnet in 0,1 mm
        self.assertAlmostEqual(im.box.height, 40, delta=0.2)
        tab.angle.setCurrentIndex(3)
        self.assertEqual(im.box.angle, 270)
        tab.center_vertically()
        self.assertAlmostEqual(im.box.y + im.box.height / 2, lab.tape_width / 2, places=2)
        lab.length = 200.0
        tab.center_horizontally()
        self.assertAlmostEqual(im.box.x + im.box.width / 2, 100, places=2)
        tab.locked.setChecked(True)
        self.assertTrue(im.box.locked)
        self.assertFalse(tab.gx.isEnabled())
        x = im.box.x
        tab.center_horizontally()                              # gesperrt: bleibt
        self.assertEqual(im.box.x, x)
        self.assertEqual(c.n, 5)                               # Breite, Winkel, 2x zentrieren, Sperre

        tab.set_target(fr, lab)                                # keine Bilder: kein Seitenverhältnis
        self.assertFalse(tab.keep_aspect.isVisibleTo(tab))
        tab.gh.setValue(P.mm(20))
        self.assertAlmostEqual(fr.box.height, 20, delta=0.2)
        self.assertAlmostEqual(fr.box.width, 150, places=1)

    def test_refresh_after_move(self):
        lab, t, *_ = _label()
        tab = P.LayoutTab()
        tab.set_target(t, lab)
        t.box.x = P.pt(30)
        tab.refresh()
        self.assertAlmostEqual(tab.gx.value(), 30, places=1)


class MehrTabTest(unittest.TestCase):
    def test_name_emoji_delete(self):
        lab, t, im, _fr = _label()
        tab = P.MehrTab()
        c, emo, dele = Counter(tab.changed), Counter(tab.insert_emoji_requested), Counter(tab.delete_requested)
        tab.set_target(t, lab)
        self.assertTrue(tab.sec_emoji.isVisibleTo(tab))
        tab.name.setText("Hostname")
        tab.name.editingFinished.emit()
        self.assertEqual(t.box.name, "Hostname")
        tab.btn_emoji.click()
        tab.btn_delete.click()
        self.assertEqual((c.n, emo.n, dele.n), (1, 1, 1))
        tab.set_target(im, lab)
        self.assertFalse(tab.sec_emoji.isVisibleTo(tab))


class _FakeSymbolTab(QLabel):
    from PyQt5.QtCore import pyqtSignal
    changed = pyqtSignal()

    def __init__(self):
        super().__init__("Symbol-Reiter (Attrappe)")
        self.target = None

    def set_target(self, obj, label=None):
        self.target = obj


class ObjectPropertiesWidgetTest(unittest.TestCase):
    def test_tabs_by_kind(self):
        lab, t, im, fr = _label()
        made = []

        def sym_factory():
            made.append(1)
            return _FakeSymbolTab()
        w = P.ObjectPropertiesWidget(extra_tabs={"symbol": sym_factory})
        c, oc = Counter(w.changed), Counter(w.object_changed)
        w.set_target(t, lab)
        self.assertEqual(w.tab_titles(), ["Text", "Layout", "Mehr"])
        w.select_tab("Layout")
        w.set_target(im, lab)                                  # Layout bleibt gewählt
        self.assertEqual(w.tab_titles(), ["Bild", "Layout", "Mehr"])
        self.assertIs(w.current_tab(), w.layout_tab)
        w.set_target(fr, lab)
        self.assertEqual(w.tab_titles(), ["Layout", "Mehr"])
        bc = BarcodeObject(Box(10, 2, 20, 20, name="Barcode1"), data="x")
        w.set_target(bc, lab)
        self.assertEqual(w.tab_titles(), ["Layout", "Mehr"])   # ohne Barcode-Fabrik
        sym = TextObject(Box(10, 2, 20, 20, name="Symbol4"), "🔌")
        self.assertEqual(P.kind_of(sym), "symbol")
        w.set_target(sym, lab)
        self.assertEqual(w.tab_titles(), ["Symbol", "Layout", "Mehr"])
        self.assertIs(w.extra_widgets["symbol"].target, sym)
        w.set_target(t, lab)
        w.set_target(sym, lab)
        self.assertEqual(len(made), 1)                         # Fabrik nur einmal
        # Änderung in einem Reiter -> Signal nach außen, andere Reiter nachgezogen
        w.set_target(im, lab)
        w.select_tab("layout")
        w.layout_tab.center_vertically()
        self.assertEqual((c.n, oc.n), (1, 1))
        w.extra_widgets["symbol"].changed.emit()
        self.assertEqual(c.n, 2)
        # Löschen/Emoji werden durchgereicht
        d, e = Counter(w.delete_requested), Counter(w.insert_emoji_requested)
        w.mehr_tab.btn_delete.click()
        w.set_target(t, lab)
        w.mehr_tab.btn_emoji.click()
        self.assertEqual((d.n, e.n), (1, 1))
        w.set_target(None, None)
        self.assertEqual(w.tab_titles(), [])

    def test_symbol_without_factory_uses_text(self):
        w = P.ObjectPropertiesWidget()
        sym = TextObject(Box(10, 2, 20, 20, name="Symbol1"), "🔌")
        w.set_target(sym, Label())
        self.assertEqual(w.tab_titles(), ["Text", "Layout", "Mehr"])


def _text_tab_min_width(lang: str) -> int:
    """Mindestbreite des Text-Reiters mit allen Abschnitten offen und gesetztem Ziel (Hinweise sichtbar)."""
    set_language(lang)
    try:
        lab, t, *_ = _label()
        tab = P.TextTab()
        tab.set_target(t, lab)
        for sec in (tab.sec_content, tab.sec_font, tab.sec_align, tab.sec_dir, tab.sec_space, tab.sec_field,
                    tab.sec_number):
            sec.set_open(True)
        tab.runs_hint.show()
        tab.store_default()              # Hinweis „Neuer Text: …“ sichtbar
        tab.resize(P.PANEL_WIDTH, 1000)
        tab.show()
        APP.processEvents()
        tab.layout().activate()
        w = tab.minimumSizeHint().width()
        tab.close()
        return w
    finally:
        set_language("de")


class TextTabWidthTest(unittest.TestCase):
    """Der Text-Reiter muss in die ~340 px breite rechte Leiste passen (kein Querscrollen, nichts abgeschnitten)."""

    def test_fits_panel_german(self):
        self.assertLessEqual(_text_tab_min_width("de"), P.PANEL_WIDTH)

    def test_fits_panel_english(self):
        self.assertLessEqual(_text_tab_min_width("en"), P.PANEL_WIDTH)

    def test_style_names_translated(self):
        tab = P.TextTab()
        self.assertEqual([tab.font_style.itemText(i) for i in range(4)], ["Normal", "Fett", "Kursiv", "Fett kursiv"])
        set_language("en")
        try:
            tab = P.TextTab()
            self.assertEqual([tab.font_style.itemText(i) for i in range(4)],
                             ["Regular", "Bold", "Italic", "Bold Italic"])
        finally:
            set_language("de")

    def test_check_rows_toggle_by_text(self):
        tab = P.TextTab()
        lab, t, *_ = _label()
        tab.set_target(t, lab)
        before = tab.autolen.isChecked()
        tab.autolen.parent().text_label.mousePressEvent(None)
        self.assertNotEqual(tab.autolen.isChecked(), before)
        self.assertEqual(t.control == "AUTOLEN", tab.autolen.isChecked())


class TranslationTest(unittest.TestCase):
    def test_english_ui(self):
        lab, t, im, _fr = _label()
        set_language("en")
        try:
            tab = P.TextTab()
            tab.set_target(t, lab)
            self.assertEqual(tab.sec_font.toggle.text(), "Font")
            self.assertEqual(tab.sec_field.toggle.text(), "Text box")
            self.assertEqual(tab.btn_default.text(), "Set as default")
            self.assertEqual(tab.btn_bold.toolTip(), "Bold")
            self.assertIn("2 differently formatted sections", tab.runs_hint.text())
            img = P.ImageTab()
            self.assertEqual(img.btn_change.text(), "Change…")
            self.assertEqual(img.sec_mono.toggle.text(), "Black and white")
            w = P.ObjectPropertiesWidget()
            w.set_target(im, lab)
            self.assertEqual(w.tab_titles(), ["Image", "Layout", "More"])
            self.assertTrue(w.select_tab("More") and w.select_tab("mehr"))
            self.assertEqual(w.mehr_tab.btn_delete.text(), "Delete object")
        finally:
            set_language("de")
        self.assertEqual(P.TextTab().btn_default.text(), "Als Standard festlegen")


if __name__ == "__main__":
    unittest.main()
