"""Headless commands must not crash (PyQt5 5.15.12 from PyPI segfaulted when reading settings without a window)."""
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


if __name__ == "__main__":
    unittest.main()
