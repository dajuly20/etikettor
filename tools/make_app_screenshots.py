#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the extra screenshots for the AppStream metainfo offscreen (English UI, synthetic data only):

    docs/screenshots-app/template-dialog.png   File → New from template …
    docs/screenshots-app/batch-dialog.png      File → Batch print from CSV … (samples/batch-qr-links.csv)

    QT_QPA_PLATFORM=offscreen python3 tools/make_app_screenshots.py
The main window screenshot is docs/screenshot.png (tools/make_screenshot.py).
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PyQt5.QtCore import QSettings  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

_cfg = tempfile.mkdtemp(prefix="etikettor-shot-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _cfg)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _cfg)
os.environ["ETIKETTOR_TEMPLATE_DIR"] = "~/.local/share/etikettor/templates"   # shown literally, no local path

from etikettor import editor, lbx  # noqa: E402

OUT = os.path.join(ROOT, "docs", "screenshots-app")


def _settle(app, w):
    w.show()
    for _ in range(20):
        app.processEvents()


def _save(w, name):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    w.grab().save(path)
    print("wrote", path)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    editor.setup_language(app, os.environ.get("ETIKETTOR_LANG", "en"))
    from etikettor import batchdialog, templatedialog

    dlg = templatedialog.TemplateDialog(templates=templatedialog.builtin_templates())
    dlg.resize(1000, 620)
    rows = [i for i, t in enumerate(dlg.templates) if "qr" in str(t.path).lower()]
    dlg.list.setCurrentRow(rows[0] if rows else 0)
    _settle(app, dlg)
    _save(dlg, "template-dialog.png")
    dlg.close()

    tpl = lbx.load(os.path.join(ROOT, "etikettor", "templates", "qr-link-24mm.lbx"))
    bd = batchdialog.BatchDialog(tpl, csv_path=os.path.join(ROOT, "samples", "batch-qr-links.csv"),
                                 print_fn=lambda *a, **k: "")
    bd.resize(1000, 640)
    _settle(app, bd)
    bd.path_edit.setText(os.path.join("samples", "batch-qr-links.csv"))   # no absolute local path in the shot
    _settle(app, bd)
    _save(bd, "batch-dialog.png")
    bd.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
