# SPDX-License-Identifier: GPL-3.0-or-later
"""Sprint 6 polish: template sample texts in the UI language, locale number formatting, one symbol rule.
No display, no printer.

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_polish
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QLocale, QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

_SETTINGS = os.path.join(tempfile.gettempdir(), "etikettor-tests", "polish-settings")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SETTINGS)

from etikettor import i18n, icons, model, panels, symbols  # noqa: E402
from etikettor import templatedialog as td  # noqa: E402
from etikettor.model import Box, Label, TextObject  # noqa: E402

APP = QApplication.instance() or QApplication([])


def _by_name(lab, name):
    return next(o for o in lab.objects if o.box.name == name)


def _tpl(file):
    return next(t for t in td.builtin_templates() if t.path.name == file)


class _Lang(unittest.TestCase):
    lang = "en"

    def setUp(self):
        self._old = QLocale()
        i18n.set_language(self.lang)
        QLocale.setDefault(QLocale(self.lang))

    def tearDown(self):
        i18n.set_language("en")
        QLocale.setDefault(self._old)


class TemplateDefaultsGerman(_Lang):
    lang = "de"

    def test_split_prefix(self):
        self.assertEqual(td.split_prefix("🔌 Cable name"), ("🔌 ", "Cable name"))
        self.assertEqual(td.split_prefix("🖥️ hostname"), ("🖥️ ", "hostname"))
        self.assertEqual(td.split_prefix("Scan me"), ("", "Scan me"))

    def test_display_defaults(self):
        self.assertEqual(_tpl("cable-12mm.lbx").display_default(_tpl("cable-12mm.lbx").fields[0]), "🔌 Kabelname")
        usb = _tpl("usb-drive-24mm.lbx")
        self.assertEqual([usb.display_default(f) for f in usb.fields], ["💾 Laufwerksname", "2 TB"])
        host = _tpl("host-ip-12mm.lbx")
        self.assertEqual([host.display_default(f) for f in host.fields], ["🖥️ hostname", "🌐 192.0.2.10"])
        qr = _tpl("qr-link-24mm.lbx")
        self.assertEqual([qr.display_default(f) for f in qr.fields], ["https://example.org", "Scannen"])

    def test_fill_and_thumbnail_use_german(self):
        t = _tpl("cable-12mm.lbx")
        self.assertEqual(_by_name(t.make_label(), "Name").text, "🔌 Kabelname")
        # the English default passed explicitly (e.g. an untouched field) is translated too
        self.assertEqual(_by_name(t.make_label({"Name": "🔌 Cable name"}), "Name").text, "🔌 Kabelname")
        self.assertEqual(_by_name(t.make_label({"Name": "🔌 HDMI"}), "Name").text, "🔌 HDMI")
        self.assertEqual(_by_name(t.preview_label(), "Name").text, "🔌 Kabelname")
        self.assertEqual(_by_name(_tpl("qr-link-24mm.lbx").preview_label(), "Caption").text, "Scannen")
        # the template file itself keeps the English sample
        self.assertEqual(_by_name(t.label(), "Name").text, "🔌 Cable name")

    def test_dialog_fields(self):
        dlg = td.TemplateDialog(templates=td.builtin_templates())
        try:
            row = next(i for i, t in enumerate(dlg.templates) if t.path.name == "usb-drive-24mm.lbx")
            dlg.list.setCurrentRow(row)
            self.assertEqual(dlg.edits["Name"].text(), "💾 Laufwerksname")
            dlg.accept()
            self.assertEqual(_by_name(dlg.result_label(), "Name").text, "💾 Laufwerksname")
        finally:
            dlg.deleteLater()

    def test_user_template_untranslated(self):
        lab = Label(tape_mm=12)
        lab.objects.append(TextObject(Box(5, 3, 40, 20, name="Name"), "🔌 Cable name"))
        with tempfile.TemporaryDirectory() as d:
            td.save_user_template(lab, "mine", Path(d))
            u = td.user_templates(Path(d))[0]
            self.assertFalse(u.builtin)
            self.assertEqual(u.display_default(u.fields[0]), "🔌 Cable name")
            self.assertEqual(_by_name(u.make_label(), "Name").text, "🔌 Cable name")


class TemplateDefaultsEnglish(_Lang):
    lang = "en"

    def test_english_stays(self):
        t = _tpl("cable-12mm.lbx")
        self.assertEqual(_by_name(t.make_label(), "Name").text, "🔌 Cable name")
        self.assertIs(t.preview_label(), t.label(), "no re-fill needed in the source language")
        self.assertEqual(_by_name(_tpl("qr-link-24mm.lbx").make_label(), "Caption").text, "Scan me")


class NumberFormat(unittest.TestCase):
    def tearDown(self):
        QLocale.setDefault(QLocale("en"))

    def test_fmt_num(self):
        QLocale.setDefault(QLocale("de"))
        self.assertEqual(i18n.fmt_num(23.8), "23,8")
        self.assertEqual(i18n.fmt_num(1234.56), "1234,6")
        self.assertEqual(i18n.fmt_num(12.0, trim=True), "12")
        self.assertEqual(i18n.fmt_num(10.5, 1, trim=True), "10,5")
        QLocale.setDefault(QLocale("en"))
        self.assertEqual(i18n.fmt_num(23.8), "23.8")
        self.assertEqual(i18n.fmt_num(0.25, 2, trim=True), "0.25")

    def _left_panel_text(self, lang):
        from etikettor import editor
        QLocale.setDefault(QLocale(lang))
        i18n.set_language(lang)
        try:
            p = editor.LabelSettingsPanel()
            lab = Label(tape_mm=12)
            lab.objects.append(TextObject(Box(5.6, 2.8, 60.3, 28, name="Text1"), "Hallo"))
            p.set_label(lab)
            auto = p.len_info.text()
            spin = p.length.text()
            lab.length = editor.pt(40)
            p.refresh_length_info()
            fixed = p.len_info.text()
            p.deleteLater()
            return auto, spin, fixed
        finally:
            i18n.set_language("en")

    def test_left_panel_german_comma(self):
        auto, spin, fixed = self._left_panel_text("de")
        self.assertRegex(auto, r"^automatisch: \d+,\d mm$")
        self.assertIn(",", spin)
        self.assertEqual(auto.split(": ")[1].split(" ")[0], spin.split(" ")[0], "same format as the spin box")
        self.assertRegex(fixed, r"\d+,\d mm$")

    def test_left_panel_english_dot(self):
        auto, spin, fixed = self._left_panel_text("en")
        self.assertRegex(auto, r"^automatic: \d+\.\d mm$")
        self.assertIn(".", spin)
        self.assertRegex(fixed, r"\d+\.\d mm$")

    def test_font_size_text(self):
        QLocale.setDefault(QLocale("en"))
        self.assertEqual(panels._fmt_size(10.5), "10.5")
        self.assertEqual(panels._fmt_size(11.0), "11")
        QLocale.setDefault(QLocale("de"))
        self.assertEqual(panels._fmt_size(10.5), "10,5")


class SymbolRule(unittest.TestCase):
    def _sym(self):
        return symbols.make_symbol(Label(tape_mm=12), "⚡")

    def test_one_helper(self):
        sym = self._sym()
        txt = TextObject(Box(5, 3, 20, 20, name="Text1"), "⚡")
        self.assertTrue(model.is_symbol_object(sym))
        self.assertFalse(model.is_symbol_object(txt))
        self.assertFalse(model.is_symbol_object(None))
        self.assertEqual(panels.kind_of(sym), "symbol")
        self.assertEqual(panels.kind_of(txt), "text")
        self.assertTrue(model._keeps_aspect(sym))
        self.assertFalse(model._keeps_aspect(txt))
        self.assertTrue(symbols.is_symbol(sym))

    def test_shared_by_kind_of_and_change_tape(self):
        calls = []
        orig = model.is_symbol_object

        def spy(o):
            calls.append(o)
            return orig(o)
        model.is_symbol_object = spy
        panels.is_symbol_object = spy
        try:
            sym = self._sym()
            panels.kind_of(sym)
            self.assertIn(sym, calls, "panels.kind_of uses model.is_symbol_object")
            calls.clear()
            lab = Label(tape_mm=12, objects=[sym])
            model.change_tape(lab, 24)
            self.assertIn(sym, calls, "model.change_tape uses model.is_symbol_object")
        finally:
            model.is_symbol_object = orig
            panels.is_symbol_object = orig


class UndoIcons(unittest.TestCase):
    def test_own_fallback(self):
        for name in ("undo", "redo"):
            self.assertFalse(icons.icon(name).isNull())
            self.assertFalse(icons.themed("etikettor-no-such-theme-icon", name).isNull())


if __name__ == "__main__":
    unittest.main()
