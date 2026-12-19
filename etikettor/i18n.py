# SPDX-License-Identifier: GPL-3.0-or-later
"""Translations for Etikettor.

Source strings in the code are English and wrapped with ``_()``::

    from .i18n import _, N_
    button = QPushButton(_("Print"))
    label.setText(_("{n} objects").format(n=3))      # placeholders: str.format, never f-strings inside _()

Translations live in ``etikettor/locale/<lang>/*.po`` (plain gettext .po files, read at runtime, no compile step).
All .po files of one language are merged, so every module may keep its own file (e.g. ``de/editor.po``).
Add a language: copy ``locale/etikettor.pot`` to ``locale/<lang>/etikettor.po`` and fill in the ``msgstr`` lines.
Update the template after code changes: ``python3 tools/i18n_extract.py``.

Language choice (first match wins): ``ETIKETTOR_LANG`` environment variable, the setting saved from the
Language menu (QSettings key ``ui/language``), the system locale (``LANGUAGE``/``LC_ALL``/``LC_MESSAGES``/``LANG``),
then English.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path

LOCALE_DIR = Path(__file__).with_name("locale")
SOURCE_LANGUAGE = "en"

# Native names for the language menu; languages without a folder in locale/ are not offered.
LANGUAGE_NAMES = {"en": "English", "de": "Deutsch", "fr": "Français", "es": "Español", "it": "Italiano",
                  "nl": "Nederlands", "pl": "Polski", "pt": "Português", "cs": "Čeština", "sv": "Svenska"}

_catalog: dict[str, str] = {}
_current = SOURCE_LANGUAGE


def _unquote(s: str) -> str:
    return ast.literal_eval(s) if s else ""


def parse_po(text: str) -> dict[str, str]:
    """Minimal .po parser: msgid/msgstr with continuation lines, msgctxt ignored, fuzzy entries skipped."""
    out: dict[str, str] = {}
    msgid = msgstr = None
    fuzzy = False
    field = None

    def flush():
        if msgid and msgstr and not fuzzy:
            out[msgid] = msgstr

    for raw in text.splitlines() + [""]:
        line = raw.strip()
        if not line:
            flush()
            msgid = msgstr = None
            fuzzy = False
            field = None
        elif line.startswith("#,") and "fuzzy" in line:
            fuzzy = True
        elif line.startswith("#"):
            continue
        elif line.startswith("msgctxt "):
            field = None
        elif line.startswith("msgid "):
            if msgid is not None:          # entry without blank line between
                flush()
                msgstr = None
                fuzzy = False
            msgid, field = _unquote(line[6:]), "id"
        elif line.startswith("msgstr "):
            msgstr, field = _unquote(line[7:]), "str"
        elif line.startswith('"'):
            if field == "id":
                msgid += _unquote(line)
            elif field == "str":
                msgstr += _unquote(line)
    return out


def available_languages() -> list[str]:
    langs = {SOURCE_LANGUAGE}
    if LOCALE_DIR.is_dir():
        langs |= {p.name for p in LOCALE_DIR.iterdir() if p.is_dir() and any(p.glob("*.po"))}
    return sorted(langs)


def _system_language() -> str | None:
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "")
        for part in val.split(":"):
            code = part.split(".")[0].split("_")[0].lower()
            if code and code not in ("c", "posix"):
                return code
    return None


def saved_language() -> str | None:
    try:
        from PyQt5.QtCore import QSettings
        val = QSettings("etikettor", "etikettor").value("ui/language", "", type=str)
        return val or None
    except Exception:
        return None


def save_language(code: str | None) -> None:
    """Store the language for the next start (None/'' = follow the system)."""
    from PyQt5.QtCore import QSettings
    QSettings("etikettor", "etikettor").setValue("ui/language", code or "")


def choose_language() -> str:
    avail = available_languages()
    for cand in (os.environ.get("ETIKETTOR_LANG"), saved_language(), _system_language()):
        if cand and cand.lower() in avail:
            return cand.lower()
    return SOURCE_LANGUAGE


def set_language(code: str | None = None) -> str:
    """Load a language (default: choose_language()). Call before building any widgets."""
    global _catalog, _current
    code = (code or choose_language()).lower()
    cat: dict[str, str] = {}
    folder = LOCALE_DIR / code
    if code != SOURCE_LANGUAGE and folder.is_dir():
        for po in sorted(folder.glob("*.po")):
            cat.update(parse_po(po.read_text(encoding="utf-8")))
    _catalog, _current = cat, code
    return code


def current_language() -> str:
    return _current


def _(msg: str) -> str:
    """Translate a source (English) string."""
    return _catalog.get(msg, msg)


def fmt_num(value: float, decimals: int = 1, trim: bool = False) -> str:
    """A number for display in the UI language (QLocale default: 23,8 in German, 23.8 in English).

    trim=True drops trailing zeros (12,0 -> 12). No thousands separator, as in the spin boxes. Only for visible
    text; file output (.lbx/XML) keeps Python's str/format with a dot."""
    try:
        from PyQt5.QtCore import QLocale
        loc = QLocale()
        loc.setNumberOptions(loc.numberOptions() | QLocale.OmitGroupSeparator)
        s = loc.toString(float(value), "f", decimals)
        point = loc.decimalPoint()
    except Exception:
        s, point = f"{float(value):.{decimals}f}", "."
    if trim and point in s:
        s = s.rstrip("0").rstrip(point)
    return s


def N_(msg: str) -> str:
    """Mark a string for extraction without translating it now (module-level constants); call _() on use."""
    return msg

