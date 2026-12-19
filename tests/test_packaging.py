# SPDX-License-Identifier: GPL-3.0-or-later
"""Packaging: data files reachable through importlib.resources, pyproject metadata, --install-desktop.

    python3 -m unittest tests.test_packaging      (no display, writes only to a temporary folder)
"""
import contextlib
import fnmatch
import importlib.resources
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import etikettor  # noqa: E402
from etikettor import desktop, resources  # noqa: E402
from etikettor.batch import wants_cli  # noqa: E402

try:
    import tomllib
except ImportError:          # Python 3.10
    tomllib = None


def pyproject() -> dict:
    with open(ROOT / "pyproject.toml", "rb") as f:
        return tomllib.load(f)


class PackageData(unittest.TestCase):
    def setUp(self):
        self.pkg = importlib.resources.files("etikettor")

    def test_fonts(self):
        self.assertTrue((self.pkg / "fonts" / "NotoEmoji-Regular.ttf").is_file())
        self.assertTrue((self.pkg / "fonts" / "OFL.txt").is_file())

    def test_templates(self):
        index = json.loads((self.pkg / "templates" / "index.json").read_text(encoding="utf-8"))
        files = [t["file"] for t in (index.get("templates", index) if isinstance(index, dict) else index)]
        self.assertTrue(files)
        for name in files:
            self.assertTrue((self.pkg / "templates" / name).is_file(), name)

    def test_locale(self):
        de = self.pkg / "locale" / "de"
        names = [p.name for p in de.iterdir()]
        self.assertIn("packaging.po", names)
        self.assertIn("editor.po", names)

    def test_assets_and_samples(self):
        a = resources.assets_dir()
        for name in ["etikettor.svg", "etikettor.desktop", "x-ptouch-lbx.xml",
                     *(f"etikettor-{s}.png" for s in desktop.SIZES)]:
            self.assertTrue((a / name).is_file(), name)
        self.assertTrue(any(resources.samples_dir().glob("*.lbx")))

    @unittest.skipIf(tomllib is None, "tomllib needs Python 3.11")
    def test_package_data_globs_cover_runtime_files(self):
        """Every file the program reads at runtime matches a package-data pattern, so it lands in the wheel."""
        cfg = pyproject()["tool"]["setuptools"]
        data = cfg["package-data"]
        dirs = {"etikettor": ROOT / "etikettor", **{k: ROOT / v for k, v in cfg["package-dir"].items()}}
        runtime = {"etikettor": [*(ROOT / "etikettor" / "fonts").iterdir(),
                                 *(ROOT / "etikettor" / "templates").glob("*.lbx"),
                                 ROOT / "etikettor" / "templates" / "index.json",
                                 *(ROOT / "etikettor" / "locale").glob("*/*.po")],
                   "etikettor._assets": [p for p in (ROOT / "assets").iterdir()
                                         if p.is_file() and p.suffix in (".png", ".svg", ".desktop", ".xml")],
                   "etikettor._samples": [*(ROOT / "samples").glob("*.lbx"), *(ROOT / "samples").glob("*.csv")]}
        for pkg, files in runtime.items():
            self.assertIn(pkg, cfg["packages"])
            for f in files:
                rel = f.relative_to(dirs[pkg]).as_posix()
                self.assertTrue(any(fnmatch.fnmatch(rel, pat) for pat in data[pkg]), f"{pkg}: {rel}")


class Metadata(unittest.TestCase):
    def test_version_format(self):
        self.assertRegex(etikettor.__version__, r"^\d+\.\d+\.\d+([ab]|rc)?\d*$")

    @unittest.skipIf(tomllib is None, "tomllib needs Python 3.11")
    def test_dynamic_version_points_to_package(self):
        p = pyproject()
        self.assertIn("version", p["project"]["dynamic"])
        attr = p["tool"]["setuptools"]["dynamic"]["version"]["attr"]
        module, _, name = attr.rpartition(".")
        self.assertEqual(module, "etikettor.__init__")
        src = (ROOT / "etikettor" / "__init__.py").read_text(encoding="utf-8")
        m = re.search(rf'^{name}\s*=\s*"([^"]+)"', src, re.M)
        self.assertEqual(m.group(1), etikettor.__version__)

    @unittest.skipIf(tomllib is None, "tomllib needs Python 3.11")
    def test_entry_points(self):
        p = pyproject()["project"]
        self.assertEqual(p["gui-scripts"]["etikettor"], "etikettor.__main__:main")
        self.assertEqual(p["scripts"]["etikettor-printerstatus"], "etikettor.printerstatus:main")
        from etikettor.__main__ import main
        from etikettor.printerstatus import main as status_main
        self.assertTrue(callable(main) and callable(status_main))

    def test_changelog_mentions_version(self):
        self.assertIn(f"## {etikettor.__version__}", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_main_help_without_window(self):
        from etikettor.__main__ import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("--install-desktop", out.getvalue())


class InstallDesktop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_wants_cli(self):
        self.assertTrue(wants_cli(["--install-desktop"]))
        self.assertTrue(wants_cli(["--uninstall-desktop"]))
        self.assertFalse(wants_cli(["label.lbx"]))

    def test_desktop_entry(self):
        tpl = "[Desktop Entry]\nExec=python3 @ETIKETTOR_DIR@/etikettor.py %f\nPath=@ETIKETTOR_DIR@\nIcon=etikettor\n"
        out = desktop.desktop_entry(tpl, "/home/u/.local/bin/etikettor")
        self.assertIn("Exec=/home/u/.local/bin/etikettor %f\n", out)
        self.assertNotIn("Path=", out)
        self.assertNotIn("@ETIKETTOR_DIR@", out)
        self.assertEqual(desktop._quote("/a b/etikettor"), '"/a b/etikettor"')

    def test_install_and_uninstall(self):
        msgs = []
        self.assertEqual(desktop.install(self.data, say=msgs.append, refresh=False), 0)
        files = desktop.target_files(self.data)
        for role, path in files.items():
            self.assertTrue(path.is_file(), role)
        entry = files["desktop"].read_text(encoding="utf-8")
        self.assertRegex(entry, r"(?m)^Exec=.+ %f$")
        self.assertNotIn("@ETIKETTOR_DIR@", entry)
        self.assertIn("MimeType=application/x-ptouch-lbx;", entry)
        self.assertEqual(desktop.install(self.data, say=msgs.append, refresh=False), 0)   # idempotent
        self.assertEqual(desktop.uninstall(self.data, say=msgs.append, refresh=False), 0)
        self.assertFalse(any(p.exists() for p in files.values()))
        self.assertTrue(msgs)


if __name__ == "__main__":
    unittest.main()
