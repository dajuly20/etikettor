# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers for running inside a Flatpak sandbox.

  in_flatpak()            True inside a Flatpak (``/.flatpak-info`` exists)
  font_candidates(paths)  each font path plus its places in the Flatpak runtime, the app and on the host
  missing_tool(tool)      readable RuntimeError for a command that is not installed (lp, lpstat, ptouch driver)
"""
from __future__ import annotations

import os

from .i18n import _

FLATPAK_INFO = "/.flatpak-info"
SYSTEM_FONTS = "/usr/share/fonts/"
# Flatpak: fonts bundled with the app live in /app/share/fonts, the host's /usr/share/fonts is mounted at /run/host/fonts
FONT_PREFIXES = ("/app/share/fonts/", "/run/host/fonts/")


def in_flatpak() -> bool:
    return os.path.exists(FLATPAK_INFO)


def font_candidates(paths) -> list[str]:
    """Debian paths (/usr/share/fonts/truetype/<family>/<file>) plus the same file in the flat layout of the
    Flatpak runtime (/usr/share/fonts/<family>/ or <family>-fonts/), bundled with the app and on the host."""
    out: list[str] = []
    for p in paths:
        out.append(p)
        if not p.startswith(SYSTEM_FONTS):
            continue
        rel = p[len(SYSTEM_FONTS):]
        parts = rel.split("/")
        if len(parts) == 3 and parts[0] in ("truetype", "opentype"):
            out += [SYSTEM_FONTS + parts[1] + "/" + parts[2], SYSTEM_FONTS + parts[1] + "-fonts/" + parts[2]]
        out += [prefix + rel for prefix in FONT_PREFIXES]
    return out


def missing_tool(tool: str, flatpak: bool | None = None) -> RuntimeError:
    flatpak = in_flatpak() if flatpak is None else flatpak
    if flatpak:
        return RuntimeError(_("The program \"{tool}\" is not available in the Flatpak sandbox. Printing needs the "
                              "CUPS client inside the app and access to the host's CUPS (--socket=cups); the dry "
                              "run needs printer-driver-ptouch, which only exists on the host, so it is not "
                              "available in the Flatpak version.").format(tool=tool))
    return RuntimeError(_("The program \"{tool}\" was not found. Install CUPS and printer-driver-ptouch "
                          "(Debian/Ubuntu: sudo apt install cups printer-driver-ptouch).").format(tool=tool))
