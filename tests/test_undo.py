# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für Undo/Redo im Editor (QUndoStack, etikettor/undo.py), ohne Bildschirm und ohne Drucker.

Start:  QT_QPA_PLATFORM=offscreen python3 tests/test_undo.py   (oder python3 -m unittest tests.test_undo)
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QPointF, QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

_SETTINGS_DIR = tempfile.mkdtemp(prefix="etikettor-undo-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS_DIR)   # nicht in ~/.config schreiben
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SETTINGS_DIR)

from etikettor import i18n  # noqa: E402

from etikettor import editor  # noqa: E402
from etikettor.model import TextObject  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)


class UndoTest(unittest.TestCase):
    def setUp(self):
        self._lang = i18n.current_language()
        i18n.set_language("en")             # assertions below check the English descriptions
        self.w = editor.MainWindow()
        self.w.set_label(editor.new_label(12), None)
        self.stack = self.w.undo_stack
        app.processEvents()

    def tearDown(self):
        self.w.undo_stack.setClean()
        self.w.close()
        self.w.deleteLater()
        app.processEvents()
        i18n.set_language(self._lang)

    def text_obj(self) -> TextObject:
        return next(o for o in self.w.label.objects if isinstance(o, TextObject))

    def test_initial_state_clean(self):
        self.assertEqual(self.stack.count(), 0)
        self.assertFalse(self.w.dirty)
        self.assertFalse(self.w.act_undo.isEnabled())
        self.assertEqual(self.w.act_undo.text(), "Undo")

    def test_move_drag_is_one_step_and_undoable(self):
        o = self.text_obj()
        x0, y0 = o.box.x, o.box.y
        it = self.w.canvas.item_for(o)
        self.w.canvas.select_object(o)
        for d in range(1, 6):                       # fünf Mausbewegungen eines Zugs
            it.setPos(x0 + d * 2, y0)
        self.assertEqual(o.box.x, x0 + 10)
        self.assertEqual(self.stack.count(), 1)
        self.assertEqual(self.w.act_undo.text(), "Undo: Move")
        self.assertTrue(self.w.dirty)
        self.w.canvas.interaction_finished.emit()   # Maus losgelassen -> nächster Zug ist ein neuer Schritt
        it.setPos(x0 + 20, y0)
        self.assertEqual(self.stack.count(), 2)

        self.stack.undo()
        self.stack.undo()
        o2 = self.text_obj()
        self.assertEqual((o2.box.x, o2.box.y), (x0, y0))
        self.assertFalse(self.w.dirty)              # sauberer Stand wieder erreicht
        # Auswahl zeigt auf das neue (wiederhergestellte) Objekt, Arbeitsfläche ist neu aufgebaut
        self.assertIs(self.w.canvas.selected_object(), o2)
        self.assertIsNotNone(self.w.canvas.item_for(o2))
        self.assertIsNone(self.w.canvas.item_for(o))
        self.assertIs(self.w.panel.obj, o2)
        self.assertEqual(self.w.act_redo.text(), "Redo: Move")
        self.stack.redo()
        self.assertEqual(self.text_obj().box.x, x0 + 10)

    def test_resize_description(self):
        o = self.text_obj()
        it = self.w.canvas.item_for(o)
        self.w.canvas.select_object(o)
        it.resize_by("r", QPointF(10, 0), it.rect(), it.pos())
        self.assertEqual(self.stack.undoText(), "Resize")
        w = o.box.width
        self.stack.undo()
        self.assertLess(self.text_obj().box.width, w)

    def test_insert_and_delete(self):
        n = len(self.w.label.objects)
        line = self.w.insert_line()
        self.assertEqual(len(self.w.label.objects), n + 1)
        self.assertEqual(self.stack.undoText(), "Insert object")
        self.stack.undo()
        self.assertEqual(len(self.w.label.objects), n)
        self.assertIsNone(self.w.canvas.selected_object())
        self.assertTrue(self.w.props.is_empty())
        self.stack.redo()
        self.assertEqual(len(self.w.label.objects), n + 1)
        restored = self.w.label.objects[-1]
        self.assertEqual(restored, line)            # gleicher Inhalt, neues Objekt
        self.assertIs(self.w.canvas.selected_object(), restored)

        self.w.canvas.select_object(restored)
        self.assertEqual(self.w.canvas.delete_selected(), 1)
        self.assertEqual(self.stack.undoText(), "Delete object")
        self.assertEqual(len(self.w.label.objects), n)
        self.stack.undo()
        self.assertEqual(len(self.w.label.objects), n + 1)
        self.assertIs(self.w.canvas.selected_object(), self.w.label.objects[-1])
        self.stack.redo()
        self.assertEqual(len(self.w.label.objects), n)
        self.assertIsNone(self.w.canvas.selected_object())
        self.assertEqual(len(self.w.canvas.items_by_id), n)

    def test_text_edits_merge_and_font_change(self):
        o = self.text_obj()
        original = o.text
        self.w.canvas.select_object(o)
        tab = self.w.panel.text_tab
        for t in ("A", "AB", "ABC"):
            tab.text.setPlainText(t)
        self.assertEqual(self.text_obj().text, "ABC")
        self.assertEqual(self.stack.count(), 1)
        self.assertEqual(self.stack.undoText(), "Edit text")
        self.stack.undo()
        self.assertEqual(self.text_obj().text, original)
        self.assertEqual(self.w.panel.obj.text, original)
        self.assertEqual(tab.text.toPlainText(), original)

        # Schrift (Fett-Knopf im Text-Reiter) ist ein eigener Schritt mit eigener Beschreibung
        self.w.canvas.select_object(self.text_obj())
        tab.btn_bold.click()
        self.assertTrue(self.text_obj().font.bold or any(r.font.bold for r in self.text_obj().runs))
        self.assertEqual(self.stack.undoText(), "Change font")
        self.stack.undo()
        o = self.text_obj()
        self.assertFalse(o.font.bold or any(r.font.bold for r in o.runs))
        self.assertFalse(tab.btn_bold.isChecked())

    def test_tape_change_relayouts_and_undoes(self):
        o = self.text_obj()
        h12, size12 = o.box.height, o.font.size
        self.w.set_tape(24)
        app.processEvents()
        self.assertEqual(self.w.label.tape_mm, 24)
        t = self.text_obj()
        self.assertGreater(t.box.height, h12)
        self.assertGreater(t.font.size, size12)
        self.assertLessEqual(t.box.y + t.box.height, self.w.label.tape_width - self.w.label.margin_across + 1e-6)
        self.assertEqual(self.stack.undoText(), "Change tape width")
        self.assertTrue(self.w.act_tape24.isChecked())
        self.stack.undo()
        self.assertEqual(self.w.label.tape_mm, 12)
        self.assertEqual(self.w.etikett.tape.currentData(), 12)
        self.assertTrue(self.w.act_tape12.isChecked())
        self.assertEqual((self.text_obj().box.height, self.text_obj().font.size), (h12, size12))
        self.stack.redo()
        self.assertEqual(self.w.label.tape_mm, 24)
        self.assertEqual(self.w.etikett.tape.currentData(), 24)

    def test_margin_steps_merge(self):
        sp = self.w.etikett.margin
        v = sp.value()
        sp.setValue(v + 0.5)
        sp.setValue(v + 1.0)
        self.assertEqual(self.stack.count(), 1)
        self.assertEqual(self.stack.undoText(), "Change margins")
        self.stack.undo()
        self.assertAlmostEqual(sp.value(), v)

    def test_save_marks_clean(self):
        self.w.insert_line()
        self.assertTrue(self.w.dirty)
        self.w.dirty = False                       # wie nach dem Speichern
        self.assertTrue(self.stack.isClean())
        self.stack.undo()
        self.assertTrue(self.w.dirty)
        self.stack.redo()
        self.assertFalse(self.w.dirty)

    def test_shortcuts(self):
        self.assertEqual(self.w.act_undo.shortcut().toString(), "Ctrl+Z")
        self.assertEqual([s.toString() for s in self.w.act_redo.shortcuts()], ["Ctrl+Y", "Ctrl+Shift+Z"])

    def test_german_descriptions(self):
        i18n.set_language("de")
        self.w.insert_line()
        self.assertEqual(self.stack.undoText(), "Objekt einfügen")
        self.assertEqual(self.w.act_undo.text(), "Rückgängig: Objekt einfügen")


if __name__ == "__main__":
    unittest.main()
