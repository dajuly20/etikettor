# SPDX-License-Identifier: GPL-3.0-or-later
"""Emoji helpers: glyph check, emoji font lookup and a monochrome fallback from Noto Color Emoji.

  has_glyph(font, s)          True if the PIL font really has a glyph for s (not the .notdef box)
  emoji_font_path()           path of the monochrome Noto Emoji font (bundled copy first)
  emoji_from_color(emoji, px) 1-bit silhouette of a colour emoji, or None

The bundled font `fonts/NotoEmoji-Regular.ttf` is licensed under the SIL Open Font License 1.1 (see fonts/OFL.txt).
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONTS_DIR = Path(__file__).resolve().parent / "fonts"

FONT_EMOJI = [
    str(FONTS_DIR / "NotoEmoji-Regular.ttf"),
    "/usr/share/fonts/truetype/noto/NotoEmoji-Regular.ttf",
    "/usr/share/texlive/texmf-dist/fonts/truetype/google/noto-emoji/NotoEmoji-Regular.ttf",
]
FONT_COLOR = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"


def has_glyph(font, s: str) -> bool:
    """Missing characters are drawn as the .notdef box, identical to a character that is certainly missing."""
    def mask(t):
        m = font.getmask(t)
        return (m.size, bytes(m))
    return mask(s) != mask("\U0010fffd")


def emoji_font_path() -> str:
    for p in FONT_EMOJI:
        if Path(p).exists():
            return p
    raise FileNotFoundError(f"No emoji font found: {FONT_EMOJI}")


def emoji_from_color(emoji: str, px: int) -> Optional[Image.Image]:
    """Fallback when monochrome Noto Emoji lacks a character: Noto Color Emoji as a silhouette.
    Shape = black (from the alpha channel), light inner areas = white, a 4 px outline stays black."""
    if not Path(FONT_COLOR).exists():
        return None
    f = ImageFont.truetype(FONT_COLOR, 109)          # bitmap font, size 109 only
    im = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4, 4), emoji, font=f, embedded_color=True)
    if not im.getbbox():
        return None
    im = im.crop(im.getbbox())
    shape = im.getchannel("A").point(lambda v: 255 if v > 100 else 0)
    inner = shape.filter(ImageFilter.MinFilter(9))
    light = im.convert("L").point(lambda v: 255 if v > 150 else 0)
    black = ImageChops.subtract(shape, ImageChops.multiply(inner, light))
    out = ImageChops.invert(black)                     # black on white
    out = out.resize((max(1, round(out.width * px / out.height)), px), Image.LANCZOS)
    return out.point(lambda v: 0 if v < 128 else 255, "1")
