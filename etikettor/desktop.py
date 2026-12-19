# SPDX-License-Identifier: GPL-3.0-or-later
"""Menu entry, icons and the ``.lbx`` file type for the current user (no root), for installs via pip/pipx.

``etikettor --install-desktop`` / ``etikettor --uninstall-desktop`` do the same as ``bash install.sh`` in the
source folder, with the files shipped in the package (``resources.assets_dir()``). The menu entry starts the
installed ``etikettor`` command.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

from . import resources
from .i18n import _

SIZES = (16, 24, 32, 48, 64, 128, 256)
MIME_TYPE = "application/x-ptouch-lbx"


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def target_files(data: Optional[Path] = None) -> dict[str, Path]:
    """All files the installation writes, by role (same paths as install.sh)."""
    data = data or data_home()
    icons = data / "icons" / "hicolor"
    out = {"desktop": data / "applications" / "etikettor.desktop",
           "mime": data / "mime" / "packages" / "x-ptouch-lbx.xml",
           "svg": icons / "scalable" / "apps" / "etikettor.svg",
           "mime-svg": icons / "scalable" / "mimetypes" / f"{MIME_TYPE.replace('/', '-')}.svg"}
    for s in SIZES:
        out[f"png-{s}"] = icons / f"{s}x{s}" / "apps" / "etikettor.png"
        out[f"mime-png-{s}"] = icons / f"{s}x{s}" / "mimetypes" / f"{MIME_TYPE.replace('/', '-')}.png"
    return out


def _quote(arg: str) -> str:
    """Quote one Exec= argument per the desktop entry spec (only if needed)."""
    if not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$") + '"'


def exec_command() -> str:
    """Command line the menu entry runs: the installed ``etikettor`` script, else ``python -m etikettor``."""
    argv0 = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if argv0 is not None and argv0.name == "etikettor" and argv0.is_file():
        return _quote(os.path.abspath(argv0))       # not resolve(): keep the stable pipx link ~/.local/bin/etikettor
    found = shutil.which("etikettor")
    if found:
        return _quote(os.path.abspath(found))
    return f"{_quote(sys.executable)} -m etikettor"


def desktop_entry(template: str, command: str) -> str:
    """The shipped desktop file with Exec= pointing to ``command`` (and no Path= line)."""
    lines = []
    for line in template.splitlines():
        if line.startswith("Exec="):
            line = f"Exec={command} %f"
        elif line.startswith("Path="):
            continue
        lines.append(line)
    return "\n".join(lines) + "\n"


def _refresh(data: Path) -> None:
    """Refresh MIME, desktop and icon caches; missing tools or failures are not fatal."""
    for tool, args, where in (("update-mime-database", [], data / "mime"),
                              ("update-desktop-database", [], data / "applications"),
                              ("gtk-update-icon-cache", ["-f", "-t", "-q"], data / "icons" / "hicolor")):
        if shutil.which(tool) and where.is_dir():
            try:
                subprocess.run([tool, *args, str(where)], check=False, capture_output=True, timeout=60)
            except (OSError, subprocess.SubprocessError):
                pass


def install(data: Optional[Path] = None, say: Callable[[str], None] = print, refresh: bool = True) -> int:
    data = data or data_home()
    src = resources.assets_dir()
    files = target_files(data)
    if not (src / "etikettor.desktop").is_file():
        say(_("Desktop files not found in {dir}.").format(dir=src))
        return 1
    copies = {"svg": "etikettor.svg", "mime-svg": "etikettor.svg", "mime": "x-ptouch-lbx.xml"}
    for s in SIZES:
        copies[f"png-{s}"] = copies[f"mime-png-{s}"] = f"etikettor-{s}.png"
    for role, name in copies.items():
        files[role].parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / name, files[role])
    entry = desktop_entry((src / "etikettor.desktop").read_text(encoding="utf-8"), exec_command())
    files["desktop"].parent.mkdir(parents=True, exist_ok=True)
    files["desktop"].write_text(entry, encoding="utf-8")
    if refresh:
        _refresh(data)
    say(_("Menu entry installed: {path}").format(path=files["desktop"]))
    say(_("Etikettor is now in the application menu (Office); .lbx files open with a double click. "
          "Remove it again with: etikettor --uninstall-desktop"))
    return 0


def uninstall(data: Optional[Path] = None, say: Callable[[str], None] = print, refresh: bool = True) -> int:
    data = data or data_home()
    removed = 0
    for path in target_files(data).values():
        if path.is_file() or path.is_symlink():
            path.unlink()
            removed += 1
    if refresh:
        _refresh(data)
    say(_("Menu entry removed ({n} files).").format(n=removed))
    return 0
