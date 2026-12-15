#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the translation template locale/etikettor.pot from all _() / N_() calls (needs GNU xgettext).

    python3 tools/i18n_extract.py            # write etikettor/locale/etikettor.pot
    python3 tools/i18n_extract.py --check    # list strings missing in each language (exit 1 if any)
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "etikettor"
POT = PKG / "locale" / "etikettor.pot"
sys.path.insert(0, str(ROOT))


def extract() -> None:
    files = sorted(str(p.relative_to(ROOT)) for p in PKG.glob("*.py"))
    subprocess.run(["xgettext", "--language=Python", "--from-code=UTF-8", "--keyword=_", "--keyword=N_",
                    "--add-comments=TRANSLATORS:", "--sort-by-file", "--package-name=Etikettor",
                    "--msgid-bugs-address=https://github.com/dajuly20/etikettor/issues",
                    "-o", str(POT), *files], cwd=ROOT, check=True)
    print(f"geschrieben: {POT.relative_to(ROOT)}")


def check() -> int:
    from etikettor.i18n import LOCALE_DIR, parse_po
    template = set(parse_po_ids(POT.read_text(encoding="utf-8")))
    missing_total = 0
    for lang in sorted(p for p in LOCALE_DIR.iterdir() if p.is_dir()):
        cat = {}
        for po in lang.glob("*.po"):
            cat.update(parse_po(po.read_text(encoding="utf-8")))
        missing = sorted(template - set(cat))
        missing_total += len(missing)
        print(f"{lang.name}: {len(template) - len(missing)}/{len(template)} übersetzt")
        for m in missing[:50]:
            print("   fehlt:", repr(m))
    return 1 if missing_total else 0


def parse_po_ids(text: str):
    import ast
    ids, cur, field = [], None, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("msgid "):
            cur, field = ast.literal_eval(line[6:]), "id"
        elif line.startswith('"') and field == "id":
            cur += ast.literal_eval(line)
        elif line.startswith("msgstr"):
            if cur:
                ids.append(cur)
            cur, field = None, None
    return ids


if __name__ == "__main__":
    if "--check" in sys.argv:
        extract()
        sys.exit(check())
    extract()
