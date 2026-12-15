#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render docs/screenshot.png offscreen: the main window with a synthetic sample label.

    QT_QPA_PLATFORM=offscreen python3 tools/make_screenshot.py [samples/qr-example-24mm.lbx]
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

from etikettor import editor, i18n  # noqa: E402


def main() -> int:
    sample = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples", "qr-example-24mm.lbx")
    out = os.path.join(ROOT, "docs", "screenshot.png")
    app = QApplication.instance() or QApplication(sys.argv)
    editor.setup_language(app, os.environ.get("ETIKETTOR_LANG", "en"))
    w = editor.MainWindow(sample)
    w.resize(1400, 820)
    w.show()
    for _ in range(10):
        app.processEvents()
    w.canvas.fit_zoom()
    if len(w.label.objects) > 1:
        w.canvas.select_object(w.label.objects[1])      # show the property tabs of the text object
    w.update_preview()
    # status bar shows the full path otherwise; keep only the file name
    w.statusBar().showMessage(i18n._("Opened: {path} ({n} objects)").format(path=os.path.basename(sample), n=len(w.label.objects)))
    for _ in range(10):
        app.processEvents()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    w.grab().save(out)
    print("wrote", out)
    w.dirty = False
    w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
