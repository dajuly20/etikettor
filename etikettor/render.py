# SPDX-License-Identifier: GPL-3.0-or-later
"""Label -> 1-Bit-Bild, genau so wie es auf dem Brother PT-P700 gedruckt wird, und Drucken über CUPS.

  render(label, dpi=180)            -> PIL.Image Modus "1", Breite = Label-Länge, Höhe = Bandbreite (px)
  export_png(label, path)           PNG mit dpi-Angabe
  preview_png_base64(label)         PNG als Base64 (z. B. für HTML-Vorschauen)
  print_label(label, dry_run=True)  PDF bauen; dry_run: Treiber offline laufen lassen und ESC i z auswerten

Koordinaten (model.py / README Abschnitt 2): x längs des Bandes = Bild-x, y quer = Bild-y, Ursprung oben links
inkl. Rand. pt -> px = pt * dpi / 72. Gezeichnet wird in Graustufen ("L"), am Ende Schwelle 128 -> "1".

Schriften: Helsinki/Arial/Helvetica/unbekannt -> Liberation Sans, Impact -> Nimbus Sans Narrow Bold
(Ersatz: Roboto Condensed Bold, PT Sans Narrow Bold). Zeichen, die die Textschrift nicht hat (Emojis), kommen aus
Noto Emoji (einfarbig, mitgeliefert in fonts/), sonst als Silhouette aus Noto Color Emoji (emoji.py).
Clip-Art (Brother-Schriftsymbole) wird bewusst nur als gestrichelter Platzhalter mit "?" gezeichnet.

Rahmen/Formen: Linien wachsen von der Boxkante nach innen (nichts ragt aus der Box). Barcodes: QR über das Modul
`qrcode` (Fehlerkorrektur L/M/Q/H aus BarcodeObject.error_correction, Standard M, ganzzahlige Modulgröße, ohne
Kantenglättung), Code 128 mit eigenem Encoder
(`code128_encode`, Zeichensätze B und C, Prüfzeichen mod 103). Datum/Uhrzeit: TextObject.datetime_format wird beim
Rendern mit dem aktuellen Datum (oder `now`) gefüllt.
"""
from __future__ import annotations

import base64
import dataclasses
import io
import os
import re
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from . import emoji as _emoji
from . import sandbox as _sandbox
from .emoji import has_glyph
from .i18n import _
from .model import (BarcodeObject, ClipartObject, Font, FrameObject, ImageObject, Label, LineObject, ShapeObject,
                    TextObject)

DPI = 180
TAPE_PT_PPD = {12: 34, 24: 68}          # Bandbreite in pt, wie die PPD sie erwartet (tz-12 / tz-24)

HERE = Path(__file__).resolve().parent
LIB = "/usr/share/fonts/truetype/liberation/LiberationSans-{}.ttf"

FONT_FILES = {
    # (bold, italic) -> Kandidaten
    "sans": {
        (False, False): [LIB.format("Regular"), "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
        (True, False): [LIB.format("Bold"), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
        (False, True): [LIB.format("Italic"), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"],
        (True, True): [LIB.format("BoldItalic"), "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"],
    },
    # Impact ist immer fett und schmal -> fett-schmale Ersatzschrift unabhängig von bold
    "condensed": {
        (False, False): ["/usr/share/fonts/opentype/urw-base35/NimbusSansNarrow-Bold.otf",
                         "/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-Bold.ttf",
                         "/usr/share/fonts/truetype/paratype/PTN77F.ttf", LIB.format("Bold")],
        (False, True): ["/usr/share/fonts/opentype/urw-base35/NimbusSansNarrow-BoldOblique.otf",
                        "/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-BoldItalic.ttf",
                        LIB.format("BoldItalic")],
    },
}
FONT_EMOJI = _emoji.FONT_EMOJI
FONT_COLOR = _emoji.FONT_COLOR

PPD_SOURCE = "ptouch:0/ppd/ptouch-driver/Brother-PT-P700-ptouch-pt.ppd"


# --------------------------------------------------------------------------- Schriften

def _family(name: str) -> str:
    n = (name or "").strip().lower()
    if n.startswith("impact"):
        return "condensed"
    return "sans"       # Helsinki, Arial, Helvetica und alles Unbekannte


def _first_existing(paths):
    for p in _sandbox.font_candidates(paths):
        if Path(p).exists():
            return p
    raise FileNotFoundError(_("No font found: {paths}").format(paths=paths))


@lru_cache(maxsize=256)
def _truetype(path: str, px: int):
    return ImageFont.truetype(path, max(1, px))


def text_font(font: Font, px: int):
    fam = _family(font.name)
    key = (False, font.italic) if fam == "condensed" else (font.bold, font.italic)
    return _truetype(_first_existing(FONT_FILES[fam][key]), px)


def emoji_font(px: int):
    return _truetype(_first_existing(FONT_EMOJI), px)


@lru_cache(maxsize=4096)
def _font_has(path: str, ch: str) -> bool:
    return has_glyph(_truetype(path, 40), ch)


@lru_cache(maxsize=256)
def _color_emoji(cluster: str, px: int):
    return _emoji.emoji_from_color(cluster, px)


# --------------------------------------------------------------------------- Text in Abschnitte zerlegen

_JOINERS = re.compile(r"[‍︎️⃣\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f]")


def _chars_with_fonts(obj: TextObject):
    """(Zeichen, Font) für jedes Zeichen des Textes gemäß runs."""
    fonts = []
    for run in obj.runs_or_default():
        fonts += [run.font] * max(0, run.length)
    if len(fonts) < len(obj.text):
        fonts += [fonts[-1] if fonts else obj.font] * (len(obj.text) - len(fonts))
    return list(zip(obj.text, fonts))


def _segments(chars, path_of):
    """Zeile -> Liste (kind, text, Font) mit kind "text" oder "emoji"; Emoji-Cluster (ZWJ, FE0F, Hauttöne) bleiben
    zusammen. path_of(Font) liefert die Schriftdatei für den Glyphentest."""
    segs = []
    i = 0
    while i < len(chars):
        ch, f = chars[i]
        if _JOINERS.match(ch):          # verwaister Joiner/Selector: ignorieren
            i += 1
            continue
        is_text = ch.isspace() or unicodedata.category(ch).startswith("C") or _font_has(path_of(f), ch)
        if is_text:
            if segs and segs[-1][0] == "text" and segs[-1][2] == f:
                segs[-1] = ("text", segs[-1][1] + ch, f)
            else:
                segs.append(("text", ch, f))
            i += 1
            continue
        cluster = ch
        i += 1
        while i < len(chars):
            nxt = chars[i][0]
            if nxt == "‍" and i + 1 < len(chars):
                cluster += nxt + chars[i + 1][0]
                i += 2
            elif _JOINERS.match(nxt) or (0x1F1E6 <= ord(nxt) <= 0x1F1FF and 0x1F1E6 <= ord(cluster[-1]) <= 0x1F1FF):
                cluster += nxt
                i += 1
            else:
                break
        segs.append(("emoji", cluster, f))
    return segs


# --------------------------------------------------------------------------- Text-Layout

class _Laid:
    """Gemessene Zeilen bei einem Skalierungsfaktor."""

    def __init__(self, lines, dpi, scale, line_space: float = 0.0):
        # zusätzlicher Zeilenabstand (text:textStyle@lineSpace, hier als pt gedeutet; UNGEPRÜFT)
        self.gap = round(line_space * dpi / 72 * scale) if line_space else 0
        self.lines = []          # je Zeile: (Liste Items, Breite, ascent, descent)
        for segs in lines:
            items, width, asc, desc = [], 0.0, 0, 0
            for kind, s, f in segs:
                px = max(1, round(f.size * dpi / 72 * scale))
                tf = text_font(f, px)
                a, d = tf.getmetrics()
                asc, desc = max(asc, a), max(desc, d)
                if kind == "text":
                    w = tf.getlength(s)
                    items.append(("text", s, f, tf, w, None))
                else:
                    plain = s.replace("️", "").replace("︎", "")
                    ef = emoji_font(px)
                    if has_glyph(ef, plain):
                        items.append(("emoji", plain, f, ef, ef.getlength(plain), None))
                        w = ef.getlength(plain)
                    else:
                        img = _color_emoji(s, max(1, round(px * 0.85)))
                        if img is None:          # gar nichts gefunden: Textschrift (.notdef-Kasten)
                            w = tf.getlength(s)
                            items.append(("text", s, f, tf, w, None))
                        else:
                            w = img.width
                            items.append(("bitmap", s, f, tf, w, img))
                width += w
            if not segs:                     # Leerzeile: Höhe aus der Schrift am Zeilenumbruch
                asc, desc = 0, 0
            items_w = width
            self.lines.append([items, items_w, asc, desc])
        # Leerzeilen bekommen die Höhe der Nachbarn
        ref = next(((a, d) for _, _, a, d in self.lines if a), (round(11 * dpi / 72 * scale), 0))
        for ln in self.lines:
            if not ln[2]:
                ln[2], ln[3] = ref
        self.width = max((ln[1] for ln in self.lines), default=0)
        self.height = sum(ln[2] + ln[3] for ln in self.lines) + self.gap * max(0, len(self.lines) - 1)


def _layout_text(obj: TextObject, dpi: int, box_w: float, box_h: float):
    """Liefert (_Laid, Boxbreite px). shrink verkleinert, AUTOLEN verbreitert die Box."""
    chars = _chars_with_fonts(obj)
    path_of = lambda f: text_font(f, 40).path  # noqa: E731
    lines, cur = [], []
    for c in chars:
        if c[0] == "\n":
            lines.append(cur)
            cur = []
        elif c[0] != "\r":
            cur.append(c)
    lines.append(cur)
    lines = [_segments(ln, path_of) for ln in lines]

    scale = 1.0
    ls = getattr(obj, "line_space", 0.0) or 0.0
    laid = _Laid(lines, dpi, scale, ls)
    pad = 0
    if obj.control == "AUTOLEN":
        box_w = max(box_w, laid.width + pad)
    if obj.shrink:
        def fits(l):
            return l.height <= box_h + 0.5 and (obj.control == "AUTOLEN" or l.width <= box_w + 0.5)
        while not fits(laid) and scale > 0.05:
            scale *= 0.95
            laid = _Laid(lines, dpi, scale, ls)
    return laid, box_w


def _draw_text(obj: TextObject, dpi: int, w: int, h: int, laid: _Laid) -> Image.Image:
    tile = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(tile)
    total = laid.height
    if obj.v_align == "TOP":
        y = 0.0
    elif obj.v_align == "BOTTOM":
        y = h - total
    else:
        y = (h - total) / 2
    for items, lw, asc, desc in laid.lines:
        if obj.h_align == "RIGHT":
            x = w - lw
        elif obj.h_align == "CENTER":
            x = (w - lw) / 2
        else:                       # LEFT, JUSTIFY (Blocksatz bei einzeiligen Labels = links)
            x = 0.0
        base = y + asc
        for kind, s, f, font, iw, img in items:
            if kind in ("text", "emoji"):
                d.text((x, base), s, font=font, fill=0, anchor="ls")
            else:
                top = round(base - img.height * 0.88)
                mask = ImageChops.invert(img.convert("L"))
                tile.paste(0, (round(x), top), mask)
            px = font.size
            thick = max(1, round(px / 14))
            if f.underline:
                uy = round(base + max(1, px * 0.1))
                d.rectangle([round(x), uy, round(x + iw) - 1, uy + thick - 1], fill=0)
            if f.strikeout:
                sy = round(base - px * 0.28)
                d.rectangle([round(x), sy, round(x + iw) - 1, sy + thick - 1], fill=0)
            x += iw
        y += asc + desc + laid.gap
    return tile


# --------------------------------------------------------------------------- andere Objekte

def effect_factor(value: int) -> float:
    """image:effect 0–100 -> Pillow-Faktor 0–2 (50 = 1.0 = unverändert)."""
    return max(0, min(100, int(value))) / 50.0


def apply_effect(gray: Image.Image, brightness: int = 50, contrast: int = 50) -> Image.Image:
    """Helligkeit/Kontrast wie im Eigenschaftenfeld „Bild > Effekt“, vor der Schwarz-Weiß-Schwelle."""
    if brightness != 50:
        gray = ImageEnhance.Brightness(gray).enhance(effect_factor(brightness))
    if contrast != 50:
        gray = ImageEnhance.Contrast(gray).enhance(effect_factor(contrast))
    return gray


def _draw_image(obj: ImageObject, w: int, h: int) -> Image.Image:
    src = Image.open(io.BytesIO(obj.png))
    src.load()
    if src.mode in ("RGBA", "LA", "P", "PA"):
        src = src.convert("RGBA")
        bg = Image.new("RGBA", src.size, (255, 255, 255, 255))
        src = Image.alpha_composite(bg, src)
    gray = src.convert("L")       # ITU-R 601: 30/59/11 wie image:mono
    gray = gray.resize((max(1, w), max(1, h)), Image.LANCZOS)
    gray = apply_effect(gray, getattr(obj, "brightness", 50), getattr(obj, "contrast", 50))
    t = obj.threshold
    return gray.point(lambda v: 0 if v < t else 255, "L")


def _draw_clipart(dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(tile)
    dash = max(2, round(dpi / 45))
    for x in range(0, w, 2 * dash):                       # gestrichelter Rahmen
        d.line([(x, 0), (min(w - 1, x + dash - 1), 0)], fill=0)
        d.line([(x, h - 1), (min(w - 1, x + dash - 1), h - 1)], fill=0)
    for y in range(0, h, 2 * dash):
        d.line([(0, y), (0, min(h - 1, y + dash - 1))], fill=0)
        d.line([(w - 1, y), (w - 1, min(h - 1, y + dash - 1))], fill=0)
    px = max(6, round(min(w, h) * 0.5))
    f = text_font(Font(bold=True), px)
    d.text((w / 2, h / 2), "?", font=f, fill=0, anchor="mm")
    return tile


def _draw_line(obj: LineObject, dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (max(1, w), max(1, h)), 255)
    d = ImageDraw.Draw(tile)
    lw = max(1, round(obj.width * dpi / 72))
    if w >= h:
        y = h // 2
        d.rectangle([0, y - lw // 2, w - 1, y - lw // 2 + lw - 1], fill=0)
    else:
        x = w // 2
        d.rectangle([x - lw // 2, 0, x - lw // 2 + lw - 1, h - 1], fill=0)
    return tile


def _lw_px(width_pt: float, dpi: int) -> int:
    return max(1, round(width_pt * dpi / 72))


def _draw_frame(obj: FrameObject, dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (max(1, w), max(1, h)), 255)
    d = ImageDraw.Draw(tile)
    lw = min(_lw_px(obj.line_width, dpi), max(1, min(w, h) // 2))
    if obj.style == "rounded":
        r = max(lw, round(min(w, h) * 0.2))
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=0, width=lw)
    else:
        d.rectangle([0, 0, w - 1, h - 1], outline=0, width=lw)
    return tile


def _draw_shape(obj: ShapeObject, dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (max(1, w), max(1, h)), 255)
    d = ImageDraw.Draw(tile)
    lw = min(_lw_px(obj.line_width, dpi), max(1, min(w, h) // 2))
    fill = 0 if obj.filled else None
    xy = [0, 0, w - 1, h - 1]
    if obj.shape == "ellipse":
        d.ellipse(xy, fill=fill, outline=0, width=lw)
    elif obj.shape == "roundrect":
        d.rounded_rectangle(xy, radius=max(lw, round(min(w, h) * 0.25)), fill=fill, outline=0, width=lw)
    else:
        d.rectangle(xy, fill=fill, outline=0, width=lw)
    return tile


# --------------------------------------------------------------------------- Code 128 (eigener Encoder)

# Balken/Lücken-Breiten (Module) der Werte 0..105 (103/104/105 = Start A/B/C), 106 = Stopp (7 Elemente).
# Jedes Zeichen: 3 Balken + 3 Lücken = 11 Module, beginnt mit Balken.
CODE128_PATTERNS = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232 2331112"
).split()
C128_START_B, C128_START_C, C128_CODE_B, C128_CODE_C, C128_STOP = 104, 105, 100, 99, 106


def _digit_run(data: str, i: int) -> int:
    n = 0
    while i + n < len(data) and data[i + n].isdigit() and data[i + n].isascii():
        n += 1
    return n


def code128_values(data: str) -> list[int]:
    """Symbolwerte inkl. Start, Prüfzeichen und Stopp. Zeichensatz B für ASCII 32..127, C für Ziffernpaare
    (Ziffernfolgen ab 4 am Anfang/Ende bzw. ab 6 in der Mitte). Andere Zeichen -> ValueError."""
    for ch in data:
        if not 32 <= ord(ch) <= 127:
            raise ValueError(_("Code 128: character {char!r} cannot be encoded (ASCII 32..127 only)").format(char=ch))
    if not data:
        raise ValueError(_("Code 128: empty data"))
    vals: list[int] = []
    i = 0
    run = _digit_run(data, 0)
    cset = "C" if (run >= 4 or (run == len(data) and run % 2 == 0)) else "B"
    vals.append(C128_START_C if cset == "C" else C128_START_B)
    while i < len(data):
        if cset == "C":
            run = _digit_run(data, i)
            if run >= 2:
                vals.append(int(data[i:i + 2]))
                i += 2
                continue
            vals.append(C128_CODE_B)
            cset = "B"
            continue
        run = _digit_run(data, i)
        at_end = i + run == len(data)
        if run >= 6 or (at_end and run >= 4):
            if run % 2:                    # ungerade: eine Ziffer noch in B
                vals.append(ord(data[i]) - 32)
                i += 1
            vals.append(C128_CODE_C)
            cset = "C"
            continue
        vals.append(ord(data[i]) - 32)
        i += 1
    check = vals[0] + sum(v * k for k, v in enumerate(vals[1:], start=1))
    vals.append(check % 103)
    vals.append(C128_STOP)
    return vals


def code128_modules(data: str, quiet: int = 10) -> list[int]:
    """0/1-Liste der Module (1 = Balken) inkl. Ruhezone `quiet` Module links und rechts."""
    mods = [0] * quiet
    for v in code128_values(data):
        bar = 1
        for wch in CODE128_PATTERNS[v]:
            mods += [bar] * int(wch)
            bar ^= 1
    mods += [0] * quiet
    return mods


def _hr_text(tile: Image.Image, text: str, x0: int, x1: int, y0: int, y1: int) -> None:
    """Klartext zentriert in [x0,x1]x[y0,y1]."""
    h = y1 - y0
    if h < 4 or not text:
        return
    d = ImageDraw.Draw(tile)
    px = max(4, round(h * 0.95))
    f = text_font(Font(), px)
    while px > 4 and f.getlength(text) > (x1 - x0):
        px -= 1
        f = text_font(Font(), px)
    d.text(((x0 + x1) / 2, y1), text, font=f, fill=0, anchor="md")


def _draw_code128(obj: BarcodeObject, dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (max(1, w), max(1, h)), 255)
    try:
        mods = code128_modules(obj.data)
    except ValueError:
        return _draw_error(tile)
    text_h = round(h * 0.28) if obj.show_text else 0
    bar_h = max(1, h - text_h)
    n = len(mods)
    d = ImageDraw.Draw(tile)
    mw = w // n
    if mw >= 1:
        x0 = (w - mw * n) // 2
        for k, m in enumerate(mods):
            if m:
                d.rectangle([x0 + k * mw, 0, x0 + (k + 1) * mw - 1, bar_h - 1], fill=0)
    else:                                  # zu schmal: trotzdem zeigen (nicht lesbar)
        for k, m in enumerate(mods):
            if m:
                xa, xb = round(k * w / n), max(round(k * w / n), round((k + 1) * w / n) - 1)
                d.rectangle([xa, 0, xb, bar_h - 1], fill=0)
    if text_h:
        _hr_text(tile, obj.data, 0, w, bar_h + 1, h)
    return tile


def qr_matrix(data: str, level: str = "M") -> list[list[bool]]:
    """QR-Matrix ohne Ruhezone (Fehlerkorrektur L/M/Q/H, Standard M; kleinste passende Version)."""
    import qrcode
    from qrcode import constants as C
    ecc = {"L": C.ERROR_CORRECT_L, "M": C.ERROR_CORRECT_M, "Q": C.ERROR_CORRECT_Q,
           "H": C.ERROR_CORRECT_H}.get(level, C.ERROR_CORRECT_M)
    qr = qrcode.QRCode(error_correction=ecc, border=0, box_size=1)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.get_matrix()


def _draw_qr(obj: BarcodeObject, dpi: int, w: int, h: int) -> Image.Image:
    tile = Image.new("L", (max(1, w), max(1, h)), 255)
    try:
        mat = qr_matrix(obj.data, getattr(obj, "error_correction", "M"))
    except Exception:
        return _draw_error(tile)
    text_h = round(h * 0.22) if obj.show_text else 0
    side = min(w, h - text_h)
    n = len(mat)
    # Ruhezone 2 Module je Seite innerhalb der Box (sonst klebt der Code an Rahmen/Nachbarn), wenn Platz ist.
    # Ganzzahlige Modulgröße (scharf, kein Antialiasing); passt nicht einmal 1 px je Modul: nächster Nachbar.
    cell = side // (n + 4) or side // n
    size = cell * n if cell >= 1 else max(1, side)
    q = Image.new("L", (n, n), 255)
    q.putdata([0 if v else 255 for row in mat for v in row])
    q = q.resize((size, size), Image.NEAREST)
    x0 = (w - size) // 2
    y0 = (h - text_h - size) // 2
    tile.paste(q, (x0, y0))
    if text_h:
        _hr_text(tile, obj.data, 0, w, y0 + size + 1, h)
    return tile


def _draw_error(tile: Image.Image) -> Image.Image:
    """Ungültige Barcode-Daten: durchgestrichener Kasten."""
    d = ImageDraw.Draw(tile)
    w, h = tile.size
    d.rectangle([0, 0, w - 1, h - 1], outline=0)
    d.line([(0, 0), (w - 1, h - 1)], fill=0)
    d.line([(0, h - 1), (w - 1, 0)], fill=0)
    return tile


def _draw_barcode(obj: BarcodeObject, dpi: int, w: int, h: int) -> Image.Image:
    if obj.symbology == "code128":
        return _draw_code128(obj, dpi, w, h)
    return _draw_qr(obj, dpi, w, h)


# --------------------------------------------------------------------------- render

def _px(v: float, dpi: int) -> int:
    return round(v * dpi / 72)


def _resolve_datetime(o: TextObject, now: Optional[datetime]) -> TextObject:
    """Datum/Uhrzeit-Text: Kopie mit eingesetztem Datum. Abschnitte passen dann nicht mehr -> erste Schrift für alles."""
    text = o.display_text(now)
    font = o.runs[0].font if o.runs else o.font
    return dataclasses.replace(o, text=text, font=font, runs=[])


def _plan(label: Label, dpi: int, now: Optional[datetime] = None):
    """Objekte vermessen: [(obj, w_pt, h_pt, extra)] und Label-Länge in pt."""
    plan = []
    end_pt = label.margin_along
    for o in label.objects:
        if isinstance(o, TextObject) and o.datetime_format:
            o = _resolve_datetime(o, now)
        b = o.box
        rot = b.angle in (90, 270)
        # Bei Drehung ist die Box der Platz auf dem Label; gezeichnet wird in die getauschte Kachel
        bw, bh = (b.height, b.width) if rot else (b.width, b.height)
        extra = None
        if isinstance(o, TextObject):
            laid, bw_px = _layout_text(o, dpi, bw * dpi / 72, bh * dpi / 72)
            bw = max(bw, bw_px * 72 / dpi)
            extra = laid
        foot_w = bh if rot else bw
        end_pt = max(end_pt, b.x + foot_w)
        plan.append((o, bw, bh, extra))
    length = label.length if label.length is not None else end_pt + label.margin_along
    return plan, length


def render(label: Label, dpi: int = DPI, now: Optional[datetime] = None) -> Image.Image:
    """Label -> Bild Modus "1": Breite = Länge in px, Höhe = Bandbreite in px, weiß = kein Druck.
    now: Zeitpunkt für Datum/Uhrzeit-Texte (Standard: jetzt)."""
    plan, length = _plan(label, dpi, now)
    W, H = max(1, _px(length, dpi)), _px(label.tape_width, dpi)
    canvas = Image.new("L", (W, H), 255)
    for o, bw, bh, extra in plan:
        w, h = max(1, _px(bw, dpi)), max(1, _px(bh, dpi))
        if isinstance(o, TextObject):
            tile = _draw_text(o, dpi, w, h, extra)
        elif isinstance(o, ImageObject):
            tile = _draw_image(o, w, h)
        elif isinstance(o, ClipartObject):
            tile = _draw_clipart(dpi, w, h)
        elif isinstance(o, LineObject):
            tile = _draw_line(o, dpi, w, h)
        elif isinstance(o, FrameObject):
            tile = _draw_frame(o, dpi, w, h)
        elif isinstance(o, ShapeObject):
            tile = _draw_shape(o, dpi, w, h)
        elif isinstance(o, BarcodeObject):
            tile = _draw_barcode(o, dpi, w, h)
        else:
            continue
        if o.box.angle in (90, 270):
            tile = tile.rotate(o.box.angle, expand=True, fillcolor=255)
        layer = Image.new("L", (W, H), 255)
        layer.paste(tile, (_px(o.box.x, dpi), _px(o.box.y, dpi)))
        canvas = ImageChops.darker(canvas, layer)
    return canvas.point(lambda v: 0 if v < 128 else 255, "1")


def export_png(label: Label, path, dpi: int = DPI) -> Path:
    img = render(label, dpi)
    path = Path(path)
    img.save(path, dpi=(dpi, dpi))
    return path


def preview_png_base64(label: Label, dpi: int = DPI) -> str:
    buf = io.BytesIO()
    render(label, dpi).save(buf, "PNG", dpi=(dpi, dpi))
    return base64.b64encode(buf.getvalue()).decode("ascii")


# --------------------------------------------------------------------------- Drucken

def _build_pdf(label: Label, path: Path, dpi: int = DPI, rotate: int = 90):
    """PDF-Seite = Band (Breite) x Label-Länge (Höhe), Bild gedreht, keine Skalierung. Liefert (tape_pt, len_pt, px)."""
    img = render(label, dpi)
    tape_pt = TAPE_PT_PPD[label.tape_mm]
    len_pt = img.width / dpi * 72
    page = img.rotate(rotate, expand=True)
    page = page.resize((round(tape_pt / 72 * dpi), page.height))      # 85 / 170 px = Bandbreite der PPD
    page.save(path, "PDF", resolution=dpi)
    return tape_pt, len_pt, img.width


def parse_prn(data: bytes) -> dict:
    """Aus dem Druckerdatenstrom: ESC i z (Druckinformation: Flags, Medientyp, Breite/Länge mm, Rasterzeilen),
    ESC i M (Modus: 0x40 Autoschnitt, 0x80 Spiegeln) und ESC i K (erweitert: 0x08 Schnitt nach dem letzten
    Label = kein Kettendruck). mode/expanded = None, wenn der Befehl fehlt."""
    i = data.find(b"\x1biz")
    if i < 0:
        raise ValueError("kein ESC i z im Druckerdatenstrom")
    p = data[i + 3:i + 13]
    info = {"flags": p[0], "media": p[1], "width_mm": p[2], "length_mm": p[3],
            "lines": int.from_bytes(p[4:8], "little")}
    m = data.find(b"\x1biM")
    k = data.find(b"\x1biK")
    info["mode"] = data[m + 3] if m >= 0 and m + 3 < len(data) else None
    info["expanded"] = data[k + 3] if k >= 0 and k + 3 < len(data) else None
    if info["mode"] is not None:
        info["auto_cut"] = bool(info["mode"] & 0x40)
        info["mirror"] = bool(info["mode"] & 0x80)
    if info["expanded"] is not None:
        info["cut_at_end"] = bool(info["expanded"] & 0x08)
    return info


def print_options(auto_cut: bool = True, chain: bool = False, mirror: bool = False) -> dict[str, str]:
    """Druckoptionen -> PPD-Optionen des ptouch-Treibers (Brother-PT-P700-ptouch-pt.ppd):
      auto_cut -> AutoCut=True/False   (Schnitt zwischen den Labels, ESC i M Bit 0x40)
      chain    -> AutoEject=False       (Kettendruck: nach dem letzten Label kein Vorschub/Schnitt, spart Band;
                                         ESC i K Bit 0x08 fällt weg)
      mirror   -> MirrorPrint=True      (gespiegelt, ESC i M Bit 0x80)"""
    return {"AutoCut": "True" if auto_cut else "False",
            "AutoEject": "False" if chain else "True",
            "MirrorPrint": "True" if mirror else "False"}


def _opt_args(opts: dict[str, str]) -> list[str]:
    out: list[str] = []
    for k, v in opts.items():
        out += ["-o", f"{k}={v}"]
    return out


def page_size(label: Label, dpi: int = DPI) -> str:
    """PPD page size of the label as print_label uses it, e.g. "Custom.34x167.6" (tape pt x length pt)."""
    return f"Custom.{TAPE_PT_PPD[label.tape_mm]}x{render(label, dpi).width / dpi * 72:.1f}"


def lp_command(label: Label, pdf, page_size: str, queue: str = "PT-P700", host: Optional[str] = None,
               copies: int = 1, opts: Optional[dict[str, str]] = None) -> list[str]:
    """The `lp` command print_label runs for a real print (also shown by the command line's dry run)."""
    cmd = ["lp", "-d", queue, "-n", str(max(1, int(copies))), "-t", f"Label: {label.title or 'etikettor'}",
           "-o", f"PageSize={page_size}", "-o", "RequireMatchingLabelSize=True",
           "-o", "fit-to-page=false", *_opt_args(opts if opts is not None else print_options()), str(pdf)]
    if host:
        cmd[1:1] = ["-h", host]
    return cmd


def _ja(b) -> str:
    return "ja" if b else "nein"


def print_label(label: Label, queue: str = "PT-P700", host: Optional[str] = None,
                dry_run: bool = False, copies: int = 1, auto_cut: bool = True, chain: bool = False,
                mirror: bool = False, dpi: int = DPI, rotate: int = 90) -> str:
    """Drucken über CUPS (printer-driver-ptouch).

    copies -> lp -n, auto_cut/chain/mirror -> PPD-Optionen (siehe print_options).
    dry_run=True: nichts drucken, sondern den ptouch-Treiber offline laufen lassen (PPD erzeugen, foomatic-rip mit
    dem PDF und denselben Optionen) und z. B. "width 12 mm, 301 lines; AutoCut=True, …; Kopien 1; Treiber:
    Autoschnitt ja, Spiegeln nein, Schnitt am Ende ja" zurückgeben (die letzten Werte aus ESC i M / ESC i K).
    Regel: echtes Drucken erst nach Vorschau und ausdrücklicher Bestätigung (Druckdialog)."""
    copies = max(1, int(copies))
    opts = print_options(auto_cut=auto_cut, chain=chain, mirror=mirror)
    opt_text = ", ".join(f"{k}={v}" for k, v in opts.items())
    with tempfile.TemporaryDirectory(prefix="etikettor-") as td:
        td = Path(td)
        pdf = td / "label.pdf"
        tape_pt, len_pt, px = _build_pdf(label, pdf, dpi, rotate)
        page_size = f"Custom.{tape_pt}x{len_pt:.1f}"
        if not dry_run:
            cmd = lp_command(label, pdf, page_size, queue=queue, host=host, copies=copies, opts=opts)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True)
            except FileNotFoundError:
                raise _sandbox.missing_tool("lp") from None
            if r.returncode:
                raise RuntimeError(f"lp: {r.stderr.strip()}")
            return r.stdout.strip()

        ppd = td / "p700.ppd"
        with open(ppd, "wb") as fh:
            try:
                subprocess.run(["/usr/lib/cups/driver/ptouch", "cat", PPD_SOURCE], stdout=fh, check=True)
            except FileNotFoundError:
                raise _sandbox.missing_tool("/usr/lib/cups/driver/ptouch") from None
        # Das PDF direkt an foomatic-rip (wie CUPS: pdftopdf -> foomatic-rip). Ein Umweg über pdftops würde die
        # Seitenlänge auf ganze pt runden (67.6 -> 68 pt) und so 1-2 Rasterzeilen mehr ergeben als das Bild hat.
        env = dict(os.environ, PATH=os.environ.get("PATH", "") + ":/usr/lib/cups/filter")
        prn = td / "out.prn"
        with open(prn, "wb") as fh:
            try:
                r = subprocess.run(["foomatic-rip", "--ppd", str(ppd), "-o", f"PageSize={page_size}",
                                    *_opt_args(opts), str(pdf)],
                                   stdout=fh, stderr=subprocess.PIPE, env=env)
            except FileNotFoundError:
                raise _sandbox.missing_tool("foomatic-rip") from None
        if r.returncode:
            raise RuntimeError(f"foomatic-rip rc={r.returncode}: {r.stderr.decode(errors='replace')[-500:]}")
        info = parse_prn(prn.read_bytes())
        out = f"width {info['width_mm']} mm, {info['lines']} lines; {opt_text}; Kopien {copies} (lp -n {copies})"
        if info.get("mode") is not None and info.get("expanded") is not None:
            out += (f"; Treiber: Autoschnitt {_ja(info['auto_cut'])}, Spiegeln {_ja(info['mirror'])}, "
                    f"Schnitt am Ende {_ja(info['cut_at_end'])}")
        return out
