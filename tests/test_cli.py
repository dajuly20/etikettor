# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the command line subcommands (etikettor/cli.py, compose.py, settings.py) and the Preferences dialog.
Nothing is ever printed: print paths use --dry-run, or a fake print function that refuses real printing, and the
printer status is faked (ETIKETTOR_PRINTER_DEV points to a missing device in subprocesses).

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_cli
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

# before cli.main() runs: it would otherwise create a QCoreApplication, and the dialog test needs widgets
APP = QApplication.instance() or QApplication([])

_SETTINGS_DIR = tempfile.mkdtemp(prefix="etikettor-cli-settings-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS_DIR)   # not ~/.config
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SETTINGS_DIR)

from PIL import Image  # noqa: E402

from etikettor import cli, compose, lbx, render, settings  # noqa: E402
from etikettor.model import BarcodeObject, TextObject  # noqa: E402
from etikettor.printerstatus import DeviceNotFound, build_status, parse_status  # noqa: E402

HAVE_DRIVER = compose.driver_available()


def fake_status(width):
    def fn():
        return parse_status(build_status(width=width))
    return fn


class FakePrint:
    """Stand-in for render.print_label: records calls, never prints."""

    def __init__(self):
        self.calls = []

    def __call__(self, label, queue="PT-P700", host=None, dry_run=False, copies=1, auto_cut=True, chain=False,
                 mirror=False):
        self.calls.append(dict(label=label, queue=queue, dry_run=dry_run, copies=copies, auto_cut=auto_cut))
        return "fake job"


def png(path):
    """Loaded copy of a PNG (file closed again)."""
    with Image.open(path) as im:
        im.load()
        return im.copy()


def run(*argv):
    """cli.main in-process -> (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err):
        rc = cli.main(list(argv), out=out)
    return rc, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="etikettor-cli-"))
        for k in settings.KEYS:
            settings.set_value(k, None)

    def p(self, name):
        return str(self.tmp / name)


class NewLabel(Base):
    def test_12mm_emoji_text(self):
        rc, out, err = run("new", "--tape", "12", "--emoji", "🔌", "--text", "Desk left", "-o", self.p("a.lbx"),
                           "--preview", self.p("a.png"))
        self.assertEqual(rc, 0, err)
        lab = lbx.load(self.p("a.lbx"))
        self.assertEqual(lab.tape_mm, 12)
        texts = [o for o in lab.objects if isinstance(o, TextObject)]
        self.assertEqual(texts[0].text, "🔌 Desk left")          # emoji in front, as in the templates
        im = png(self.p("a.png"))
        self.assertEqual(im.height, round(lab.tape_width * 180 / 72))   # 84 px on 12 mm
        self.assertGreater(im.width, 200)
        self.assertIsNotNone(im.convert("L").point(lambda v: 255 - v).getbbox())   # has ink

    def test_24mm_two_lines_symbol_and_qr(self):
        rc, out, err = run("new", "--tape", "24", "--emoji", "plug", "--text", "Server\\nrack", "--qr",
                           "https://example.org", "-o", self.p("b.lbx"), "--json")
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertEqual(info["tape_mm"], 24)
        kinds = [o["kind"] for o in info["objects"]]
        self.assertEqual(kinds, ["barcode", "symbol", "text"])     # QR left, symbol, text
        self.assertEqual(info["objects"][1]["text"], "🔌")
        self.assertEqual(info["objects"][2]["text"], "Server\nrack")
        qr = next(o for o in lbx.load(self.p("b.lbx")).objects if isinstance(o, BarcodeObject))
        self.assertEqual((qr.symbology, qr.data), ("qr", "https://example.org"))

    def test_code128_and_fixed_length(self):
        lab = compose.build_label(12, ["Box 7"], code128="ABC-123", length_mm=80, align="center")
        self.assertAlmostEqual(lab.length / (72 / 25.4), 80, places=1)
        self.assertEqual(render.render(lab).width, round(lab.length * 180 / 72))
        bc = lab.objects[-1]
        self.assertEqual(bc.symbology, "code128")
        self.assertAlmostEqual(bc.box.x + bc.box.width + lab.margin_along, lab.length, places=2)

    def test_errors(self):
        rc, _o, err = run("new", "--tape", "12", "-o", self.p("x.lbx"))
        self.assertEqual(rc, 2)
        self.assertIn("Nothing to put", err)
        rc, _o, _e = run("new", "--tape", "18", "--text", "x", "-o", self.p("x.lbx"))
        self.assertEqual(rc, 2)
        rc, _o, err = run("new", "--tape", "12", "--emoji", "zzzqqq", "--text", "x", "-o", self.p("x.lbx"))
        self.assertEqual(rc, 2)
        rc, _o, err = run("new", "--tape", "12", "--text", "x", "--length", "3", "-o", self.p("x.lbx"))
        self.assertEqual(rc, 2)
        self.assertFalse(os.path.exists(self.p("x.lbx")))


class Templates(Base):
    def test_list_show_fill(self):
        rc, out, _e = run("template", "list", "--json")
        self.assertEqual(rc, 0)
        names = [t["name"] for t in json.loads(out)]
        self.assertIn("cable-12mm", names)
        rc, out, _e = run("template", "show", "qr-link-24mm")
        self.assertIn("--set QR=", out)
        rc, out, err = run("template", "fill", "qr-link-24mm", "--set", "Link=https://example.org/x",
                           "--set", "caption=Hello", "-o", self.p("t.lbx"), "--preview", self.p("t.png"))
        self.assertEqual(rc, 0, err)
        lab = lbx.load(self.p("t.lbx"))
        self.assertEqual(lab.tape_mm, 24)
        by = {o.box.name: o for o in lab.objects}
        self.assertEqual(by["QR"].data, "https://example.org/x")
        self.assertEqual(by["Caption"].text, "Hello")
        self.assertEqual(png(self.p("t.png")).height, 170)

    def test_unknown(self):
        self.assertEqual(run("template", "show", "nope")[0], 2)
        rc, _o, err = run("template", "fill", "cable-12mm", "--set", "Bogus=1", "-o", self.p("t.lbx"))
        self.assertEqual(rc, 2)
        self.assertIn("no field", err)


class PreviewInfo(Base):
    def setUp(self):
        super().setUp()
        lbx.save(compose.build_label(12, ["Desk left"], emoji="🔌"), self.p("l.lbx"))

    def test_preview_scale(self):
        rc, _o, err = run("preview", self.p("l.lbx"), "-o", self.p("1.png"))
        self.assertEqual(rc, 0, err)
        rc, _o, err = run("preview", self.p("l.lbx"), "-o", self.p("3.png"), "--scale", "3")
        a, b = png(self.p("1.png")), png(self.p("3.png"))
        self.assertEqual((b.width, b.height), (a.width * 3, a.height * 3))
        self.assertEqual(a.height, 84)

    def test_info_json(self):
        rc, out, _e = run("info", self.p("l.lbx"), "--json")
        self.assertEqual(rc, 0)
        info = json.loads(out)
        self.assertEqual(info["tape_mm"], 12)
        self.assertTrue(info["auto_length"])
        self.assertGreater(info["length_mm"], 20)
        self.assertEqual(info["objects"][0]["text"], "🔌 Desk left")
        rc, out, _e = run("info", self.p("l.lbx"))
        self.assertIn("12 mm tape", out)

    def test_missing_file(self):
        self.assertEqual(run("info", self.p("nope.lbx"))[0], 1)


class Print(Base):
    def setUp(self):
        super().setUp()
        lbx.save(compose.build_label(12, ["Desk left"], emoji="🔌"), self.p("l.lbx"))
        self.fake = FakePrint()
        patcher = mock.patch.object(render, "print_label", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_refuses_without_tape(self):
        rc, _o, err = run("print", self.p("l.lbx"))
        self.assertEqual(rc, 3)
        self.assertIn("Confirm the loaded tape", err)
        rc, _o, err = run("print", self.p("l.lbx"), "--dry-run")
        self.assertEqual(rc, 3)
        self.assertEqual(self.fake.calls, [])

    def test_refuses_wrong_tape(self):
        rc, _o, err = run("print", self.p("l.lbx"), "--tape", "24", "--dry-run")
        self.assertEqual(rc, 3)
        self.assertIn("does not match", err)
        self.assertEqual(self.fake.calls, [])

    def test_refuses_when_printer_reports_other_tape(self):
        with mock.patch.object(cli, "_status_fn", lambda q, d=None: fake_status(24)):
            rc, _o, err = run("print", self.p("l.lbx"), "--tape", "12")
        self.assertEqual(rc, 3)
        self.assertIn("printer reports 24 mm", err)
        self.assertEqual(self.fake.calls, [])

    def test_matching_tape_reaches_print_function(self):
        """Real-print path with a fake print function and a fake printer status (nothing printed)."""
        settings.set_value("print/default_queue", "TestQueue")
        settings.set_value("print/auto_cut", False)
        with mock.patch.object(cli, "_status_fn", lambda q, d=None: fake_status(12)):
            rc, out, err = run("print", self.p("l.lbx"), "--tape", "12", "--copies", "2")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.fake.calls), 1)
        c = self.fake.calls[0]
        self.assertEqual((c["queue"], c["copies"], c["auto_cut"], c["dry_run"]), ("TestQueue", 2, False, False))

    def test_unreadable_status_falls_back_to_confirmation(self):
        def missing():
            raise DeviceNotFound("no device")
        with mock.patch.object(cli, "_status_fn", lambda q, d=None: missing):
            rc, _o, err = run("print", self.p("l.lbx"), "--tape", "12")
        self.assertEqual(rc, 0, err)
        self.assertIn("Printer not asked", err)

    def test_dry_run(self):
        with mock.patch.object(compose, "driver_available", lambda: False):
            rc, out, err = run("print", self.p("l.lbx"), "--tape", "12", "--dry-run", "--no-cut", "--json")
        self.assertEqual(rc, 0, err)
        rep = json.loads(out)
        self.assertFalse(rep["printed"])
        self.assertEqual(rep["command"][:3], ["lp", "-d", "PT-P700"])
        self.assertIn("AutoCut=False", rep["command"])
        self.assertTrue(any(a.startswith("PageSize=Custom.34x") for a in rep["command"]))
        self.assertEqual(self.fake.calls, [])



class DryRunDriver(Base):
    @unittest.skipUnless(HAVE_DRIVER, "printer-driver-ptouch not installed")
    def test_dry_run_driver(self):
        """The real print_label with dry_run=True: driver runs offline, nothing goes to CUPS."""
        lbx.save(compose.build_label(12, ["Desk left"], emoji="🔌"), self.p("l.lbx"))
        rc, out, err = run("print", self.p("l.lbx"), "--tape", "12", "--dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn("Driver (offline): width 12 mm", out)


class SymbolsStatusConfig(Base):
    def test_symbols_search(self):
        rc, out, _e = run("symbols", "search", "plug", "--json")
        self.assertEqual(rc, 0)
        self.assertIn("🔌", [h["char"] for h in json.loads(out)])
        self.assertEqual(run("symbols", "search", "zzzqqqxx")[0], 1)

    def test_status_graceful(self):
        with mock.patch.dict(os.environ, {"ETIKETTOR_PRINTER_DEV": "/nonexistent/etikettor-lp"}), \
                mock.patch("etikettor.printerstatus.active_jobs", lambda *a, **k: []):
            rc, out, err = run("status", "--json")
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_config(self):
        self.assertEqual(run("config", "get", "mcp/allow_print")[1].strip(), "off")
        self.assertEqual(run("config", "set", "mcp/allow_print", "on")[0], 0)
        self.assertTrue(settings.get("mcp/allow_print"))
        self.assertEqual(run("config", "set", "print/default_queue", "Q2")[0], 0)
        self.assertEqual(settings.default_queue(), "Q2")
        rc, out, _e = run("config", "list", "--json")
        self.assertTrue(json.loads(out)["settings"]["mcp/allow_print"])
        self.assertEqual(run("config", "unset", "mcp/allow_print")[0], 0)
        self.assertFalse(settings.get("mcp/allow_print"))
        self.assertEqual(run("config", "get", "no/such")[0], 2)
        self.assertEqual(run("config", "set", "print/auto_cut", "maybe")[0], 1)


class Settings(Base):
    def test_round_trip(self):
        self.assertEqual(settings.all_values()["print/default_queue"], "PT-P700")
        settings.set_value("mcp/allow_print", True)
        settings.set_value("printer/device", "/dev/usb/lp7")
        settings.set_value("mcp/output_dir", str(self.tmp))
        self.assertIs(settings.get("mcp/allow_print"), True)
        self.assertEqual(settings.printer_device(), "/dev/usb/lp7")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(settings.ENV_MCP_DIR, None)
            self.assertEqual(settings.mcp_output_dir(), self.tmp)
        settings.set_value("printer/device", None)
        self.assertIsNone(settings.printer_device())

    def test_env_overrides(self):
        settings.set_value("mcp/allow_print", True)
        with mock.patch.dict(os.environ, {settings.ENV_ALLOW_PRINT: "0"}):
            self.assertFalse(settings.mcp_print_allowed()[0])
        settings.set_value("mcp/allow_print", False)
        with mock.patch.dict(os.environ, {settings.ENV_ALLOW_PRINT: "1"}):
            self.assertTrue(settings.mcp_print_allowed()[0])
        with mock.patch.dict(os.environ, {settings.ENV_MCP_DIR: str(self.tmp / "x")}):
            self.assertEqual(settings.mcp_output_dir(), self.tmp / "x")

    def test_device_setting_used_for_status(self):
        from etikettor import printerstatus as ps
        settings.set_value("printer/device", "/nonexistent/lp-from-settings")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(ps.ENV_DEVICE, None)
            with self.assertRaises(ps.DeviceNotFound) as cm:
                ps.resolve_device()
        self.assertIn("lp-from-settings", str(cm.exception))


class PreferencesDialog(Base):
    def test_constructs_and_saves(self):
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        from etikettor.settingsdialog import SettingsDialog
        dlg = SettingsDialog(None, queues=["PT-P700", "Other"])
        self.assertFalse(dlg.allow_print.isChecked())
        self.assertEqual(dlg.queue.currentText(), "PT-P700")
        self.assertIn("claude mcp add etikettor", dlg.command.toPlainText())
        dlg.allow_print.setChecked(True)
        dlg.queue.setCurrentText("Other")
        dlg.auto_cut.setChecked(False)
        dlg.device.setText("/dev/usb/lp3")
        dlg.output_dir.setText(str(self.tmp))
        dlg.accept()
        self.assertTrue(settings.get("mcp/allow_print"))
        self.assertEqual(settings.default_queue(), "Other")
        self.assertFalse(settings.auto_cut_default())
        self.assertEqual(settings.printer_device(), "/dev/usb/lp3")
        self.assertEqual(settings.get("mcp/output_dir"), str(self.tmp))
        dlg2 = SettingsDialog(None)
        self.assertTrue(dlg2.allow_print.isChecked())
        self.assertEqual(dlg2.device.text(), "/dev/usb/lp3")

    def test_editor_action(self):
        """Edit → Preferences … (Ctrl+,) opens the dialog; on OK the auto cut default is applied."""
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        from etikettor import editor

        class FakeDialog:
            def __init__(self, parent, queues=()):
                self.queues = queues

            def exec_(self):
                settings.set_value("print/auto_cut", False)
                return 1
        win = editor.MainWindow()
        try:
            self.assertEqual(win.act_preferences.shortcut().toString(), "Ctrl+,")
            win.preferences(FakeDialog)
            self.assertFalse(editor.PRINT_SETTINGS["auto_cut"])
        finally:
            editor.PRINT_SETTINGS["auto_cut"] = True
            win.close()
            win.deleteLater()


class Dispatch(unittest.TestCase):
    """`python3 -m etikettor` with a subcommand runs the CLI; other arguments keep their old meaning."""

    def _env(self):
        cfg = tempfile.mkdtemp(prefix="etikettor-cli-xdg-")
        return dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=cfg,
                    ETIKETTOR_PRINTER_DEV="/nonexistent/etikettor-lp")

    def test_subprocess_new_and_print_refused(self):
        tmp = Path(tempfile.mkdtemp(prefix="etikettor-cli-sp-"))
        env = self._env()
        r = subprocess.run([sys.executable, "-m", "etikettor", "new", "--tape", "12", "--text", "Hi",
                            "-o", str(tmp / "h.lbx")], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, str(ROOT / "etikettor.py"), "print", str(tmp / "h.lbx")],
                           capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 3, r.stderr)

    def test_is_subcommand(self):
        self.assertTrue(cli.is_subcommand(["new", "--tape", "12"]))
        self.assertFalse(cli.is_subcommand(["file.lbx"]))
        self.assertFalse(cli.is_subcommand(["--batch", "a", "b"]))
        self.assertFalse(cli.is_subcommand([]))


if __name__ == "__main__":
    unittest.main()
