"""Headless commands must not crash: QSettings needs an application object, and Qt keeps pointers into its argv
(the pip PyQt5-Qt5 5.15.19 wheels segfaulted in slim containers otherwise)."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class HeadlessCommands(unittest.TestCase):
    def test_config_list_without_display(self):
        env = {k: v for k, v in os.environ.items() if k not in ("QT_QPA_PLATFORM", "DISPLAY", "WAYLAND_DISPLAY")}
        env["PYTHONPATH"] = str(ROOT)
        for _ in range(3):
            r = subprocess.run([sys.executable, "-m", "etikettor", "config", "list"], env=env, cwd=str(ROOT),
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr[-500:])
            self.assertIn("print/default_queue", r.stdout)

    def test_core_app_keeps_argv(self):
        from etikettor import settings
        settings.ensure_core_app()
        from PyQt5.QtCore import QCoreApplication
        self.assertIsNotNone(QCoreApplication.instance())
        self.assertEqual(settings._ARGV, ["etikettor"])


if __name__ == "__main__":
    unittest.main()
