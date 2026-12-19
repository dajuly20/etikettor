# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the “New from template” library (built-in and user templates, dialog). No display, no printer.

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_templates
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from PyQt5.QtWidgets import QApplication, QDialog  # noqa: E402

from etikettor import lbx, render  # noqa: E402
from etikettor import templatedialog as td  # noqa: E402
from etikettor.i18n import parse_po, set_language  # noqa: E402
from etikettor.model import BarcodeObject, Label, TextObject  # noqa: E402

APP = QApplication.instance() or QApplication([])


def _by_name(lab: Label, name: str):
    return next(o for o in lab.objects if o.box.name == name)


class BuiltinTemplates(unittest.TestCase):
    def setUp(self):
        set_language("en")
        self.templates = td.builtin_templates()

    def test_index_complete(self):
        entries = json.loads(td.INDEX_FILE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(entries), 6)
        self.assertEqual(len(self.templates), len(entries), "every index entry has its .lbx file")
        files = {p.name for p in td.BUILTIN_DIR.glob("*.lbx")}
        self.assertEqual(files, {e["file"] for e in entries}, "no .lbx without index entry")
        tapes = sorted(t.tape_mm for t in self.templates)
        self.assertIn(12, tapes)
        self.assertIn(24, tapes)

    def test_load_and_render(self):
        for t in self.templates:
            with self.subTest(t.path.name):
                lab = lbx.load(t.path)
                self.assertIn(lab.tape_mm, (12, 24))
                img = render.render(lab)
                self.assertEqual(img.height, render._px(lab.tape_width, render.DPI))
                self.assertEqual(img.convert("L").getextrema()[0], 0, "something is printed")

    def test_fields_point_to_objects(self):
        for t in self.templates:
            names = {o.box.name for o in t.label().objects}
            for f in t.fields:
                with self.subTest(t.path.name, field=f.object):
                    self.assertIn(f.object, names)
                    o = _by_name(t.label(), f.object)
                    self.assertEqual(o.data if isinstance(o, BarcodeObject) else o.text, f.default)

    def test_fill_fields(self):
        for t in self.templates:
            values = {f.object: f"X{i} {f.object}" for i, f in enumerate(t.fields)}
            lab = t.make_label(values)
            for name, v in values.items():
                o = _by_name(lab, name)
                with self.subTest(t.path.name, field=name):
                    if isinstance(o, TextObject):
                        self.assertEqual(o.text, v)
                        self.assertEqual(sum(r.length for r in o.runs_or_default()), len(v))
                    else:
                        self.assertEqual(o.data, v)
            render.render(lab)
            # the template itself is untouched
            self.assertNotIn("X0", "".join(getattr(o, "text", "") for o in t.label().objects))

    def test_autolen_width_follows_text(self):
        t = next(t for t in self.templates if t.path.name == "cable-12mm.lbx")
        short = _by_name(t.make_label({"Name": "A"}), "Name").box.width
        long_ = _by_name(t.make_label({"Name": "A much longer cable name"}), "Name").box.width
        self.assertLess(short, long_)

    def test_specific_content(self):
        host = next(t for t in self.templates if t.path.name == "host-ip-12mm.lbx")
        self.assertTrue(_by_name(host.label(), "IP").text.endswith("192.0.2.10"))
        qr = next(t for t in self.templates if t.path.name == "qr-link-24mm.lbx")
        self.assertEqual(_by_name(qr.make_label({"QR": "https://example.org/x"}), "QR").data, "https://example.org/x")

    def test_generator_in_sync(self):
        import make_templates
        self.assertEqual(make_templates.index_data(), json.loads(td.INDEX_FILE.read_text(encoding="utf-8")))
        self.assertEqual(make_templates.strings_py(make_templates.index_data()),
                         (td.BUILTIN_DIR / "_strings.py").read_text(encoding="utf-8"))

    def test_german_strings(self):
        po = parse_po((ROOT / "etikettor" / "locale" / "de" / "templates.po").read_text(encoding="utf-8"))
        for t in self.templates:
            self.assertIn(t.title, po)
            for f in t.fields:
                self.assertTrue(f.label in po or f.label in ("Name", "Text"), f.label)


class UserTemplates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="etikettor-tpl-")
        self._old = os.environ.get("ETIKETTOR_TEMPLATE_DIR")
        os.environ["ETIKETTOR_TEMPLATE_DIR"] = self.tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("ETIKETTOR_TEMPLATE_DIR", None)
        else:
            os.environ["ETIKETTOR_TEMPLATE_DIR"] = self._old
        self.tmp.cleanup()

    def test_save_and_list(self):
        lab = td.builtin_templates()[1].make_label({"Host": "nas", "IP": "192.0.2.20"})
        p = td.save_user_template(lab, "My host / label")
        self.assertTrue(p.exists())
        self.assertEqual(p.parent, Path(self.tmp.name))
        self.assertNotIn("/", p.name[:-4])
        self.assertEqual(lab.revision, 0, "the document itself is not modified")
        users = td.user_templates()
        self.assertEqual(len(users), 1)
        u = users[0]
        self.assertFalse(u.builtin)
        self.assertEqual(u.title, "My host / label")
        self.assertEqual({f.object for f in u.fields}, {"Host", "IP"})
        new = u.make_label({"IP": "192.0.2.30"})
        self.assertEqual(_by_name(new, "IP").text, "192.0.2.30")
        self.assertEqual(_by_name(new, "Host").text, "nas")
        self.assertIn(u.path, [t.path for t in td.all_templates()])

    def test_broken_file_skipped(self):
        (Path(self.tmp.name) / "broken.lbx").write_bytes(b"not a zip")
        self.assertEqual(td.user_templates(), [])


class Dialog(unittest.TestCase):
    def test_dialog_returns_label(self):
        set_language("de")
        try:
            dlg = td.TemplateDialog(templates=td.builtin_templates())
            self.assertEqual(dlg.list.count(), len(dlg.templates))
            row = next(i for i, t in enumerate(dlg.templates) if t.path.name == "usb-drive-24mm.lbx")
            dlg.list.setCurrentRow(row)
            self.assertEqual(set(dlg.edits), {"Name", "Capacity"})
            self.assertIn("USB-Laufwerk", dlg.title.text())
            dlg.edits["Capacity"].setText("4 TB")
            self.assertIsNotNone(dlg.preview.pixmap())
            dlg.accept()
            self.assertEqual(dlg.result(), QDialog.Accepted)
            lab = dlg.result_label()
            self.assertIsInstance(lab, Label)
            self.assertEqual(lab.tape_mm, 24)
            self.assertEqual(_by_name(lab, "Capacity").text, "4 TB")
            self.assertEqual(lab.title, "")
        finally:
            set_language("en")

    def test_empty_dialog(self):
        dlg = td.TemplateDialog(templates=[])
        self.assertIsNone(dlg.result_label())
        dlg.accept()
        self.assertIsNone(dlg.result_label())


class EditorHook(unittest.TestCase):
    def test_new_from_template(self):
        from unittest import mock

        from PyQt5.QtCore import QSettings
        from PyQt5.QtGui import QKeySequence
        settings_dir = tempfile.mkdtemp(prefix="etikettor-tpl-settings-")
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, settings_dir)
        from etikettor import editor
        win = editor.MainWindow()
        self.assertEqual(win.act_from_template.shortcut(), QKeySequence("Ctrl+Shift+N"))
        t = next(t for t in td.builtin_templates() if t.path.name == "qr-link-24mm.lbx")

        def fake_exec(dlg):
            dlg.list.setCurrentRow(dlg.templates.index(next(x for x in dlg.templates if x.path == t.path)))
            dlg.edits["Caption"].setText("Docs")
            dlg.accept()
            return QDialog.Accepted

        with mock.patch.object(td.TemplateDialog, "exec_", fake_exec):
            win.file_new_from_template()
        self.assertIsNone(win.path)
        self.assertFalse(win.dirty)
        self.assertEqual(win.label.tape_mm, 24)
        self.assertEqual(_by_name(win.label, "Caption").text, "Docs")
        win.close()


if __name__ == "__main__":
    unittest.main()
