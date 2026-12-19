# SPDX-License-Identifier: GPL-3.0-or-later
"""Where Etikettor's data files are, both in a source checkout and in an installed wheel.

Inside the package (found next to this file in both cases): ``fonts/``, ``templates/``, ``locale/``.

Outside the package in the source tree, but shipped inside the wheel under another name (``pyproject.toml``
maps them as sub-packages):

======================  ===========================  ==========================================
source checkout         installed wheel              content
======================  ===========================  ==========================================
``assets/``             ``etikettor/_assets/``       icons, ``etikettor.desktop``, MIME type XML
``samples/``            ``etikettor/_samples/``      example labels (*File → Open sample*)
======================  ===========================  ==========================================
"""
from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def _pick(installed: str, source: str) -> Path:
    inside = PACKAGE_DIR / installed
    return inside if inside.is_dir() else PACKAGE_DIR.parent / source


def assets_dir() -> Path:
    """Icons, desktop file and MIME XML (``assets/`` in the source tree)."""
    return _pick("_assets", "assets")


def samples_dir() -> Path:
    """Example ``.lbx`` files (``samples/`` in the source tree)."""
    return _pick("_samples", "samples")


def fonts_dir() -> Path:
    return PACKAGE_DIR / "fonts"


def templates_dir() -> Path:
    return PACKAGE_DIR / "templates"


def locale_dir() -> Path:
    return PACKAGE_DIR / "locale"
