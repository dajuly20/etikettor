# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für Barcode- und Druckdialog (ohne Bildschirm, ohne Drucker).

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_dialogs   (oder python3 tests/test_dialogs.py)
Es wird NIE echt gedruckt: print_label ist immer eine Attrappe. Screenshots landen in $ETIKETTOR_SHOTS/dialogs.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SHOTS = os.path.join(os.environ.get("ETIKETTOR_SHOTS") or os.path.join(tempfile.gettempdir(), "etikettor-tests"), "dialogs")

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtWidgets import QApplication, QDialog  # noqa: E402

from etikettor import barcodedialog as bd  # noqa: E402
from etikettor import printdialog as pdlg  # noqa: E402
from etikettor.i18n import set_language  # noqa: E402
from etikettor.inserts import make_barcode  # noqa: E402
from etikettor.model import Box, Font, Label, TextObject  # noqa: E402

APP = QApplication.instance() or QApplication([])
set_language("de")          # the dialog tests check the German UI (print dialog: English check below)


class _MP:
    """Kleiner Ersatz für pytests monkeypatch (setattr mit Rücksetzen)."""

    def __init__(self):
        self._undo = []

    def setattr(self, obj, name, value):
        self._undo.append((obj, name, obj.__dict__.get(name, mock.sentinel.missing)))
        setattr(obj, name, value)

    def undo(self):
        for obj, name, old in reversed(self._undo):
            if old is mock.sentinel.missing:
                delattr(obj, name)
            else:
                setattr(obj, name, old)
        self._undo.clear()


def _shot(widget, name):
    os.makedirs(SHOTS, exist_ok=True)
    widget.show()
    APP.processEvents()
    widget.grab().save(os.path.join(SHOTS, name))


def _label(tape=12):
    lab = Label(tape_mm=tape)
    lab.objects.append(TextObject(box=Box(5.6, 2.8, 90, 28, name="Text1"), text="🖥️ Host: example\n192.0.2.10",
                                  font=Font(size=9)))
    return lab


# ---------------------------------------------------------------- Helfer

def test_wifi_string_and_escape():
    assert bd.wifi_string("Heim", "geheim") == "WIFI:T:WPA;S:Heim;P:geheim;;"
    assert bd.wifi_escape('a;b,c:d"e\\f') == 'a\\;b\\,c\\:d\\"e\\\\f'
    assert bd.wifi_string('My;Net', 'p:w,"x"', "WEP", hidden=True) == \
        'WIFI:T:WEP;S:My\\;Net;P:p\\:w\\,\\"x\\";H:true;;'
    assert bd.wifi_string("Gast", "egal", "nopass") == "WIFI:T:nopass;S:Gast;;"


def test_validate():
    assert bd.validate("qr", "https://example.org") == ""
    assert bd.validate("code128", "ABC-123") == ""
    assert bd.validate("code128", "Größe")          # Umlaute gehen in Code 128 nicht
    assert bd.validate("qr", "")


# ---------------------------------------------------------------- ProtocolDialog

def test_protocol_dialog_qr_first_and_choose():
    dlg = bd.ProtocolDialog()
    assert dlg.list.item(0).data(Qt.UserRole) == "qr"
    assert dlg.list.item(1).data(Qt.UserRole) == "code128"
    for i in range(2, dlg.list.count()):
        it = dlg.list.item(i)
        assert not it.flags() & Qt.ItemIsEnabled
        assert it.toolTip() == "kommt später"
    assert dlg.current_kind() == "qr"
    assert dlg.example.pixmap() is not None and not dlg.example.pixmap().isNull()
    assert "2D" in dlg.info_fields["Format"].text()
    _shot(dlg, "protocol-dialog.png")
    # QR wählen
    from PyQt5.QtCore import QTimer
    QTimer.singleShot(0, dlg.accept)
    assert dlg.exec_() == "qr"
    # CODE128 wählen
    dlg2 = bd.ProtocolDialog()
    dlg2.select("code128")
    assert dlg2.current_kind() == "code128"
    QTimer.singleShot(0, dlg2.accept)
    assert dlg2.exec_() == "code128"
    # Abbrechen
    dlg3 = bd.ProtocolDialog()
    QTimer.singleShot(0, dlg3.reject)
    assert dlg3.exec_() is None


# ---------------------------------------------------------------- BarcodeTab

def test_barcode_tab_edits_object():
    lab = _label()
    obj = make_barcode(lab, "https://example.org", "qr")
    lab.objects.append(obj)
    tab = bd.BarcodeTab()
    hits = []
    tab.changed.connect(lambda: hits.append(1))
    tab.set_target(obj, lab)
    assert hits == []                                   # Laden meldet nichts
    tab.data.setPlainText("https://example.org")
    assert obj.data == "https://example.org"
    assert hits
    tab.show_text.setChecked(True)
    assert obj.show_text is True
    tab.ecc.setCurrentIndex(3)
    assert bd.get_ecc(obj) == "H"
    assert obj.box.width == obj.box.height              # QR bleibt quadratisch
    # Art wechseln: Code 128, Breite folgt den Daten
    tab.set_kind("code128")
    assert obj.symbology == "code128"
    tab.data.setPlainText("ABC-123")
    assert obj.box.width > obj.box.height
    assert not tab.ecc_row.isVisibleTo(tab)
    tab.set_kind("qr")
    tab.data.setPlainText("https://example.org")
    _shot(tab, "barcode-tab.png")


def test_barcode_tab_wifi_helper(monkeypatch):
    lab = _label()
    obj = make_barcode(lab, "x", "qr")
    tab = bd.BarcodeTab()
    tab.set_target(obj, lab)

    def fake_exec(self):
        self.ssid.setText("WG;Netz")
        self.password.setText('pa:ss"wort')
        self.security.setCurrentIndex(0)
        return QDialog.Accepted
    monkeypatch.setattr(bd.WifiDialog, "exec_", fake_exec)
    s = tab.fill_wifi()
    assert s == 'WIFI:T:WPA;S:WG\\;Netz;P:pa\\:ss\\"wort;;'
    assert obj.data == s
    tab.fill_url()
    assert obj.data == "https://"


def test_insert_flow(monkeypatch):
    lab = _label()
    monkeypatch.setattr(bd.ProtocolDialog, "exec_", lambda self: "qr")

    def fake_edit(self):
        self.tab.data.setPlainText("https://example.org/x")
        self.tab.ecc.setCurrentIndex(2)
        assert self.btn_ok.isEnabled()
        _shot(self, "barcode-edit-dialog.png")
        return QDialog.Accepted
    monkeypatch.setattr(bd.BarcodeEditDialog, "exec_", fake_edit)
    o = bd.insert_barcode_flow(None, lab)
    assert o is not None and o.symbology == "qr" and o.data == "https://example.org/x"
    assert o.box.name == "Barcode1" and o.box.x > 90
    assert bd.get_ecc(o) == "Q"
    assert o not in lab.objects                         # einfügen macht der Editor

    monkeypatch.setattr(bd.ProtocolDialog, "exec_", lambda self: "code128")
    monkeypatch.setattr(bd.BarcodeEditDialog, "exec_",
                        lambda self: (self.tab.data.setPlainText("KABEL-07"), QDialog.Accepted)[1])
    o = bd.insert_barcode_flow(None, lab)
    assert o.symbology == "code128" and o.show_text and o.data == "KABEL-07"

    monkeypatch.setattr(bd.ProtocolDialog, "exec_", lambda self: None)
    assert bd.insert_barcode_flow(None, lab) is None
    monkeypatch.setattr(bd.ProtocolDialog, "exec_", lambda self: "qr")
    monkeypatch.setattr(bd.BarcodeEditDialog, "exec_", lambda self: QDialog.Rejected)
    assert bd.insert_barcode_flow(None, lab) is None


def test_edit_dialog_ok_needs_valid_data():
    lab = _label()
    obj = bd.BarcodeObject(box=Box(0, 0, 10, 28), symbology="code128", data="")
    dlg = bd.BarcodeEditDialog(obj, lab)
    assert not dlg.btn_ok.isEnabled()
    dlg.tab.data.setPlainText("Ü")
    assert not dlg.btn_ok.isEnabled() and dlg.tab.error.isVisibleTo(dlg.tab)
    dlg.tab.data.setPlainText("OK-1")
    assert dlg.btn_ok.isEnabled()


def test_barcode_english():
    """Quelltexte englisch: Protokoll-Dialog, BarcodeTab, Fehlermeldungen; danach wieder Deutsch."""
    try:
        set_language("en")
        assert bd.validate("qr", "") == "No data."
        assert bd.validate("code128", "Größe").startswith("Invalid for CODE128: Code 128: character")
        dlg = bd.ProtocolDialog()
        assert dlg.list.item(0).text() == "QR code"
        assert dlg.list.item(2).toolTip() == "coming in a later version"
        assert "2D matrix" in dlg.info_fields["Format"].text()
        assert dlg.info_fields["Usage"].text().startswith("General")
        lab = _label()
        obj = make_barcode(lab, "https://example.org", "qr")
        tab = bd.BarcodeTab()
        tab.set_target(obj, lab)
        assert tab.show_text.text() == "Show human-readable text"
        assert tab.btn_change.text() == "Change…" and tab.btn_wifi.text() == "Wi-Fi…"
        assert tab.chars_info.text() == "Characters: all characters"
        assert tab.size_info.text().startswith("Size: ")
        w = bd.WifiDialog()
        assert w.windowTitle() == "Wi-Fi access as QR code"
    finally:
        set_language("de")
    assert bd.validate("qr", "") == "Keine Daten."
    assert bd.ProtocolDialog().list.item(0).text() == "QR-Code"
    tab = bd.BarcodeTab()
    assert tab.show_text.text() == "Klartext anzeigen" and tab.btn_wifi.text() == "WLAN …"


# ---------------------------------------------------------------- PrintDialog

class FakeRender:
    """render.render echt, print_label als Attrappe mit voller (neuer) Signatur."""

    def __init__(self):
        from etikettor import render
        self.render = render.render
        self.calls = []

    def print_label(self, label, queue="PT-P700", host=None, dry_run=False, copies=1, auto_cut=True,
                    chain=False, mirror=False):
        self.calls.append(dict(queue=queue, host=host, dry_run=dry_run, copies=copies, auto_cut=auto_cut,
                               chain=chain, mirror=mirror))
        return "width 12 mm, 301 lines" if dry_run else "request id is PT-P700-1"


class OldRender(FakeRender):
    """Alte Signatur ohne copies/auto_cut/chain/mirror, aber **kwargs-los über Umweg (TypeError-Pfad)."""

    def print_label(self, label, queue="PT-P700", host=None, dry_run=False, **kw):
        bad = [k for k in kw if k not in ("auto_cut",)]
        if bad:
            raise TypeError(f"print_label() got an unexpected keyword argument '{bad[0]}'")
        self.calls.append(dict(queue=queue, dry_run=dry_run, **kw))
        return "ok"


def test_print_dialog_requires_tape_confirmation():
    lab = _label()
    fake = FakeRender()
    dlg = pdlg.PrintDialog(lab, queue="PT-P700", render_module=fake)
    assert "12 mm" in dlg.confirm.text()
    assert not dlg.btn_print.isEnabled()
    assert dlg.do_print() == "" and fake.calls == []     # ohne Haken passiert nichts
    dlg.copies.setValue(3)
    dlg.chain.setChecked(True)
    dlg.mirror.setChecked(True)
    dlg.auto_cut.setChecked(False)
    assert "3" in dlg.count_label.text() and dlg.preview.count.text() == "× 3"
    assert dlg.sketch.cut_positions() == [0]            # nur Vorlauf, kein Schnitt dazwischen, keiner am Ende
    _shot(dlg, "print-dialog-options.png")
    dlg.confirm.setChecked(True)
    assert dlg.btn_print.isEnabled()
    dlg.do_print()
    assert fake.calls[-1] == dict(queue="PT-P700", host=None, dry_run=False, copies=3, auto_cut=False,
                                  chain=True, mirror=True)
    assert dlg.printed
    assert not dlg.confirm.isChecked() and not dlg.btn_print.isEnabled()   # Haken zurückgesetzt


def test_print_dialog_dry_run_and_special_tape():
    lab = _label(24)
    fake = FakeRender()
    dlg = pdlg.PrintDialog(lab, render_module=fake)
    assert "24 mm" in dlg.confirm.text()
    dlg.special.setChecked(True)
    assert not dlg.auto_cut.isEnabled()
    assert dlg.settings["auto_cut"] is False and dlg.settings["special_tape"] is True
    assert dlg.sketch.cut_positions() == []
    txt = dlg.dry_run()
    assert fake.calls[-1]["dry_run"] is True and fake.calls[-1]["auto_cut"] is False
    assert "Probelauf" in txt and "301 lines" in txt and dlg.output.isVisibleTo(dlg)
    assert not dlg.printed


def test_print_dialog_old_print_label_fallback():
    lab = _label()
    old = OldRender()
    dlg = pdlg.PrintDialog(lab, render_module=old)
    dlg.copies.setValue(2)
    dlg.mirror.setChecked(True)
    dlg.confirm.setChecked(True)
    txt = dlg.do_print()
    assert len(old.calls) == 2                          # copies unbekannt -> zwei Aufträge
    assert all("copies" not in c and "mirror" not in c for c in old.calls)
    assert "Hinweis" in txt and "mirror" in txt


def test_print_dialog_screenshot_default():
    lab = _label()
    dlg = pdlg.PrintDialog(lab, render_module=FakeRender())
    dlg.resize(1000, 640)
    dlg.preview.step_zoom(+1)
    dlg.preview.step_zoom(+1)
    _shot(dlg, "print-dialog.png")
    assert dlg.preview.zoom == 200
    s = dlg.settings
    assert s["queue"] == "PT-P700" and s["copies"] == 1 and s["auto_cut"] is True and s["tape_mm"] == 12


def test_print_dialog_english():
    set_language("en")
    try:
        fake = FakeRender()
        dlg = pdlg.PrintDialog(_label(), render_module=fake)
        assert dlg.windowTitle() == "Print"
        assert dlg.confirm.text() == "Yes, 12 mm tape is loaded"
        assert (dlg.btn_print.text(), dlg.btn_cancel.text(), dlg.btn_dry.text()) == ("Print", "Cancel", "Dry run")
        assert dlg.auto_cut.text() == "Auto cut" and dlg.special.text() == "Special tape (no cut)"
        assert "Number of labels" in dlg.count_label.text()
        txt = dlg.dry_run()                              # fake print function, nothing is printed
        assert txt.startswith("Dry run (nothing printed): ") and fake.calls[-1]["dry_run"] is True
        dlg.btn_more.setChecked(True)
        assert dlg.btn_more.text() == "Less"
    finally:
        set_language("de")
    dlg_de = pdlg.PrintDialog(_label(), render_module=FakeRender())
    assert dlg_de.btn_print.text() == "Drucken"


class DialogTests(unittest.TestCase):
    """Sammelt die test_*-Funktionen oben für unittest (pytest findet sie auch direkt)."""


def _wrap(fn):
    def t(self):
        if "monkeypatch" in fn.__code__.co_varnames[:fn.__code__.co_argcount]:
            mp = _MP()
            try:
                fn(mp)
            finally:
                mp.undo()
        else:
            fn()
    t.__name__ = fn.__name__
    return t


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(DialogTests, _n, _wrap(_f))
        del globals()[_n]
del _n, _f


if __name__ == "__main__":
    unittest.main()
