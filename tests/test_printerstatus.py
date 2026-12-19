# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for etikettor.printerstatus with synthetic status replies, a fake sysfs tree and a fake lpstat.
Never touches a real printer.

Start:  python3 -m unittest tests.test_printerstatus
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QSettings  # noqa: E402

from etikettor import i18n, printerstatus as ps  # noqa: E402

# settings (printer/device) from a temp folder, not from ~/.config
_SETTINGS_DIR = tempfile.mkdtemp(prefix="etikettor-ps-settings-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS_DIR)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SETTINGS_DIR)
from etikettor.printerstatus import build_status, parse_status  # noqa: E402

PT_ID = "MFG:Brother;CMD:PT-CBP;MDL:PT-P700;CLS:PRINTER;CID:Brother PT-P700;"


class FakeRun:
    """Stand-in for subprocess.run: answers lpstat -o with prepared jobs per queue."""

    def __init__(self, jobs=None, known=("PT-P700",)):
        self.jobs = jobs or {}
        self.known = set(known)
        self.calls = []

    def __call__(self, cmd, **_kw):
        self.calls.append(cmd)
        assert cmd[:2] == ["lpstat", "-o"], cmd
        if len(cmd) == 3:
            q = cmd[2]
            if q not in self.known:
                return subprocess.CompletedProcess(cmd, 1, "", "lpstat: Invalid destination name\n")
            return subprocess.CompletedProcess(cmd, 0, "".join(self.jobs.get(q, [])), "")
        return subprocess.CompletedProcess(cmd, 0, "".join(j for js in self.jobs.values() for j in js), "")


class ParseTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("en")

    def test_12mm(self):
        st = parse_status(build_status(width=12))
        self.assertEqual(st.model, "PT-P700")
        self.assertEqual(st.media_width_mm, 12)
        self.assertEqual(st.tape_mm, 12)
        self.assertEqual(st.media_type, "laminated")
        self.assertTrue(st.ok)
        self.assertEqual(st.errors, [])
        self.assertEqual(st.status_type, "reply")
        self.assertEqual(st.phase, "editing")
        self.assertEqual(st.tape_colour, "white")
        self.assertEqual(st.text_colour, "black")
        self.assertEqual(st.summary(), "PT-P700: 12 mm tape loaded")

    def test_24mm_non_laminated(self):
        st = parse_status(build_status(width=24, media=0x03, tape_colour=0x06))
        self.assertEqual(st.tape_mm, 24)
        self.assertEqual(st.media_type, "non_laminated")
        self.assertEqual(st.tape_colour, "yellow")
        self.assertIn("24 mm", st.summary())

    def test_no_media(self):
        st = parse_status(build_status(width=0, media=0x00, error1=0x01, status_type=0x02))
        self.assertFalse(st.has_media)
        self.assertIsNone(st.tape_mm)
        self.assertIn("no_media", st.errors)
        self.assertEqual(st.status_type, "error")
        self.assertEqual(st.summary(), "PT-P700: no tape loaded")

    def test_cover_open(self):
        st = parse_status(build_status(width=12, error2=0x10, status_type=0x02))
        self.assertEqual(st.errors, ["cover_open"])
        self.assertFalse(st.ok)
        self.assertIn("cover open", st.summary())

    def test_wrong_type(self):
        st = parse_status(build_status(width=12, media=0xFF, error2=0x01))
        self.assertEqual(st.media_type, "incompatible")
        self.assertIsNone(st.tape_mm)
        self.assertIn("wrong_media", st.errors)

    def test_other_errors_and_model(self):
        st = parse_status(build_status(model=0x68, error1=0x04, error2=0x20, phase=1))
        self.assertEqual(st.model, "PT-P750W")
        self.assertEqual(st.errors, ["cutter_jam", "overheating"])
        self.assertEqual(st.phase, "printing")
        self.assertIn("0x7A", parse_status(build_status(model=0x7A)).model)

    def test_phase_number_and_notification(self):
        raw = bytearray(build_status())
        raw[20], raw[21], raw[22] = 0x00, 0x14, 0x01
        st = parse_status(bytes(raw) + b"extra ignored")
        self.assertEqual(st.phase_number, 0x14)
        self.assertEqual(st.notification, "cover_open")
        self.assertEqual(len(st.raw), 32)

    def test_bad_replies(self):
        with self.assertRaises(ps.BadStatus):
            parse_status(b"\x80\x20B")
        with self.assertRaises(ps.BadStatus):
            parse_status(b"\x00" * 32)

    def test_german_summary(self):
        try:
            i18n.set_language("de")
            st = parse_status(build_status(width=12))
            self.assertEqual(st.summary(), "PT-P700: 12-mm-Band eingelegt")
        finally:
            i18n.set_language("en")


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sys = Path(self.tmp.name) / "sys"
        self.dev = Path(self.tmp.name) / "dev"
        self.dev.mkdir()
        os.environ.pop(ps.ENV_DEVICE, None)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop(ps.ENV_DEVICE, None)

    def add(self, name, did):
        d = self.sys / name / "device"
        d.mkdir(parents=True)
        if did is not None:
            (d / "ieee1284_id").write_text(did + "\n")
        (self.dev / name).write_bytes(b"")

    def test_finds_ptouch_only(self):
        self.add("lp0", "MFG:HP;MDL:LaserJet 1020;CLS:PRINTER;")
        self.add("lp1", PT_ID)
        self.add("lp2", None)                    # no ID available
        found = ps.find_devices(str(self.sys), str(self.dev), use_ioctl=False)
        self.assertEqual(found, [(str(self.dev / "lp1"), PT_ID)])
        self.assertEqual(ps.resolve_device(None, str(self.sys), str(self.dev), use_ioctl=False),
                         str(self.dev / "lp1"))

    def test_not_found(self):
        self.add("lp0", "MFG:HP;MDL:LaserJet;")
        with self.assertRaises(ps.DeviceNotFound):
            ps.resolve_device(None, str(self.sys), str(self.dev), use_ioctl=False)
        with self.assertRaises(ps.DeviceNotFound):
            ps.resolve_device(None, str(self.sys / "missing"), str(self.dev), use_ioctl=False)

    def test_explicit_and_env(self):
        p = self.dev / "custom"
        p.write_bytes(b"")
        self.assertEqual(ps.resolve_device(str(p), str(self.sys), str(self.dev)), str(p))
        os.environ[ps.ENV_DEVICE] = str(p)
        self.assertEqual(ps.resolve_device(None, str(self.sys), str(self.dev)), str(p))
        with self.assertRaises(ps.DeviceNotFound):
            ps.resolve_device(str(self.dev / "nope"))

    def test_device_id_parsing(self):
        self.assertTrue(ps.is_ptouch(PT_ID))
        self.assertTrue(ps.is_ptouch("MANUFACTURER:Brother;MODEL:PT-E550W;"))
        self.assertFalse(ps.is_ptouch("MFG:Brother;MDL:QL-820NWB;"))
        self.assertEqual(ps.parse_device_id(PT_ID)["MDL"], "PT-P700")

    def test_ioctl_number(self):
        # LPIOC_GET_DEVICE_ID(1024) as defined by the Linux usblp driver: _IOC(_IOC_READ, 'P', 1, 1024)
        self.assertEqual(ps._ioc_read("P", 1, 1024), 0x84005001)


class CupsGuardTests(unittest.TestCase):
    def test_refuses_while_job_active(self):
        run = FakeRun({"PT-P700": ["PT-P700-42 julian 1024 Fri 19 Dec 2026 10:00:00\n"]})
        with self.assertRaises(ps.PrinterBusy) as cm:
            ps.query_status(dev="/nonexistent/should-not-be-opened", queue="PT-P700", run=run)
        self.assertIn("PT-P700-42", str(cm.exception))
        self.assertEqual(run.calls, [["lpstat", "-o", "PT-P700"]])

    def test_idle_queue_goes_on_to_device(self):
        run = FakeRun({"Other": ["Other-1 x 1 now\n"]})
        with self.assertRaises(ps.DeviceNotFound):        # passed the guard, then no device
            ps.query_status(dev="/nonexistent/lp9", queue="PT-P700", run=run)

    def test_unknown_queue_checks_all_jobs(self):
        run = FakeRun({"PT-P700": ["PT-P700-7 x 1 now\n"]})
        with self.assertRaises(ps.PrinterBusy):
            ps.ensure_idle("Renamed", run=run)
        self.assertEqual(run.calls[-1], ["lpstat", "-o"])

    def test_no_cups(self):
        def run(cmd, **_kw):
            raise FileNotFoundError(cmd[0])
        self.assertEqual(ps.active_jobs("PT-P700", run=run), [])


class FakeDeviceTests(unittest.TestCase):
    """query_status against a socket pair standing in for /dev/usb/lp0 (no hardware)."""

    def setUp(self):
        import socket
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "lp0")
        Path(self.path).write_bytes(b"")
        self.ours, self.printer = socket.socketpair()
        self.addCleanup(self.printer.close)
        self._orig_open = ps._open
        ps._open = lambda path: os.dup(self.ours.fileno())
        self.addCleanup(lambda: setattr(ps, "_open", self._orig_open))
        self.addCleanup(self.ours.close)

    def test_query_over_fake_device(self):
        import threading
        received = bytearray()

        def printer():
            while len(received) < len(ps.QUERY):
                received.extend(self.printer.recv(256))
            self.printer.sendall(build_status(width=24)[:10])     # reply may come in pieces
            self.printer.sendall(build_status(width=24)[10:])

        t = threading.Thread(target=printer, daemon=True)
        t.start()
        st = ps.query_status(dev=self.path, queue="PT-P700", run=FakeRun(), timeout=3)
        t.join(2)
        self.assertEqual(bytes(received), b"\x00" * 100 + b"\x1b@" + b"\x1biS")
        self.assertEqual(st.tape_mm, 24)
        self.assertEqual(st.device, self.path)

    def test_timeout(self):
        with self.assertRaises(ps.StatusTimeout):
            ps.query_status(dev=self.path, queue="PT-P700", run=FakeRun(), timeout=0.3)


class OpenErrorTests(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, "root ignores file permissions")
    def test_permission_denied(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "lp0")
            Path(p).write_bytes(b"")
            os.chmod(p, 0)
            with self.assertRaises(ps.PermissionDenied) as cm:
                ps.query_status(dev=p, queue="PT-P700", run=FakeRun())
            self.assertIn("lp", ps.PermissionDenied.hint)
            self.assertIn(p, str(cm.exception))


class QtWiringTests(unittest.TestCase):
    """Print dialog and the "Check tape" hook with fake status results (offscreen, never prints)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PyQt5.QtWidgets import QApplication
        except ImportError:                       # pragma: no cover
            raise unittest.SkipTest("PyQt5 missing")
        i18n.set_language("en")
        cls.app = QApplication.instance() or QApplication([])

    def _dialog(self, tape=12, status=None, query=None):
        from etikettor import printdialog
        from etikettor.model import Label

        class FakeRender:
            calls = []

            @staticmethod
            def render(label):
                from PIL import Image
                return Image.new("1", (100, 40), 1)

            def print_label(self, label, **kw):
                self.calls.append(kw)
                return "fake"
        fake = FakeRender()
        return printdialog.PrintDialog(Label(tape_mm=tape), render_module=fake, printer_status=status,
                                       query_status=query), fake

    def test_no_status_behaves_as_before(self):
        dlg, _f = self._dialog()
        self.assertTrue(dlg.printer_note.isHidden())
        self.assertTrue(dlg.btn_ask.isHidden())
        self.assertFalse(dlg.confirm.isChecked())
        dlg.confirm.setChecked(True)
        self.assertTrue(dlg.btn_print.isEnabled())

    def test_matching_tape_shows_note_but_never_ticks(self):
        dlg, _f = self._dialog(12, parse_status(build_status(width=12)))
        self.assertFalse(dlg.printer_note.isHidden())
        self.assertEqual(dlg.printer_note.text(), "Printer reports 12 mm")
        self.assertFalse(dlg.confirm.isChecked(), "confirmation must never be pre-ticked")
        self.assertFalse(dlg.btn_print.isEnabled())
        dlg.confirm.setChecked(True)
        self.assertTrue(dlg.btn_print.isEnabled())

    def test_mismatch_blocks_print(self):
        dlg, fake = self._dialog(12, parse_status(build_status(width=24)))
        self.assertIn("24 mm", dlg.printer_note.text())
        dlg.confirm.setChecked(True)
        self.assertFalse(dlg.btn_print.isEnabled())
        self.assertEqual(dlg.do_print(), "")
        self.assertEqual(fake.calls, [])

    def test_ask_again_clears_mismatch_and_errors_keep_it(self):
        answers = [ps.PrinterBusy("A print job is active"), parse_status(build_status(width=12))]

        def query():
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        dlg, _f = self._dialog(12, parse_status(build_status(width=24)), query)
        self.assertFalse(dlg.btn_ask.isHidden())
        dlg.ask_printer()
        self.assertIn("A print job is active", dlg.printer_note.text())
        dlg.confirm.setChecked(True)
        self.assertFalse(dlg.btn_print.isEnabled(), "a failed re-query keeps the mismatch warning")
        dlg.ask_printer()
        self.assertTrue(dlg.btn_print.isEnabled())
        self.assertEqual(dlg.printer_note.text(), "Printer reports 12 mm")

    def test_check_tape_button(self):
        from PyQt5.QtWidgets import QMessageBox
        from etikettor import editor
        w = editor.MainWindow()
        self.addCleanup(w.close)
        panel = w.etikett
        asked = []
        orig_q, orig_i, orig_w = QMessageBox.question, QMessageBox.information, QMessageBox.warning
        QMessageBox.question = staticmethod(lambda *a, **k: asked.append(("q", a[2])) or QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: asked.append(("i", a[2])))
        QMessageBox.warning = staticmethod(lambda *a, **k: asked.append(("w", a[2])))
        try:
            # 1) printer reports 12 mm -> status bar, question, confirmed by the user
            panel.status_query = lambda **kw: parse_status(build_status(width=12))
            panel.check_medium()
            self._wait(lambda: asked)
            self.assertEqual(w.statusBar().currentMessage(), "PT-P700: 12 mm tape loaded")
            self.assertEqual(asked[-1][0], "q")
            self.assertIn("reports 12 mm", asked[-1][1])
            self.assertTrue(panel.tape_confirmed)
            # print dialog shows it, checkbox still unticked
            dlg = w.make_print_dialog()
            self.assertEqual(dlg.printer_note.text(), "Printer reports 12 mm")
            self.assertFalse(dlg.confirm.isChecked())
            dlg.close()
            # 2) permission denied -> one-time hint, then the plain question as before
            asked.clear()

            def denied(**kw):
                raise ps.PermissionDenied("No permission to open /dev/usb/lp0.")
            panel.status_query = denied
            panel.printer_status = None
            panel.check_medium()
            self._wait(lambda: len(asked) >= 2)
            self.assertEqual([a[0] for a in asked], ["i", "q"])
            self.assertIn("lp", asked[0][1])
            self.assertIn("No permission", w.statusBar().currentMessage())
            asked.clear()
            panel.check_medium()
            self._wait(lambda: asked)
            self.assertEqual([a[0] for a in asked], ["q"], "hint only once")
            # 3) wrong tape -> warning, not confirmed
            asked.clear()
            panel.status_query = lambda **kw: parse_status(build_status(width=24))
            panel.check_medium()
            self._wait(lambda: asked)
            self.assertEqual(asked[-1][0], "w")
            self.assertFalse(panel.tape_confirmed)
        finally:
            QMessageBox.question, QMessageBox.information, QMessageBox.warning = orig_q, orig_i, orig_w

    def _wait(self, cond, timeout=3.0):
        import time
        end = time.monotonic() + timeout
        while not cond() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()
        self.assertTrue(cond(), "timeout waiting for the status worker")


if __name__ == "__main__":
    unittest.main()
