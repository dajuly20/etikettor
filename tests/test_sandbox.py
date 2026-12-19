# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for etikettor.sandbox (Flatpak helpers): font path fallbacks, readable errors for a missing lp/driver,
USB hint inside Flatpak. Nothing is printed, no real device is opened.

Start:  python3 -m unittest tests.test_sandbox
"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etikettor import i18n, printerstatus, render, sandbox  # noqa: E402
from etikettor.model import Label  # noqa: E402


class SandboxTest(unittest.TestCase):
    def setUp(self):
        i18n.set_language("en")

    def test_font_candidates(self):
        got = sandbox.font_candidates(["/usr/share/fonts/truetype/x/A.ttf", "/opt/B.ttf"])
        self.assertEqual(got, ["/usr/share/fonts/truetype/x/A.ttf",
                               "/usr/share/fonts/x/A.ttf",                 # freedesktop runtime: dejavu/
                               "/usr/share/fonts/x-fonts/A.ttf",           # freedesktop runtime: liberation-fonts/
                               "/app/share/fonts/truetype/x/A.ttf",
                               "/run/host/fonts/truetype/x/A.ttf",
                               "/opt/B.ttf"])

    def test_missing_tool_messages(self):
        self.assertIn("Flatpak", str(sandbox.missing_tool("lp", flatpak=True)))
        msg = str(sandbox.missing_tool("lp", flatpak=False))
        self.assertIn("\"lp\"", msg)
        self.assertNotIn("Flatpak", msg)

    def test_print_without_lp_gives_readable_error(self):
        lab = Label(tape_mm=12)
        with mock.patch.object(render.subprocess, "run", side_effect=FileNotFoundError("lp")), \
                mock.patch.object(sandbox, "in_flatpak", return_value=True):
            with self.assertRaises(RuntimeError) as cm:
                render.print_label(lab, queue="nonexistent-queue")
        self.assertIn("Flatpak", str(cm.exception))

    def test_device_hint_in_flatpak(self):
        env = {k: v for k, v in os.environ.items() if k != printerstatus.ENV_DEVICE}
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, env, clear=True):
            no_jobs = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "")  # noqa: E731
            with mock.patch.object(sandbox, "in_flatpak", return_value=True):
                with self.assertRaises(printerstatus.DeviceNotFound) as cm:
                    printerstatus.query_status(run=no_jobs, sysfs_root=td, dev_root=td)
            self.assertIn("--device=all", str(cm.exception))
            with mock.patch.object(sandbox, "in_flatpak", return_value=False):
                with self.assertRaises(printerstatus.DeviceNotFound) as cm:
                    printerstatus.query_status(run=no_jobs, sysfs_root=td, dev_root=td)
            self.assertNotIn("--device=all", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
