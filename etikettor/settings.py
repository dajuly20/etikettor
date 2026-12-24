# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings shared by the editor, the command line and the MCP server: one store, QSettings("etikettor", "etikettor")
(on Linux the INI file ``~/.config/etikettor/etikettor.conf``). QSettings works without a QApplication, so the
command line and the MCP server read the same values as the editor.

    KEYS                         key -> Setting(type, default, help)
    get(key) / set_value(key, v) typed access (bool/str); set_value(key, None) removes the key (back to default)
    parse(key, text)             "on"/"off"/"true"/"1" … -> typed value (command line ``etikettor config set``)
    mcp_print_allowed()          (allowed, source): env ETIKETTOR_MCP_ALLOW_PRINT=1/0 overrides mcp/allow_print
    mcp_output_dir()             env ETIKETTOR_MCP_DIR > mcp/output_dir > XDG documents dir / Etikettor
    default_queue(), auto_cut_default(), printer_device()

The UI language stays where it always was (``ui/language``, i18n.saved_language / save_language); it is listed
here so that ``etikettor config`` shows and changes it too.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

ORG = APP = "etikettor"
ENV_ALLOW_PRINT = "ETIKETTOR_MCP_ALLOW_PRINT"
ENV_MCP_DIR = "ETIKETTOR_MCP_DIR"


@dataclass(frozen=True)
class Setting:
    type: type
    default: Any
    help: str


KEYS: dict[str, Setting] = {
    "mcp/allow_print": Setting(bool, False, "allow real printing through the MCP server (default off)"),
    "mcp/output_dir": Setting(str, "", "folder for labels created through the MCP server "
                                       "(empty: documents folder/Etikettor)"),
    "print/default_queue": Setting(str, "PT-P700", "CUPS queue used when none is given"),
    "print/auto_cut": Setting(bool, True, "auto cut between labels by default"),
    "printer/device": Setting(str, "", "USB device for reading the loaded tape, e.g. /dev/usb/lp0 "
                                       "(empty: auto-detect)"),
    "ui/language": Setting(str, "", "UI language of the editor, e.g. de or en (empty: system)"),
}

_TRUE = {"1", "true", "yes", "on", "y"}
_FALSE = {"0", "false", "no", "off", "n", ""}


_APP = None
_ARGV = ["etikettor"]


def ensure_core_app():
    """Headless entry points (command line, MCP server, batch printing) call this first. Without an application
    object, QSettings crashes the pip PyQt5 wheels once QtGui has been used (seen in slim Linux containers), and
    the application must exist before QtGui is used, so creating it lazily in _qs() is too late."""
    from PyQt5.QtCore import QCoreApplication
    global _APP
    if QCoreApplication.instance() is None:
        _APP = QCoreApplication(_ARGV)          # Qt keeps pointers into argv: the list must stay alive


def _qs():
    from PyQt5.QtCore import QSettings
    return QSettings(ORG, APP)


def file_path() -> str:
    """Where the settings are stored (for display)."""
    try:
        return _qs().fileName()
    except Exception:
        return ""


def _to_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    raise ValueError(f"not a yes/no value: {v!r} (use on/off, true/false, 1/0)")


def _setting(key: str) -> Setting:
    try:
        return KEYS[key]
    except KeyError:
        raise KeyError(f"unknown setting {key!r} (known: {', '.join(KEYS)})") from None


def get(key: str):
    """Typed value of `key`, or its default if unset or unreadable."""
    st = _setting(key)
    try:
        raw = _qs().value(key, None)
    except Exception:
        return st.default
    if raw is None:
        return st.default
    if st.type is bool:
        try:
            return _to_bool(raw)
        except ValueError:
            return st.default
    return str(raw)


def is_set(key: str) -> bool:
    _setting(key)
    try:
        return _qs().contains(key)
    except Exception:
        return False


def parse(key: str, text: str):
    """Text from the command line -> typed value for `key` (ValueError if invalid)."""
    st = _setting(key)
    return _to_bool(text) if st.type is bool else str(text).strip()


def set_value(key: str, value) -> None:
    """Store `value` (None removes the key, so the default applies again)."""
    st = _setting(key)
    s = _qs()
    if value is None:
        s.remove(key)
    elif st.type is bool:
        s.setValue(key, "true" if _to_bool(value) else "false")
    else:
        s.setValue(key, str(value))
    s.sync()


def all_values() -> dict[str, Any]:
    return {k: get(k) for k in KEYS}


# ---------------------------------------------------------------- helpers with environment overrides

def mcp_print_allowed() -> tuple[bool, str]:
    """(allowed, source). ETIKETTOR_MCP_ALLOW_PRINT=1/0 overrides the setting (headless setups)."""
    env = os.environ.get(ENV_ALLOW_PRINT)
    if env is not None and env.strip() != "":
        try:
            return _to_bool(env), f"environment {ENV_ALLOW_PRINT}={env}"
        except ValueError:
            return False, f"environment {ENV_ALLOW_PRINT}={env} (not understood, printing stays off)"
    return bool(get("mcp/allow_print")), "setting mcp/allow_print"


def documents_dir() -> Path:
    """XDG documents folder (xdg-user-dirs), fallback ~/Documents."""
    home = Path.home()
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
    try:
        for line in cfg.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("XDG_DOCUMENTS_DIR="):
                val = line.split("=", 1)[1].strip().strip('"').replace("$HOME", str(home))
                if val and Path(val) != home:
                    return Path(val)
    except OSError:
        pass
    return home / "Documents"


def mcp_output_dir() -> Path:
    """Folder the MCP server writes to: ETIKETTOR_MCP_DIR > setting mcp/output_dir > documents/Etikettor."""
    env = os.environ.get(ENV_MCP_DIR, "").strip()
    if env:
        return Path(env).expanduser()
    val = str(get("mcp/output_dir") or "").strip()
    return Path(val).expanduser() if val else documents_dir() / "Etikettor"


def default_queue() -> str:
    return str(get("print/default_queue") or "").strip() or "PT-P700"


def auto_cut_default() -> bool:
    return bool(get("print/auto_cut"))


def printer_device() -> Optional[str]:
    v = str(get("printer/device") or "").strip()
    return v or None
