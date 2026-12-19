# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless building blocks shared by the command line (``cli.py``) and the MCP server (``mcp_server.py``).

No QApplication is needed: labels are built from the data model, rendered with Pillow and saved with ``lbx.save``.

    lab = build_label(12, ["Desk left"], emoji="🔌")      # simple layout engine, see build_label()
    lbx.save(lab, "desk.lbx"); render.export_png(lab, "desk.png")
    label_info(lab)                                         # dict for --json / MCP
    find_template("cable-12mm").make_label({"Name": "🔌 Desk"})
    check_print(lab, tape_mm=12, status=query)              # raises PrintRefused if the print rule is not met

Print rule (same as the print dialog): before every real print the loaded tape width is confirmed explicitly
(``tape_mm``, 12 or 24) and must match the label; if the printer can be asked and reports a different tape (or
no tape), printing is refused. Nothing here prints by itself.
"""
from __future__ import annotations

import io
import shutil
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from .model import (PT_PER_MM, TAPES, BarcodeObject, Box, ClipartObject, Font, FrameObject, ImageObject, Label,
                    LineObject, ShapeObject, TextObject, is_symbol_object)

ALIGNS = {"left": "LEFT", "center": "CENTER", "right": "RIGHT"}
MAX_COPIES = 200
MAX_LINES = 6


class ComposeError(ValueError):
    """Invalid input for a label (message is shown to the user as is)."""


class PrintRefused(Exception):
    """The print rule is not met (tape width not confirmed, different from the label, or printer reports
    another tape)."""


# ---------------------------------------------------------------- layout engine

def split_lines(texts: Iterable[str]) -> list[str]:
    """Each argument is one line; a literal "\\n" (backslash n) or a real newline inside splits further."""
    out: list[str] = []
    for t in texts:
        out += str(t).replace("\\n", "\n").split("\n")
    while out and not out[-1].strip():
        out.pop()
    return out


def resolve_symbol(value: str) -> str:
    """An emoji/symbol character as is, otherwise the first match of the symbol search ("plug" -> 🔌)."""
    from . import symbols
    v = (value or "").strip()
    if not v:
        raise ComposeError("Empty --emoji")
    if symbols.is_single_grapheme(v):
        return v
    hits = symbols.search(v)
    if not hits:
        raise ComposeError(f"No symbol found for {v!r} (try: etikettor symbols search WORD)")
    return hits[0][0]


def auto_font_size(tape_mm: int, lines: int) -> float:
    """Font size (pt, 0.5 steps) so that `lines` lines fill the print area height."""
    h = TAPES[tape_mm]["width"] - 2 * TAPES[tape_mm]["margin_across"]
    return max(5.0, round(h / (max(1, lines) * 1.3) * 2) / 2)


def _image_object(lab: Label, path: str, x: float) -> ImageObject:
    from PIL import Image, UnidentifiedImageError
    from .inserts import next_name, printable_height
    try:
        with Image.open(path) as im:
            im.load()
            img = im.convert("RGBA")
    except (OSError, UnidentifiedImageError) as e:
        raise ComposeError(f"Cannot read image {path}: {e}") from e
    h = printable_height(lab)
    w = h * img.width / max(1, img.height)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return ImageObject(box=Box(round(x, 3), lab.margin_across, round(w, 3), round(h, 3), name=next_name(lab, "Image")),
                       png=buf.getvalue(), original_name=Path(path).name)


def build_label(tape_mm: int, text: Sequence[str] = (), *, emoji: Optional[str] = None, qr: Optional[str] = None,
                code128: Optional[str] = None, image: Optional[str] = None, font: str = "Helsinki",
                size: Optional[float] = None, bold: bool = False, align: str = "left",
                length_mm: Optional[float] = None) -> Label:
    """Simple layout engine. Everything is placed left to right, each object as high as the print area:

        [image] [QR code] [symbol] [text lines] [Code 128]

    - text: one entry per line ("\\n" inside an entry splits too), one text object with automatic length.
    - emoji: leading symbol. With one text line it goes in front of the text ("🔌 Desk left", the convention of the
      built-in templates); with several lines (or no text) it becomes its own symbol object as high as the tape.
      A word instead of a character is looked up in the symbol library ("plug" -> 🔌).
    - qr: QR code (square) left of the text; code128: barcode with plain text right of the text.
    - size: font size in pt; default fills the height (about 21 pt for one line on 12 mm, 39 pt on 24 mm).
    - length_mm: fixed label length; the text box then takes the remaining length (so --align has room).
      Default: automatic length (as long as the content).
    """
    from . import inserts, symbols
    from .templatedialog import _fit_width

    if tape_mm not in TAPES:
        raise ComposeError(f"Tape {tape_mm} mm not supported (only {sorted(TAPES)})")
    if align not in ALIGNS:
        raise ComposeError(f"Unknown alignment {align!r} (left, center, right)")
    lines = split_lines(text)
    if len(lines) > MAX_LINES:
        raise ComposeError(f"Too many text lines ({len(lines)}, at most {MAX_LINES})")
    char = resolve_symbol(emoji) if emoji else None
    if not (lines or char or qr or code128 or image):
        raise ComposeError("Nothing to put on the label: give --text, --emoji, --qr, --code128 or --image")
    if size is not None and not 1 <= size <= 200:
        raise ComposeError(f"Font size {size} pt out of range (1-200)")

    lab = Label(tape_mm=tape_mm)
    if image:
        lab.objects.append(_image_object(lab, image, inserts.free_x(lab)))
    if qr is not None:
        if not qr:
            raise ComposeError("Empty QR data")
        lab.objects.append(inserts.make_barcode(lab, qr, "qr"))
    if char and len(lines) == 1:
        lines[0] = f"{char} {lines[0]}"
    elif char:
        lab.objects.append(symbols.make_symbol(lab, char))
    text_obj = None
    if lines:
        h = inserts.printable_height(lab)
        fsize = size if size is not None else auto_font_size(tape_mm, len(lines))
        text_obj = TextObject(box=Box(round(inserts.free_x(lab), 3), lab.margin_across, 20.0, round(h, 3),
                                      name=inserts.next_name(lab, "Text")),
                              text="\n".join(lines), font=Font(name=font, size=float(fsize), bold=bold),
                              h_align=ALIGNS[align], v_align="CENTER", control="AUTOLEN", shrink=True)
        lab.objects.append(text_obj)
        _fit_width(lab, text_obj)
    if code128 is not None:
        if not code128:
            raise ComposeError("Empty Code 128 data")
        from .render import code128_modules
        try:
            code128_modules(code128)
        except ValueError as e:
            raise ComposeError(f"Code 128 cannot encode {code128!r}: {e}") from e
        lab.objects.append(inserts.make_barcode(lab, code128, "code128"))
    if length_mm is not None:
        _fix_length(lab, length_mm, text_obj)
    return lab


def _fix_length(lab: Label, length_mm: float, text_obj: Optional[TextObject]) -> None:
    length = length_mm * PT_PER_MM
    if not 5 <= length_mm <= 1000:
        raise ComposeError(f"Length {length_mm} mm out of range (5-1000)")
    needed = lab.content_length()
    if length + 0.01 < needed:
        raise ComposeError(f"Length {length_mm} mm is too short, the content needs {needed / PT_PER_MM:.1f} mm")
    if text_obj is not None:
        spare = length - needed
        text_obj.control = "FREE"
        text_obj.box.width = round(text_obj.box.width + spare, 3)
        for o in lab.objects:                      # whatever is right of the text moves to the end
            if o is not text_obj and o.box.x > text_obj.box.x:
                o.box.x = round(o.box.x + spare, 3)
    lab.length = round(length, 3)


# ---------------------------------------------------------------- info

def _mm(v: float) -> float:
    return round(v / PT_PER_MM, 1)


def object_info(o) -> dict:
    b = o.box
    d = {"kind": o.kind, "name": b.name, "x_mm": _mm(b.x), "y_mm": _mm(b.y), "width_mm": _mm(b.width),
         "height_mm": _mm(b.height)}
    if b.angle:
        d["angle"] = b.angle
    if isinstance(o, TextObject):
        if o.datetime_format:
            d["kind"] = "datetime"
            d["format"] = o.datetime_format
        elif is_symbol_object(o):
            d["kind"] = "symbol"
        d["text"] = o.display_text()
        f = o.runs[0].font if o.runs else o.font
        d["font"] = {"name": f.name, "size": f.size, "bold": f.bold}
    elif isinstance(o, BarcodeObject):
        d["symbology"] = o.symbology
        d["data"] = o.data
    elif isinstance(o, ImageObject):
        d["image"] = o.original_name
    elif isinstance(o, ClipartObject):
        d["clipart"] = o.original_name
    elif isinstance(o, (FrameObject, ShapeObject, LineObject)):
        pass
    return d


def label_info(lab: Label, path: Optional[str] = None) -> dict:
    """Summary of a label as a JSON-able dict (tape, length, objects)."""
    from .render import DPI, _plan
    _p, length = _plan(lab, DPI)
    d = {"tape_mm": lab.tape_mm, "length_mm": _mm(length), "auto_length": lab.length is None,
         "title": lab.title, "objects": [object_info(o) for o in lab.objects]}
    if lab.raw_objects:
        d["unsupported_objects"] = len(lab.raw_objects)
    if path:
        d = {"path": str(path), **d}
    return d


def describe_info(info: dict) -> str:
    """Human-readable form of label_info()."""
    head = f"{info['tape_mm']} mm tape, length {info['length_mm']} mm ({'automatic' if info['auto_length'] else 'fixed'})"
    out = ([info["path"]] if info.get("path") else []) + [head]
    if info.get("title"):
        out.append(f"title: {info['title']}")
    for o in info["objects"]:
        what = o.get("text", o.get("data", o.get("image", o.get("clipart", ""))))
        what = what.replace("\n", " | ")
        extra = f" {o['symbology']}" if "symbology" in o else ""
        out.append(f"  {o['kind']}{extra} {o['name'] or '-'} at {o['x_mm']}/{o['y_mm']} mm, "
                   f"{o['width_mm']}x{o['height_mm']} mm" + (f": {what}" if what else ""))
    if info.get("unsupported_objects"):
        out.append(f"  ({info['unsupported_objects']} object(s) kept unchanged but not shown)")
    return "\n".join(out)


# ---------------------------------------------------------------- templates

def find_template(name: str):
    """Template by file name (without .lbx), title or index (1-based) in `all_templates()`."""
    from .templatedialog import all_templates
    tpls = all_templates()
    key = name.strip().lower()
    if key.endswith(".lbx"):
        key = key[:-4]
    for t in tpls:
        if t.path.stem.lower() == key:
            return t
    for t in tpls:
        if t.title.lower() == key:
            return t
    if key.isdigit() and 1 <= int(key) <= len(tpls):
        return tpls[int(key) - 1]
    raise ComposeError(f"Unknown template {name!r} (see: etikettor template list)")


def template_info(t) -> dict:
    return {"name": t.path.stem, "title": t.title, "description": t.description, "tape_mm": t.tape_mm,
            "builtin": t.builtin,
            "fields": [{"field": f.object, "label": f.label, "default": f.default} for f in t.fields]}


def fill_template(t, values: dict[str, str]) -> Label:
    """New label from template `t`; keys of `values` are field object names or labels (case-insensitive)."""
    keys = {}
    for f in t.fields:
        keys.setdefault(f.object.lower(), f.object)
        keys.setdefault(f.label.lower(), f.object)
    fill = {}
    for k, v in values.items():
        obj = keys.get(k.strip().lower())
        if obj is None:
            raise ComposeError(f"Template {t.path.stem!r} has no field {k!r} (fields: "
                               f"{', '.join(f.object for f in t.fields)})")
        fill[obj] = str(v).replace("\\n", "\n")
    return t.make_label(fill)


# ---------------------------------------------------------------- printing

def driver_available() -> bool:
    return bool(shutil.which("foomatic-rip")) and Path("/usr/lib/cups/driver/ptouch").exists()


def check_print(lab: Label, tape_mm: Optional[int], copies: int = 1,
                status: Optional[Callable] = None) -> Optional[str]:
    """Enforce the print rule before a real print. Raises PrintRefused; returns a note about the printer status
    (or None). `status` is a callable returning a printerstatus.PrinterStatus (e.g. query_status), or None to
    skip asking the printer (dry runs)."""
    if tape_mm is None:
        raise PrintRefused(f"Confirm the loaded tape width explicitly (this label is for {lab.tape_mm} mm tape).")
    if tape_mm != lab.tape_mm:
        raise PrintRefused(f"Confirmed tape {tape_mm} mm does not match the label ({lab.tape_mm} mm tape).")
    if not 1 <= int(copies) <= MAX_COPIES:
        raise PrintRefused(f"Copies must be 1-{MAX_COPIES}.")
    if status is None:
        return None
    from .printerstatus import PrinterStatusError
    try:
        st = status()
    except PrinterStatusError as e:
        return f"Printer not asked ({e}); relying on the confirmed tape width."
    if st.tape_mm is None:
        raise PrintRefused(f"The printer reports no usable tape: {st.summary()}")
    if st.tape_mm != lab.tape_mm:
        raise PrintRefused(f"The printer reports {st.tape_mm} mm tape, but the label is for {lab.tape_mm} mm tape.")
    return f"Printer reports {st.tape_mm} mm tape."


def dry_run_report(lab: Label, queue: str = "PT-P700", host: Optional[str] = None, copies: int = 1,
                   auto_cut: bool = True, chain: bool = False, mirror: bool = False) -> dict:
    """What a real print would do, without printing: the lp command and, if printer-driver-ptouch is installed,
    the result of running the driver offline (render.print_label(dry_run=True))."""
    from . import render
    opts = render.print_options(auto_cut=auto_cut, chain=chain, mirror=mirror)
    cmd = render.lp_command(lab, "<label.pdf>", render.page_size(lab), queue=queue, host=host, copies=copies,
                            opts=opts)
    out = {"dry_run": True, "printed": False, "tape_mm": lab.tape_mm, "copies": copies, "queue": queue,
           "options": opts, "command": cmd, "driver": None}
    if driver_available():
        out["driver"] = render.print_label(lab, queue=queue, host=host, dry_run=True, copies=copies,
                                           auto_cut=auto_cut, chain=chain, mirror=mirror)
    else:
        out["driver_note"] = "printer-driver-ptouch not installed: offline driver run skipped"
    return out
