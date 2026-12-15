# SPDX-License-Identifier: GPL-3.0-or-later
"""Rauchtest für die Editor-Oberfläche (ohne Bildschirm, ohne Drucker).

Start:  QT_QPA_PLATFORM=offscreen python3 tests/test_editor_smoke.py
(läuft auch unter pytest). Screenshots landen in $ETIKETTOR_SHOTS bzw. im temporären Ordner etikettor-tests/gui.
Es wird NIE echt gedruckt: render.print_label wird durch eine Attrappe ersetzt, die nur Probeläufe annimmt,
und der Druckdialog bekommt zusätzlich ein eigenes Attrappen-Modul.
"""
import os
import sys
import tempfile
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

sys.path.insert(0, os.path.join(ROOT, "tests"))

import ptouch_fixture  # noqa: E402

SHOTS = os.environ.get("ETIKETTOR_SHOTS") or os.path.join(tempfile.gettempdir(), "etikettor-tests", "gui")
# Datei im Aufbau von P-touch Editor mit Brother-Symbolen (Symbol3 Elektrotechnik, Symbol5 „Büro“)
SAMPLE = str(ptouch_fixture.write_clipart_image(
    __import__("pathlib").Path(tempfile.mkdtemp(prefix="etikettor-smoke-")) / "Clipart-Label.lbx"))
SAMPLE_IMAGE = os.path.join(ROOT, "samples", "image-house.lbx")

from PyQt5.QtCore import QEvent, QPointF, QSettings, Qt  # noqa: E402
from PyQt5.QtGui import QKeyEvent  # noqa: E402
from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

# Einstellungen (zuletzt geöffnet, Standardschrift) nicht ins echte ~/.config schreiben
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, os.path.join(SHOTS, "settings"))
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, os.path.join(SHOTS, "settings"))

from etikettor import i18n  # noqa: E402

i18n.set_language("de")   # the assertions below check the German UI (strings come from locale/de/*.po)

from etikettor import barcodedialog, editor, panels, printdialog, symbolpanel, symbols  # noqa: E402
from etikettor import render as R  # noqa: E402
from etikettor.model import (BarcodeObject, ClipartObject, ImageObject, LineObject, TextObject)  # noqa: E402

MESSAGES = []
ANSWER = {"question": QMessageBox.Yes}
PRINT_CALLS = []


def _fake_print_label(label, queue="PT-P700", host=None, dry_run=False, copies=1, auto_cut=True, chain=False,
                      mirror=False):
    PRINT_CALLS.append(dict(dry_run=dry_run, queue=queue, auto_cut=auto_cut))
    assert dry_run, "Rauchtest darf nicht echt drucken"
    return f"(Attrappe) würde {label.tape_mm} mm an {queue} senden, Autoschnitt {auto_cut}"


def _silence_dialogs():
    """Meldungsfenster und Auswahldialoge blockieren im Test nicht."""
    def info(parent, title, text, *a, **k):
        MESSAGES.append((title, text))
        return QMessageBox.Ok

    def question(parent, title, text, *a, **k):
        MESSAGES.append((title, text))
        return ANSWER["question"]
    QMessageBox.information = staticmethod(info)
    QMessageBox.question = staticmethod(question)
    QMessageBox.critical = staticmethod(info)
    QMessageBox.warning = staticmethod(info)
    # Symbol-Auswahl: liefert ein festes Zeichen
    symbolpanel.SymbolPicker.get_symbol = classmethod(lambda cls, parent=None, current=None: "→")

    # Barcode-Ablauf: Protokoll QR, Daten eintragen, OK
    def proto_exec(self):
        return self.current_kind() or "qr"

    def edit_exec(self):
        self.tab.set_data("https://example.org/x")
        return QDialog.Accepted
    barcodedialog.ProtocolDialog.exec_ = proto_exec
    barcodedialog.BarcodeEditDialog.exec_ = edit_exec
    # Druckdialog nie modal öffnen
    printdialog.PrintDialog.exec_ = lambda self: QDialog.Rejected
    # und echtes Drucken ist ausgeschlossen
    R.print_label = _fake_print_label


def _fake_render_module():
    m = types.ModuleType("fake_render")
    m.render = R.render
    m.print_label = _fake_print_label
    return m


def _app():
    return QApplication.instance() or QApplication([])


def _shot(w, name):
    os.makedirs(SHOTS, exist_ok=True)
    p = os.path.join(SHOTS, name)
    w.grab().save(p)
    return p


def _select(w, app, o):
    w.canvas.select_object(o)
    app.processEvents()


def test_editor_smoke():
    app = _app()
    i18n.set_language("de")
    _silence_dialogs()
    shots = []

    # ---- Öffnen mit Brother-Symbol: einmal fragen, ersetzen, geändert
    MESSAGES.clear()
    ANSWER["question"] = QMessageBox.Yes
    w = editor.MainWindow(SAMPLE)
    w.resize(1600, 900)
    w.show()
    app.processEvents()
    w.canvas.fit_zoom()
    app.processEvents()
    asked = [m for m in MESSAGES if m[1] == i18n._(editor.CLIPART_QUESTION)]
    assert len(asked) == 1, MESSAGES
    assert not any(isinstance(o, ClipartObject) for o in w.label.objects)
    sym = next(o for o in w.label.objects if symbols.is_symbol(o) and o.box.name == "Symbol5")
    assert sym.text == "💻"
    assert w.dirty and w.windowTitle().startswith("Clipart-Label.lbx *")
    assert w.canvas.item_for(sym) is not None

    # „Nein“: Brother-Symbol bleibt als Platzhalter
    ANSWER["question"] = QMessageBox.No
    w.dirty = False
    assert w.open_path(SAMPLE)
    assert any(isinstance(o, ClipartObject) for o in w.label.objects) and not w.dirty
    ANSWER["question"] = QMessageBox.Yes
    assert w.open_path(SAMPLE)
    assert not any(isinstance(o, ClipartObject) for o in w.label.objects)
    sym = next(o for o in w.label.objects if symbols.is_symbol(o))
    w.canvas.fit_zoom()
    app.processEvents()

    # ---- Aufbau: Menüs, leerer Zustand rechts
    menus = [a.text().replace("&", "") for a in w.menuBar().actions()]
    assert menus == ["Datei", "Bearbeiten", "Ansicht", "Einfügen", "Format", "Layout", "Datenbank", "?"], menus
    assert w.props.is_empty() and w.props_header.title.text() == "Keine Auswahl getroffen"
    assert w.props.empty_title.text() == "Kein Objekt ausgewählt"
    assert w.left.expanded and w.right.expanded
    tb = [a.text() for a in w.toolbar.actions() if a.text()]
    order = ["Text", "Rahmen", "Symbol", "Bild", "Linie", "Tabelle", "Barcode", "Datum/Uhrzeit"]
    assert [t for t in tb if t in order] == order, tb
    assert "segoe ui symbol" in editor.FONT_SUBST

    # ---- Text auswählen: Reiter Text | Layout | Mehr
    txt = next(o for o in w.label.objects if isinstance(o, TextObject) and not symbols.is_symbol(o))
    _select(w, app, txt)
    assert not w.props.is_empty()
    assert w.panel.tab_titles() == ["Text", "Layout", "Mehr"]
    assert w.panel.current_tab() is w.panel.text_tab
    assert w.panel.text_tab.text.toPlainText() == txt.text
    shots.append(_shot(w, "01_text.png"))

    # Text ändern -> Modell, Canvas, Vorschau, dirty
    w.dirty = False
    w.panel.text_tab.text.setPlainText(txt.text + " X")
    app.processEvents()
    assert txt.text.endswith(" X") and w.dirty
    assert sum(r.length for r in txt.runs_or_default()) == len(txt.text)
    w.update_preview()
    assert w.preview.last_image is not None, w.preview.last_error

    # Verschieben im Canvas -> Layout-Reiter folgt
    it = w.canvas.item_for(txt)
    x0 = txt.box.x
    it.setPos(it.pos() + QPointF(10, 0))
    app.processEvents()
    assert abs(txt.box.x - (x0 + 10)) < 0.01
    assert abs(w.panel.layout_tab.gx.value() - editor.mm(txt.box.x)) < 0.06
    w0 = txt.box.width
    it.resize_by("r", QPointF(15, 0), base_rect=it.rect(), base_pos=it.pos())
    app.processEvents()
    assert abs(txt.box.width - (w0 + 15)) < 0.01
    assert abs(w.panel.layout_tab.gw.value() - editor.mm(txt.box.width)) < 0.06

    # Layout-Reiter ändert Geometrie -> Canvas-Item folgt
    w.panel.select_tab("Layout")
    w.panel.layout_tab.gx.setValue(20.0)
    app.processEvents()
    assert abs(it.pos().x() - editor.pt(20.0)) < 0.05

    # Strg+B schaltet Fett im Text-Reiter
    b0 = txt.font.bold
    w._toggle_style("btn_bold")
    assert txt.font.bold != b0 and txt.runs == []

    # ---- Sperren: nicht verschieben, keine Griffe, kein Pfeiltasten-Schieben
    w.panel.layout_tab.locked.setChecked(True)
    app.processEvents()
    assert txt.box.locked and it.is_locked()
    assert not (it.flags() & it.ItemIsMovable)
    bx = (txt.box.x, txt.box.width)
    it.resize_by("r", QPointF(10, 0), base_rect=it.rect(), base_pos=it.pos())
    assert (txt.box.x, txt.box.width) == bx
    assert it.handle_at(it.rect().topLeft()) is None
    w.canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier))
    assert txt.box.x == bx[0]
    w.panel.layout_tab.locked.setChecked(False)
    app.processEvents()
    assert it.flags() & it.ItemIsMovable

    # ---- Symbol auswählen: Reiter Symbol | Layout | Mehr, Klick ersetzt Zeichen
    _select(w, app, sym)
    assert w.panel.tab_titles() == ["Symbol", "Layout", "Mehr"], (w.panel.tab_titles(), w.canvas.selected_object(), sym)
    stab = w.panel.current_tab()
    assert isinstance(stab, symbolpanel.SymbolTab) and stab.isEnabled()
    page = w.panel._pages[id(stab)]
    assert page.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff, "Symbolraster: nur eine Scrollfläche"
    assert stab.browser.scroll.height() >= 300, stab.browser.scroll.height()
    shots.append(_shot(w, "02_symbol.png"))
    assert editor.object_tile(sym) is not None, "Symbol muss auf der Arbeitsfläche wie gedruckt erscheinen"
    w.dirty = False
    stab.browser.grid.buttons["🖥"][0].click()
    app.processEvents()
    assert sym.text == "🖥" and w.dirty
    stab.browser.grid.buttons["💻"][0].click()

    # ---- Symbol über die Werkzeugleiste einfügen (Picker-Attrappe liefert „→“)
    n = len(w.label.objects)
    w.act_symbol.trigger()
    app.processEvents()
    assert len(w.label.objects) == n + 1
    ns = w.label.objects[-1]
    assert symbols.is_symbol(ns) and ns.text == "→"
    assert w.canvas.selected_object() is ns and w.panel.tab_titles()[0] == "Symbol"

    # Mehr-Reiter: Löschen
    w.panel.select_tab("Mehr")
    w.panel.mehr_tab.btn_delete.click()
    app.processEvents()
    assert ns not in w.label.objects and w.props.is_empty()

    # Mehr-Reiter: Emoji vorne
    _select(w, app, txt)
    w.panel.select_tab("Mehr")
    orig = editor.EmojiDialog.exec_
    editor.EmojiDialog.exec_ = lambda self: (setattr(self, "result_emoji", "🔌"), QDialog.Accepted)[1]
    w.panel.mehr_tab.btn_emoji.click()
    editor.EmojiDialog.exec_ = orig
    assert txt.text.startswith("🔌 ")

    # ---- Neue Texte mit Standardschrift
    _select(w, app, txt)
    w.panel.select_tab("Text")
    w.panel.text_tab.font_name.setCurrentText("DejaVu Sans")
    w.panel.text_tab.store_default()
    assert panels.default_font().name == "DejaVu Sans"
    o = w.insert_text()
    assert o.font.name == "DejaVu Sans"
    _select(w, app, o)
    w.canvas.delete_selected()
    assert o not in w.label.objects and w.props.is_empty()

    # Linie
    ln = w.insert_line()
    assert isinstance(ln, LineObject) and w.panel.tab_titles() == ["Layout", "Mehr"]
    _select(w, app, ln)
    w.canvas.delete_selected()

    # ---- Barcode: QR zuerst, Reiter Barcode
    n = len(w.label.objects)
    w.act_barcode.trigger()
    app.processEvents()
    assert len(w.label.objects) == n + 1
    bc = w.label.objects[-1]
    assert isinstance(bc, BarcodeObject) and bc.symbology == "qr" and bc.data == "https://example.org/x"
    assert w.canvas.selected_object() is bc
    assert w.panel.tab_titles() == ["Barcode", "Layout", "Mehr"]
    btab = w.panel.current_tab()
    assert isinstance(btab, barcodedialog.BarcodeTab)
    assert editor.object_tile(bc) is not None
    w.update_preview()
    app.processEvents()
    shots.append(_shot(w, "04_qr.png"))
    btab.set_data("https://example.org/y")
    assert bc.data == "https://example.org/y"

    # Rahmen, Formen, Datum über etikettor.inserts
    w.act_frame.trigger()
    fr = w.label.objects[-1]
    assert fr.kind == "frame" and w.canvas.item_for(fr).zValue() < w.canvas.item_for(txt).zValue()
    for a in (w.act_rect, w.act_roundrect, w.act_ellipse):
        a.trigger()
    assert [o.shape for o in w.label.objects[-3:]] == ["rect", "roundrect", "ellipse"]
    w.act_datetime.trigger()
    assert isinstance(w.label.objects[-1], TextObject)
    w.update_preview()
    assert w.preview.last_image is not None, w.preview.last_error

    # ---- Felder aus- und einblenden
    w.left.btn_hide.click()
    assert not w.left.expanded and not w.act_left.isChecked()
    w.act_left.setChecked(True)
    w.right.btn_hide.click()
    assert not w.right.expanded
    w.right.btn_show.click()
    assert w.right.expanded

    # ---- Druckdialog: Probelauf, Bandbestätigung im Gleichlauf, Autoschnitt aus PRINT_SETTINGS
    for o in list(w.label.objects):            # wieder zurück zum geladenen Label für den Dialog
        if o.kind in ("frame", "shape", "barcode") or (isinstance(o, TextObject) and o.box.name.startswith("Datum")):
            w.label.objects.remove(o)
    w.canvas.set_label(w.label)
    w.etikett.set_tape_confirmed(False)
    editor.PRINT_SETTINGS["auto_cut"] = False
    dlg = w.make_print_dialog(render_module=_fake_render_module())
    assert dlg.queue.currentText() == w.etikett.printer_queue() == "PT-P700"
    assert not dlg.auto_cut.isChecked()
    assert not dlg.confirm.isChecked() and not dlg.btn_print.isEnabled()
    dlg.confirm.setChecked(True)
    assert w.etikett.tape_confirmed, "Haken im Dialog -> Feld „Druckmedium“ bestätigt"
    dlg.confirm.setChecked(False)
    assert not w.etikett.tape_confirmed
    dlg.auto_cut.setChecked(True)
    assert editor.PRINT_SETTINGS["auto_cut"] and "an" in w.etikett.cut_info.text()
    out = dlg.dry_run()
    assert "Attrappe" in out, out
    assert dlg.do_print() == "", "ohne Bandbestätigung wird nicht gedruckt"
    dlg.resize(1100, 640)
    dlg.show()
    app.processEvents()
    shots.append(_shot(dlg, "05_druck.png"))
    dlg.close()
    # Feld bereits bestätigt -> Dialog übernimmt den Haken
    w.etikett.set_tape_confirmed(True)
    dlg2 = w.make_print_dialog(render_module=_fake_render_module())
    assert not dlg2.confirm.isChecked() and not dlg2.btn_print.isEnabled()  # Regel: vor jedem Druck neu bestätigen
    dlg2.close()
    w.etikett.set_tape_confirmed(False)
    w.file_print()          # exec_ ist Attrappe: öffnet nur und schließt
    assert PRINT_CALLS and all(c["dry_run"] for c in PRINT_CALLS), PRINT_CALLS
    assert not hasattr(editor, "PrintDialog"), "alter Druckdialog sollte weg sein"

    # ---- Bild: Vorlage mit Bild öffnen, Bild auswählen, Reiter Bild
    w.dirty = False
    assert w.open_path(SAMPLE_IMAGE)
    w.canvas.fit_zoom()
    app.processEvents()
    img = next(o for o in w.label.objects if isinstance(o, ImageObject))
    _select(w, app, img)
    assert w.panel.tab_titles() == ["Bild", "Layout", "Mehr"]
    assert w.panel.current_tab() is w.panel.image_tab
    assert w.panel.image_tab.file_name.text()
    w.update_preview()
    app.processEvents()
    shots.append(_shot(w, "03_bild.png"))
    w.panel.image_tab.brightness.setValue(70)
    assert img.brightness == 70 and w.dirty

    # ---- Später-Knöpfe, Startseite
    MESSAGES.clear()
    w.act_table.trigger()
    assert any("späteren Version" in t for _, t in MESSAGES), MESSAGES
    sd = editor.StartDialog(w.recent_files(), w)
    assert sd.files.count() > 0
    sd.close()

    # ---- Speichern nur in den Scratch-Ordner
    p = os.path.join(SHOTS, "roundtrip.lbx")
    assert w.save_to(p) and os.path.exists(p)

    w.dirty = False
    w.close()
    assert all(c["dry_run"] for c in PRINT_CALLS)
    print("Vorschau-Fehler:", w.preview.last_error or "-")
    for s_ in shots:
        print("Screenshot:", s_)


def test_editor_english():
    """Short pass with the English source strings, plus the View → Language menu."""
    app = _app()
    _silence_dialogs()
    assert i18n.set_language("en") == "en"
    try:
        w = editor.MainWindow()
        w.resize(1600, 900)
        w.show()
        app.processEvents()
        menus = [a.text().replace("&", "") for a in w.menuBar().actions()]
        assert menus == ["File", "Edit", "View", "Insert", "Format", "Layout", "Database", "Help"], menus
        assert w.props_header.title.text() == "No selection"
        assert w.props.empty_title.text() == "No object selected"
        assert w.left.header.title.text() == "Label"
        tb = [a.text() for a in w.toolbar.actions() if a.text()]
        order = ["Text", "Frame", "Symbol", "Image", "Line", "Table", "Barcode", "Date/Time"]
        assert [t for t in tb if t in order] == order, tb
        assert w.btn_start.text() == "Home" and w.btn_shape.text() == "Shape"
        assert w.etikett.btn_check.text() == "Check tape" and w.etikett.fixed_len.text() == "Fixed length"
        assert w.canvas_area.tabs.tabText(0) == "Sheet 1"
        assert w.windowTitle().startswith("Untitled")
        # View → Language: system default + all languages with a locale folder (at least English and German)
        names = [a.text() for a in w.m_language.actions()]
        assert names[0] == "System default" and "English" in names and "Deutsch" in names, names
        assert set(w.language_actions) >= {"", "en", "de"}
        MESSAGES.clear()
        w.choose_language("de")
        assert i18n.saved_language() == "de"
        assert MESSAGES == [("Language", "The language will change after restarting Etikettor.")], MESSAGES
        assert i18n.current_language() == "en", "no live switch, only after a restart"
        w.choose_language("")
        assert i18n.saved_language() is None and w.language_actions[""].isChecked()
        # placeholder strings stay intact
        MESSAGES.clear()
        w.act_table.trigger()
        assert MESSAGES == [("Table", "Table: coming in a later version.")], MESSAGES
        os.makedirs(SHOTS, exist_ok=True)
        print("Screenshot:", _shot(w, "10_english.png"))
        w.dirty = False
        w.close()
    finally:
        i18n.set_language("de")


if __name__ == "__main__":
    test_editor_smoke()
    test_editor_english()
    print("OK")
