# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for batch printing from CSV (etikettor/batch.py, batchdialog.py, command line). No display needed.
Nothing is ever printed: print paths use dry_run=True or a fake print function that refuses real printing.

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_batch
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt5.QtWidgets import QApplication  # noqa: E402

from etikettor import batch as bm  # noqa: E402
from etikettor import lbx  # noqa: E402
from etikettor.i18n import set_language  # noqa: E402
from etikettor.model import BarcodeObject, TextObject  # noqa: E402

APP = QApplication.instance() or QApplication([])
QR_TPL = ROOT / "etikettor" / "templates" / "qr-link-24mm.lbx"
CABLE_TPL = ROOT / "etikettor" / "templates" / "cable-12mm.lbx"
SAMPLE_CSV = ROOT / "samples" / "batch-qr-links.csv"
HAVE_DRIVER = bool(shutil.which("foomatic-rip")) and Path("/usr/lib/cups/driver/ptouch").exists()


def _obj(lab, name):
    return next(o for o in lab.objects if o.box.name == name)


class FakePrint:
    """Stand-in for render.print_label: records calls, refuses anything but a dry run."""

    def __init__(self):
        self.calls = []

    def __call__(self, label, queue="PT-P700", host=None, dry_run=False, copies=1, auto_cut=True, chain=False,
                 mirror=False):
        assert dry_run, "tests must never print"
        self.calls.append(dict(label=label, queue=queue, dry_run=dry_run, copies=copies, chain=chain))
        return f"dry {copies}"


class CsvParsing(unittest.TestCase):
    def test_comma(self):
        d = bm.parse_csv("Caption,QR\nA,https://example.org/a\nB,https://example.org/b\n")
        self.assertEqual(d.delimiter, ",")
        self.assertEqual(d.columns, ["Caption", "QR"])
        self.assertEqual(d.rows[1], {"Caption": "B", "QR": "https://example.org/b"})

    def test_semicolon_and_tab(self):
        d = bm.parse_csv("Caption;QR\nA, with comma;x\n")
        self.assertEqual(d.delimiter, ";")
        self.assertEqual(d.rows[0]["Caption"], "A, with comma")
        d = bm.parse_csv("Caption\tQR\nA\tx\n")
        self.assertEqual(d.delimiter, "\t")
        self.assertEqual(d.rows[0]["QR"], "x")

    def test_single_column(self):
        d = bm.parse_csv("Name\nOne\nTwo\n")
        self.assertEqual(d.columns, ["Name"])
        self.assertEqual([r["Name"] for r in d.rows], ["One", "Two"])

    def test_bom_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bom.csv"
            p.write_bytes("﻿Name;Größe\nKabel;1 m\n".encode("utf-8"))
            d = bm.read_csv(p)
            self.assertEqual(d.columns, ["Name", "Größe"])
            self.assertEqual(d.rows[0]["Größe"], "1 m")
            p.write_bytes("Name;Größe\nKabel;2 m\n".encode("cp1252"))        # Excel on Windows
            self.assertEqual(bm.read_csv(p).columns, ["Name", "Größe"])

    def test_quoted_newline_and_empty_lines(self):
        d = bm.parse_csv('Caption,QR\n"Shared\nfolder","x, y"\n\n,\nLast,z\n')
        self.assertEqual(len(d.rows), 2)
        self.assertEqual(d.rows[0], {"Caption": "Shared\nfolder", "QR": "x, y"})

    def test_short_rows_and_duplicate_columns(self):
        d = bm.parse_csv("A,B,A\n1\n")
        self.assertEqual(d.columns, ["A", "B"])
        self.assertEqual(d.rows[0], {"A": "1", "B": ""})
        self.assertTrue(d.warnings)

    def test_sample_file(self):
        d = bm.read_csv(SAMPLE_CSV)
        self.assertEqual(d.columns, ["Caption", "QR", "copies"])
        self.assertEqual(len(d.rows), 4)


class Filling(unittest.TestCase):
    def setUp(self):
        set_language("en")
        self.tpl = lbx.load(QR_TPL)

    def test_text_and_qr(self):
        b = bm.Batch(self.tpl, bm.parse_csv("caption;QR\nHello;https://example.org/x\n"))
        self.assertEqual(b.mapping.matched, {"caption": "Caption", "QR": "QR"})   # case-insensitive fallback
        lab = b.label(0)
        self.assertEqual(_obj(lab, "Caption").text, "Hello")
        self.assertEqual(_obj(lab, "QR").data, "https://example.org/x")
        self.assertIsInstance(_obj(lab, "QR"), BarcodeObject)
        self.assertEqual(_obj(self.tpl, "Caption").text, "Scan me", "template unchanged")

    def test_autolen_remeasured(self):
        tpl = lbx.load(CABLE_TPL)
        b = bm.Batch(tpl, bm.parse_csv("Name\nX\nA much longer cable name for the rack\n"))
        short, long_ = (_obj(b.label(i), "Name") for i in (0, 1))
        self.assertIsInstance(short, TextObject)
        self.assertLess(short.box.width, long_.box.width)
        imgs = b.render()
        self.assertLess(imgs[0].width, imgs[1].width)
        self.assertEqual(imgs[0].height, imgs[1].height)

    def test_unknown_columns_warn(self):
        b = bm.Batch(self.tpl, bm.parse_csv("Caption,Colour,Notes\nA,red,x\n"))
        self.assertEqual(b.mapping.unknown, ["Colour", "Notes"])
        self.assertEqual(b.mapping.unfilled, ["QR"])
        self.assertTrue(any("Colour" in w for w in b.warnings))
        self.assertEqual(_obj(b.label(0), "QR").data, "https://example.org", "unfilled object keeps its data")

    def test_no_match_warns(self):
        b = bm.Batch(self.tpl, bm.parse_csv("Foo\n1\n"))
        self.assertFalse(b.mapping.matched)
        self.assertEqual(len(b.warnings), 2)

    def test_copies_column(self):
        b = bm.Batch(self.tpl, bm.parse_csv("Caption;Copies\nA;3\nB;\nC;x\nD;999\n"))
        self.assertEqual(b.mapping.copies_column, "Copies")
        self.assertNotIn("Copies", b.mapping.unknown)
        self.assertEqual([b.copies(i) for i in range(4)], [3, 1, 1, 200])
        self.assertEqual(b.total_labels([0, 1]), 4)
        self.assertEqual(b.total_labels([0, 1], multiplier=2), 8)

    def test_print_batch_one_job_per_row(self):
        fake = FakePrint()
        b = bm.Batch(self.tpl, bm.parse_csv("Caption,copies\nA,2\nB,1\nC,1\n"))
        out = bm.print_batch(b, [0, 2], dry_run=True, copies=2, chain=True, print_fn=fake)
        self.assertEqual(len(out), 2)
        self.assertEqual([c["copies"] for c in fake.calls], [4, 2])
        self.assertEqual([_obj(c["label"], "Caption").text for c in fake.calls], ["A", "C"])
        self.assertTrue(all(c["chain"] and c["dry_run"] for c in fake.calls))

    @unittest.skipUnless(HAVE_DRIVER, "printer-driver-ptouch / foomatic-rip not installed")
    def test_real_dry_run(self):
        b = bm.Batch(self.tpl, bm.read_csv(SAMPLE_CSV))
        out = bm.print_batch(b, [0, 1], dry_run=True)          # driver offline, nothing is printed
        self.assertEqual(len(out), 2)
        self.assertIn("width 24 mm", out[0])
        self.assertIn("Kopien 2", out[1])

    def test_safe_filename(self):
        self.assertEqual(bm.safe_filename("Shared\nfolder/../x"), "Shared_folder_.._x")
        self.assertEqual(bm.safe_filename("  "), "label")


class CommandLine(unittest.TestCase):
    def setUp(self):
        set_language("en")

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        rc = bm.main(list(args), out=out, err=err)
        return rc, out.getvalue(), err.getvalue()

    def test_preview_pngs(self):
        with tempfile.TemporaryDirectory() as td:
            rc, out, err = self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV), "--preview", td)
            self.assertEqual(rc, 0, err)
            names = sorted(p.name for p in Path(td).iterdir())
            self.assertEqual(names, ["001-Wiki.png", "002-Issue_tracker.png", "003-Printer_manual.png",
                                     "004-Shared_folder.png"])
            from PIL import Image
            with Image.open(Path(td) / "001-Wiki.png") as im:
                self.assertEqual(im.height, 170)              # 24 mm tape at 180 dpi

    def test_subprocess_preview_and_help(self):
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ, ETIKETTOR_LANG="en")
            r = subprocess.run([sys.executable, "-m", "etikettor", "--batch", str(QR_TPL), str(SAMPLE_CSV),
                                "--preview", td], cwd=ROOT, capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(list(Path(td).glob("*.png"))), 4)
            r = subprocess.run([sys.executable, "etikettor.py", "--help"], cwd=ROOT, capture_output=True,
                               text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("--batch", r.stdout)
            self.assertIn("--tape", r.stdout)

    def test_print_requires_tape(self):
        fake = FakePrint()
        orig = bm.print_batch
        bm.print_batch = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not print"))
        try:
            rc, _o, err = self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV), "--print")
            self.assertEqual(rc, 2)
            self.assertIn("--tape 24", err)
            rc, _o, err = self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV), "--print", "--tape", "12")
            self.assertEqual(rc, 2)
            self.assertIn("does not match", err)
            rc, _o, err = self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV), "--print", "--dry-run",
                                        "--tape", "12")
            self.assertEqual(rc, 2)
        finally:
            bm.print_batch = orig
        self.assertFalse(fake.calls)

    def test_print_dry_run_path(self):
        calls = []
        orig = bm.print_batch

        def fake_batch(batch, rows=None, **kw):
            calls.append(kw)
            assert kw["dry_run"], "tests must never print"
            return orig(batch, rows, print_fn=FakePrint(), **kw)
        bm.print_batch = fake_batch
        try:
            rc, out, err = self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV), "--print", "--dry-run",
                                         "--queue", "TEST-Q", "--chain")
        finally:
            bm.print_batch = orig
        self.assertEqual(rc, 0, err)
        self.assertEqual(calls[0]["queue"], "TEST-Q")
        self.assertTrue(calls[0]["chain"])
        self.assertIn("Dry run (nothing printed): 5 label(s)", out)

    def test_usage_errors(self):
        self.assertEqual(self.run_main("--batch", str(QR_TPL), str(SAMPLE_CSV))[0], 2)
        rc, _o, err = self.run_main("--batch", str(QR_TPL), "/nonexistent.csv", "--preview", "/tmp/x")
        self.assertEqual(rc, 1)
        self.assertTrue(bm.wants_cli(["--batch", "a", "b"]))
        self.assertFalse(bm.wants_cli(["file.lbx"]))


class Dialog(unittest.TestCase):
    def setUp(self):
        set_language("en")
        self.tpl = lbx.load(QR_TPL)

    def test_dialog_rows_and_print_dialog(self):
        from etikettor.batchdialog import BatchDialog
        fake = FakePrint()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "data.csv"
            p.write_text("Caption;QR;copies;Owner\nA;https://example.org/a;2;x\nB;https://example.org/b;1;y\n"
                         "C;https://example.org/c;1;z\n", encoding="utf-8")
            dlg = BatchDialog(self.tpl, csv_path=str(p), print_fn=fake)
        self.assertEqual(dlg.row_count(), 3)
        self.assertEqual(dlg.selected_rows(), [0, 1, 2])
        self.assertIn("Owner", dlg.mapping_label.text())                   # unknown column warned
        self.assertIsNotNone(dlg.preview.pixmap())
        self.assertFalse(dlg.preview.pixmap().isNull())
        dlg.set_all_checked(False)
        self.assertEqual(dlg.selected_rows(), [])
        self.assertFalse(dlg.btn_print.isEnabled())
        self.assertIsNone(dlg.make_print_dialog())
        dlg.btn_all.click()
        dlg.set_row_checked(1, False)
        self.assertEqual(dlg.selected_rows(), [0, 2])
        self.assertTrue(dlg.btn_print.isEnabled())
        self.assertIn("3 label(s)", dlg.count_label.text())
        dlg.table.setCurrentCell(2, 1)
        self.assertFalse(dlg.preview.pixmap().isNull())

        pd = dlg.make_print_dialog()
        self.assertFalse(pd.confirm.isChecked(), "tape confirmation must never be pre-ticked")
        self.assertFalse(pd.btn_print.isEnabled())
        self.assertEqual(pd.do_print(), "", "no print without tape confirmation")
        self.assertFalse(fake.calls)
        self.assertIn("Rows: 2", pd.count_label.text())
        pd.copies.setValue(2)
        self.assertIn("<b>6</b>", pd.count_label.text())
        txt = pd.dry_run()
        self.assertTrue(txt.startswith("Dry run (nothing printed): "), txt)
        self.assertEqual([c["copies"] for c in fake.calls], [4, 2])
        self.assertEqual([_obj(c["label"], "Caption").text for c in fake.calls], ["A", "C"])
        self.assertTrue(all(c["dry_run"] for c in fake.calls))
        img = pd.render.render(pd.label)
        single = [im.width for im in dlg.batch.render([0, 2])]
        self.assertGreater(img.width, sum(single))                         # both labels + cut gap

    def test_dialog_bad_file(self):
        from etikettor.batchdialog import BatchDialog
        dlg = BatchDialog(self.tpl)
        self.assertFalse(dlg.load_csv("/nonexistent/data.csv"))
        self.assertIn("Error", dlg.mapping_label.text())
        self.assertEqual(dlg.row_count(), 0)

    def test_editor_menu_hook(self):
        from etikettor.editor import MainWindow
        w = MainWindow(str(QR_TPL))
        try:
            titles = [a.menu().title() for a in w.menuBar().actions()
                      if a.menu() is not None and w.act_batch in a.menu().actions()]
            self.assertEqual(titles, ["&File", "&Database"])
        finally:
            w.dirty = False
            w.close()

    def test_german_strings(self):
        set_language("de")
        try:
            from etikettor.i18n import _
            self.assertEqual(_("Batch print from CSV …"), "Seriendruck aus CSV …")
            self.assertNotEqual(_("Print selected …"), "Print selected …")
        finally:
            set_language("en")


if __name__ == "__main__":
    unittest.main()
