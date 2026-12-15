# SPDX-License-Identifier: GPL-3.0-or-later
"""Translation catalogues: every source string translated, no contradicting duplicates, parser basics."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from etikettor import i18n  # noqa: E402


class I18nTest(unittest.TestCase):
    def test_parse_po(self):
        cat = i18n.parse_po('msgid "Print"\nmsgstr "Drucken"\n\nmsgid ""\n"A "\n"b"\nmsgstr "C"\n"d"\n\n'
                            '#, fuzzy\nmsgid "X"\nmsgstr "Y"\n')
        self.assertEqual(cat, {"Print": "Drucken", "A b": "Cd"})

    def test_no_conflicting_duplicates(self):
        for lang in i18n.LOCALE_DIR.iterdir():
            if not lang.is_dir():
                continue
            seen = {}
            for po in sorted(lang.glob("*.po")):
                for k, v in i18n.parse_po(po.read_text(encoding="utf-8")).items():
                    if k in seen:
                        self.assertEqual(seen[k][0], v, f"{lang.name}: {k!r} in {seen[k][1]} und {po.name}")
                    seen.setdefault(k, (v, po.name))

    def test_catalogues_complete(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "i18n_extract.py"), "--check"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_switch(self):
        i18n.set_language("de")
        self.assertEqual(i18n._("Print"), "Drucken")
        i18n.set_language("en")
        self.assertEqual(i18n._("Print"), "Print")
        self.assertIn("de", i18n.available_languages())


if __name__ == "__main__":
    unittest.main()
