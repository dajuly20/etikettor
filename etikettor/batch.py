# SPDX-License-Identifier: GPL-3.0-or-later
"""Batch printing from CSV (“Seriendruck”): one label per CSV row, filled from a template label.

The CSV header names objects of the template label (the object name, ``pt:expanded@objectName``, shown in the
“More” tab): a text object gets its text replaced, a barcode/QR object its data, exactly like a field of
*New from template* (``templatedialog.apply_fields``, including the re-measuring of auto-length texts). The optional
special column ``copies`` sets the number of copies of that row. Any other column is reported as a warning and
ignored.

CSV: delimiter ``,`` ``;`` or tab (detected), UTF-8 with or without BOM (fallback: Windows-1252), quoted fields may
contain line breaks (→ multi-line text). Empty rows are skipped.

Printing: one CUPS job per row (``render.print_label`` with the row's copies). A single multi-page job is not used:
``print_label`` builds a one-page PDF with one job-wide ``PageSize``, and the rows of a batch usually have different
lengths (auto-length texts). With *Chain printing* the printer does not feed and cut after every job, which saves
tape between the rows. ``dry_run=True`` runs the printer driver offline for every row and prints nothing.

    data = read_csv("samples/batch-qr-links.csv")
    tpl = lbx.load("etikettor/templates/qr-link-24mm.lbx")
    write_previews(tpl, data, "out/")                 # out/001-Example.png, …
    print_batch(tpl, data, dry_run=True)

No Qt widgets here; the dialog is ``batchdialog.py``, the command line ``main()`` below.
"""
from __future__ import annotations

import argparse
import copy
import csv
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from .i18n import _
from .model import BarcodeObject, Label, TextObject

COPIES_COLUMN = "copies"
MAX_COPIES = 200
DELIMITERS = ",;\t"


# ---------------------------------------------------------------- CSV

@dataclass
class CsvData:
    columns: list[str]                       # header, stripped
    rows: list[dict[str, str]]               # one dict per non-empty data row (column -> cell)
    delimiter: str = ","
    warnings: list[str] = field(default_factory=list)


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _sniff_delimiter(text: str) -> str:
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=DELIMITERS).delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        counts = {d: first.count(d) for d in DELIMITERS}
        best = max(counts, key=counts.get)
        return best if counts[best] else ","


def parse_csv(text: str) -> CsvData:
    """CSV text -> CsvData (header row + rows as dicts)."""
    text = text.lstrip("﻿")
    delim = _sniff_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    header: Optional[list[str]] = None
    data = CsvData([], [], delim)
    for rec in reader:
        if not any(c.strip() for c in rec):
            continue                                    # empty line
        if header is None:
            header = [c.strip() for c in rec]
            seen = set()
            for c in header:
                if not c:
                    data.warnings.append(_("Column without a name in the header row is ignored."))
                elif c in seen:
                    data.warnings.append(_("Column “{name}” appears twice, only the first one is used.").format(
                        name=c))
                seen.add(c)
            data.columns = [c for i, c in enumerate(header) if c and c not in header[:i]]
            continue
        row: dict[str, str] = {}
        for i, c in enumerate(header):
            if c and c not in row:
                row[c] = rec[i] if i < len(rec) else ""
        data.rows.append(row)
    return data


def read_csv(path) -> CsvData:
    return parse_csv(_decode(Path(path).read_bytes()))


# ---------------------------------------------------------------- mapping

def fillable_objects(label: Label) -> dict[str, str]:
    """Object names that a column can fill -> kind ("text" / "barcode"). Same rule as user templates."""
    out: dict[str, str] = {}
    for o in label.objects:
        name = o.box.name
        if not name or name in out:
            continue
        if isinstance(o, TextObject) and not o.datetime_format:
            out[name] = "text"
        elif isinstance(o, BarcodeObject):
            out[name] = "barcode"
    return out


def is_copies_column(col: str) -> bool:
    return col.strip().lower() == COPIES_COLUMN


@dataclass
class Mapping:
    matched: dict[str, str]                  # column -> object name
    kinds: dict[str, str]                    # object name -> "text" / "barcode"
    unknown: list[str]                       # columns that match no object (warning)
    unfilled: list[str]                      # fillable objects without a column (keep the template text)
    copies_column: Optional[str] = None

    @property
    def warnings(self) -> list[str]:
        out = []
        if self.unknown:
            out.append(_("Columns without a matching object (ignored): {cols}").format(
                cols=", ".join(self.unknown)))
        if not self.matched:
            out.append(_("No column matches an object name of the label."))
        return out


def map_columns(label: Label, columns: Sequence[str]) -> Mapping:
    """Columns -> object names: exact name first, then case-insensitive."""
    kinds = fillable_objects(label)
    lower = {}
    for name in kinds:
        lower.setdefault(name.lower(), name)
    matched, unknown, copies_col = {}, [], None
    for col in columns:
        if is_copies_column(col) and col not in kinds:
            copies_col = copies_col or col
        elif col in kinds:
            matched[col] = col
        elif col.lower() in lower:
            matched[col] = lower[col.lower()]
        else:
            unknown.append(col)
    used = set(matched.values())
    return Mapping(matched, kinds, unknown, [n for n in kinds if n not in used], copies_col)


def row_copies(row: dict[str, str], mapping: Mapping) -> int:
    """Copies of one row (copies column, 1..200; empty or invalid -> 1)."""
    if not mapping.copies_column:
        return 1
    v = (row.get(mapping.copies_column) or "").strip()
    try:
        n = int(float(v.replace(",", "."))) if v else 1
    except ValueError:
        return 1
    return max(1, min(MAX_COPIES, n))


def make_label(template: Label, row: dict[str, str], mapping: Optional[Mapping] = None) -> Label:
    """New Label from `template` with the row's values filled in (template is not changed)."""
    from .templatedialog import apply_fields
    mapping = mapping or map_columns(template, list(row))
    lab = copy.deepcopy(template)
    lab.revision = 0
    apply_fields(lab, {obj: row.get(col, "") for col, obj in mapping.matched.items()})
    return lab


# ---------------------------------------------------------------- batch

class Batch:
    """Template + CSV data + column mapping. Row indices are 0-based positions in data.rows."""

    def __init__(self, template: Label, data: CsvData):
        self.template = template
        self.data = data
        self.mapping = map_columns(template, data.columns)

    @classmethod
    def from_files(cls, template_path, csv_path) -> "Batch":
        from . import lbx
        return cls(lbx.load(template_path), read_csv(csv_path))

    @property
    def warnings(self) -> list[str]:
        return self.data.warnings + self.mapping.warnings

    def __len__(self) -> int:
        return len(self.data.rows)

    def _rows(self, rows: Optional[Iterable[int]]) -> list[int]:
        return list(range(len(self))) if rows is None else [i for i in rows if 0 <= i < len(self)]

    def label(self, i: int) -> Label:
        return make_label(self.template, self.data.rows[i], self.mapping)

    def copies(self, i: int) -> int:
        return row_copies(self.data.rows[i], self.mapping)

    def title(self, i: int) -> str:
        """Short name of a row: its first non-empty cell."""
        row = self.data.rows[i]
        for c in self.data.columns:
            if not is_copies_column(c) and (row.get(c) or "").strip():
                return row[c].strip()
        return ""

    def labels(self, rows: Optional[Iterable[int]] = None) -> list[Label]:
        return [self.label(i) for i in self._rows(rows)]

    def render(self, rows: Optional[Iterable[int]] = None, dpi: Optional[int] = None) -> list:
        from . import render
        return [render.render(self.label(i), dpi or render.DPI) for i in self._rows(rows)]

    def total_labels(self, rows: Optional[Iterable[int]] = None, multiplier: int = 1) -> int:
        return sum(self.copies(i) for i in self._rows(rows)) * max(1, multiplier)


def safe_filename(text: str, limit: int = 40) -> str:
    s = re.sub(r"[^\w\-.]+", "_", text.strip(), flags=re.UNICODE).strip("._")
    return s[:limit].rstrip("._") or "label"


def write_previews(batch: Batch, outdir, rows: Optional[Iterable[int]] = None) -> list[Path]:
    """One PNG per row (180 dpi, exact print image): NNN-<first column>.png. Returns the paths."""
    from . import render
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    width = max(3, len(str(len(batch))))
    for i in batch._rows(rows):
        p = out / f"{i + 1:0{width}d}-{safe_filename(batch.title(i))}.png"
        render.export_png(batch.label(i), p)
        paths.append(p)
    return paths


def strip_image(batch: Batch, rows: Optional[Iterable[int]] = None, gap: int = 12):
    """All rows side by side (as on the tape), separated by a dashed cut line; for previews. PIL image mode L."""
    from PIL import Image, ImageDraw
    imgs = batch.render(rows)
    if not imgs:
        return Image.new("L", (1, 1), 255)
    h = max(im.height for im in imgs)
    w = sum(im.width for im in imgs) + gap * (len(imgs) - 1)
    out = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(out)
    x = 0
    for n, im in enumerate(imgs):
        out.paste(im.convert("L"), (x, 0))
        x += im.width
        if n < len(imgs) - 1:
            cx = x + gap // 2
            for y in range(0, h, 6):
                d.line([(cx, y), (cx, min(h - 1, y + 2))], fill=140)
            x += gap
    return out


def print_batch(batch: Batch, rows: Optional[Iterable[int]] = None, *, queue: str = "PT-P700",
                host: Optional[str] = None, dry_run: bool = False, copies: int = 1, auto_cut: bool = True,
                chain: bool = False, mirror: bool = False, print_fn: Optional[Callable] = None) -> list[str]:
    """Print the rows: one job per row with (row copies × `copies`). Returns one result line per row.

    dry_run=True never prints (printer driver offline). Real printing is only meant to be called after the tape
    width was confirmed (print dialog / --tape on the command line)."""
    if print_fn is None:
        from .render import print_label as print_fn
    out = []
    for i in batch._rows(rows):
        n = batch.copies(i) * max(1, int(copies))
        res = print_fn(batch.label(i), queue=queue, host=host, dry_run=dry_run, copies=n, auto_cut=auto_cut,
                       chain=chain, mirror=mirror)
        out.append(f"{i + 1}: {res}")
    return out


# ---------------------------------------------------------------- command line

USAGE = """\
etikettor [file.lbx]
       etikettor COMMAND …   (new, template, preview, info, print, status, symbols, config; COMMAND --help)
       etikettor --batch TEMPLATE.lbx DATA.csv --preview OUTDIR
       etikettor --batch TEMPLATE.lbx DATA.csv --print --tape 12|24 [--queue Q] [--dry-run]
       etikettor --install-desktop | --uninstall-desktop
       (from the source folder: python3 etikettor.py … or python3 -m etikettor …)"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="etikettor", usage=USAGE,
        description=_("Label editor for Brother P-touch .lbx files. Without options the editor opens "
                      "(optionally with a .lbx file)."),
        epilog=_("Batch printing: the CSV header names objects of the template label (text objects get their "
                 "text, barcode/QR objects their data); an optional column “copies” sets the copies per row. "
                 "Real printing needs --tape with the tape width of the template (confirm the loaded tape)."))
    p.add_argument("file", nargs="?", help=_("label file to open in the editor"))
    p.add_argument("--batch", nargs=2, metavar=("TEMPLATE", "CSV"),
                   help=_("batch mode: fill TEMPLATE.lbx once per CSV row"))
    p.add_argument("--preview", metavar="OUTDIR", help=_("write one PNG per row into OUTDIR"))
    p.add_argument("--print", dest="do_print", action="store_true", help=_("print one label per row"))
    p.add_argument("--queue", default="PT-P700", help=_("CUPS queue (default: %(default)s)"))
    p.add_argument("--dry-run", action="store_true", help=_("run the printer driver offline, print nothing"))
    p.add_argument("--tape", type=int, choices=(12, 24),
                   help=_("loaded tape width in mm; required for real printing, must match the template"))
    p.add_argument("--chain", action="store_true", help=_("chain printing (no feed and cut after each job)"))
    p.add_argument("--no-cut", action="store_true", help=_("no auto cut between copies"))
    p.add_argument("--install-desktop", action="store_true",
                   help=_("add the menu entry, icons and the .lbx file type for the current user (no root)"))
    p.add_argument("--uninstall-desktop", action="store_true", help=_("remove the menu entry again"))
    return p


def wants_cli(argv: Sequence[str]) -> bool:
    """True if the command line asks for the CLI (batch mode or help) instead of the editor."""
    return any(a in ("-h", "--help", "--batch", "--install-desktop", "--uninstall-desktop")
               or a.startswith("--batch=") for a in argv)


def main(argv: Optional[Sequence[str]] = None, out=None, err=None) -> int:
    """Command line entry (argv without the program name). Exit code 0 ok, 1 error, 2 usage / refused."""
    from . import settings
    settings.ensure_core_app()
    out = out or sys.stdout
    err = err or sys.stderr
    parser = build_parser()
    try:
        args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as e:
        return int(e.code or 0)
    if args.install_desktop or args.uninstall_desktop:
        from . import desktop
        say = lambda text: print(text, file=out)  # noqa: E731
        return desktop.uninstall(say=say) if args.uninstall_desktop else desktop.install(say=say)
    if not args.batch:
        parser.print_usage(err)
        return 2
    if not args.preview and not args.do_print:
        print(_("Nothing to do: give --preview OUTDIR and/or --print."), file=err)
        return 2
    tpl_path, csv_path = args.batch
    try:
        batch = Batch.from_files(tpl_path, csv_path)
    except Exception as e:
        print(_("Error: {kind}: {message}").format(kind=type(e).__name__, message=e), file=err)
        return 1
    for w in batch.warnings:
        print(_("Warning: {text}").format(text=w), file=err)
    if not len(batch):
        print(_("The CSV file has no data rows."), file=err)
        return 1
    mm = batch.template.tape_mm
    if args.do_print and not args.dry_run and args.tape is None:
        print(_("Refusing to print: confirm the loaded tape with --tape {mm} (the template is for {mm} mm tape), "
                "or use --dry-run.").format(mm=mm), file=err)
        return 2
    if args.do_print and args.tape is not None and args.tape != mm:
        print(_("Refusing to print: --tape {tape} does not match the template ({mm} mm tape).").format(
            tape=args.tape, mm=mm), file=err)
        return 2
    try:
        if args.preview:
            paths = write_previews(batch, args.preview)
            print(_("{n} preview(s) written to {dir}").format(n=len(paths), dir=args.preview), file=out)
        if args.do_print:
            for line in print_batch(batch, queue=args.queue, dry_run=args.dry_run, auto_cut=not args.no_cut,
                                    chain=args.chain):
                print(line, file=out)
            done = _("Dry run (nothing printed): {n} label(s)") if args.dry_run else _("Printed: {n} label(s)")
            print(done.format(n=batch.total_labels()), file=out)
    except Exception as e:
        print(_("Error: {kind}: {message}").format(kind=type(e).__name__, message=e), file=err)
        return 1
    return 0
