# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line for creating, inspecting and printing labels without the editor window (no QApplication).

    etikettor new --tape 12 --emoji 🔌 --text "Desk left" -o desk.lbx --preview desk.png
    etikettor template list | show NAME | fill NAME --set field=value … -o out.lbx [--preview out.png]
    etikettor preview FILE.lbx -o out.png [--scale N]
    etikettor info FILE.lbx [--json]
    etikettor print FILE.lbx --tape 12|24 [--queue Q] [--copies N] [--dry-run] [--no-cut]
    etikettor status [--queue Q] [--json]
    etikettor symbols search WORD [--json]
    etikettor config list | get KEY | set KEY VALUE | unset KEY   (settings shared with the editor and MCP server)

Subcommands are used only when the first argument is one of SUBCOMMANDS (and not an existing file); everything
else (``etikettor [file.lbx]``, ``--batch``) works as before. Texts here are English and not translated.

Exit codes: 0 ok, 1 error (file, printer, driver), 2 usage error, 3 print refused by the print rule.

Print rule: ``print`` needs ``--tape`` with the loaded tape width every time; it must match the label, and if the
printer can be asked (USB status) and reports another tape, printing is refused. Preview is the default action:
``new`` and ``template fill`` never print.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

SUBCOMMANDS = ("new", "template", "preview", "info", "print", "status", "symbols", "config")

EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3


def is_subcommand(argv: Sequence[str]) -> bool:
    """True if argv (without program name) starts with a CLI subcommand (and that is not an existing file)."""
    return bool(argv) and argv[0] in SUBCOMMANDS and not os.path.isfile(argv[0])


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)


def _dump(obj, out) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2), file=out)


def _write_outputs(lab, out_path: Optional[str], preview: Optional[str], scale: int = 1) -> dict:
    from . import lbx
    res = {}
    if out_path:
        if not out_path.lower().endswith(".lbx"):
            raise ValueError(f"Output file must end in .lbx: {out_path}")
        lbx.save(lab, out_path)
        res["path"] = str(out_path)
    if preview:
        res["preview"] = str(write_preview(lab, preview, scale))
    return res


def write_preview(lab, path, scale: int = 1) -> Path:
    """PNG of the exact print image (180 dpi); scale > 1 enlarges it (nearest neighbour, for viewing)."""
    from PIL import Image
    from . import render
    img = render.render(lab)
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    path = Path(path)
    img.save(path, dpi=(render.DPI * max(1, scale),) * 2)
    return path


# ---------------------------------------------------------------- commands

def cmd_new(a, out) -> int:
    from .compose import build_label, label_info
    lab = build_label(a.tape, a.text or (), emoji=a.emoji, qr=a.qr, code128=a.code128, image=a.image, font=a.font,
                      size=a.size, bold=a.bold, align=a.align, length_mm=a.length)
    res = _write_outputs(lab, a.output, a.preview)
    info = label_info(lab, res.get("path"))
    if a.json:
        _dump({**info, **res}, out)
    else:
        print(f"Saved {res['path']} ({lab.tape_mm} mm tape, {info['length_mm']} mm long)", file=out)
        if "preview" in res:
            print(f"Preview: {res['preview']}", file=out)
    return EXIT_OK


def cmd_template(a, out) -> int:
    from .compose import fill_template, find_template, label_info, template_info
    from .templatedialog import all_templates
    if a.tcmd == "list":
        infos = [template_info(t) for t in all_templates()]
        if a.json:
            _dump(infos, out)
        else:
            for t in infos:
                kind = "built-in" if t["builtin"] else "user"
                fields = ", ".join(f["field"] for f in t["fields"])
                print(f"{t['name']:<18} {t['tape_mm']:>2} mm  {kind:<8} {t['title']}  [{fields}]", file=out)
        return EXIT_OK
    t = find_template(a.name)
    if a.tcmd == "show":
        info = template_info(t)
        if a.json:
            _dump(info, out)
        else:
            print(f"{info['name']}: {info['title']} ({info['tape_mm']} mm tape)", file=out)
            if info["description"]:
                print(f"  {info['description']}", file=out)
            for f in info["fields"]:
                print(f"  --set {f['field']}=…   ({f['label']}, default: {f['default']!r})", file=out)
        return EXIT_OK
    # fill
    values = {}
    for item in a.set or ():
        if "=" not in item:
            raise ValueError(f"--set needs field=value, got {item!r}")
        k, v = item.split("=", 1)
        values[k] = v
    lab = fill_template(t, values)
    res = _write_outputs(lab, a.output, a.preview)
    if a.json:
        _dump({**label_info(lab, res.get("path")), **res}, out)
    else:
        print(f"Saved {res['path']} from template {t.path.stem} ({lab.tape_mm} mm tape)", file=out)
        if "preview" in res:
            print(f"Preview: {res['preview']}", file=out)
    return EXIT_OK


def cmd_preview(a, out) -> int:
    from . import lbx
    if a.scale < 1 or a.scale > 10:
        raise ValueError("--scale must be 1-10")
    lab = lbx.load(a.file)
    p = write_preview(lab, a.output, a.scale)
    print(f"Preview: {p}", file=out)
    return EXIT_OK


def cmd_info(a, out) -> int:
    from . import lbx
    from .compose import describe_info, label_info
    info = label_info(lbx.load(a.file), a.file)
    if a.json:
        _dump(info, out)
    else:
        print(describe_info(info), file=out)
    return EXIT_OK


def _status_fn(queue: Optional[str], dev: Optional[str] = None):
    from .printerstatus import query_status
    return lambda: query_status(dev, queue)


def _print_defaults(a) -> None:
    from . import settings
    if not a.queue:
        a.queue = settings.default_queue()
    a.auto_cut = settings.auto_cut_default() if a.cut is None else a.cut


def cmd_print(a, out, status_fn=None) -> int:
    from . import lbx, render
    from .compose import check_print, dry_run_report
    _print_defaults(a)
    lab = lbx.load(a.file)
    note = check_print(lab, a.tape, a.copies,
                       None if a.dry_run else (status_fn or _status_fn(a.queue, a.dev)))
    if a.dry_run:
        rep = dry_run_report(lab, queue=a.queue, host=a.host, copies=a.copies, auto_cut=a.auto_cut,
                             chain=a.chain)
        if a.json:
            _dump(rep, out)
        else:
            import shlex
            print("Dry run, nothing printed.", file=out)
            print("Would run: " + shlex.join(rep["command"]), file=out)
            print(rep["driver"] and f"Driver (offline): {rep['driver']}" or rep.get("driver_note", ""), file=out)
        return EXIT_OK
    if note:
        print(note, file=sys.stderr)
    res = render.print_label(lab, queue=a.queue, host=a.host, dry_run=False, copies=a.copies, auto_cut=a.auto_cut,
                             chain=a.chain)
    if a.json:
        _dump({"printed": True, "tape_mm": lab.tape_mm, "copies": a.copies, "queue": a.queue, "lp": res}, out)
    else:
        print(f"Printed {a.copies} label(s) on {lab.tape_mm} mm tape: {res}", file=out)
    return EXIT_OK


def cmd_status(a, out) -> int:
    from .printerstatus import PermissionDenied, PrinterStatusError, describe, query_status
    from .settings import default_queue
    try:
        st = query_status(a.dev, a.queue or default_queue(), a.timeout)
    except PermissionDenied as e:
        msg = f"{e} {PermissionDenied.hint}"
        if a.json:
            _dump({"ok": False, "error": msg}, out)
        else:
            print(msg, file=sys.stderr)
        return EXIT_ERROR
    except PrinterStatusError as e:
        if a.json:
            _dump({"ok": False, "error": str(e)}, out)
        else:
            print(str(e), file=sys.stderr)
        return EXIT_ERROR
    if a.json:
        _dump(status_dict(st), out)
    else:
        print(describe(st), file=out)
    return EXIT_OK


def status_dict(st) -> dict:
    return {"ok": st.ok, "summary": st.summary(), "tape_mm": st.tape_mm, "model": st.model,
            "media_type": st.media_type, "tape_colour": st.tape_colour, "text_colour": st.text_colour,
            "errors": st.errors, "device": st.device}


def cmd_symbols(a, out) -> int:
    from .symbols import search
    hits = search(" ".join(a.query))[: a.limit]
    if a.json:
        _dump([{"char": c, "name": n} for c, n in hits], out)
    else:
        for c, n in hits:
            print(f"{c}\t{n}", file=out)
    return EXIT_OK if hits else EXIT_ERROR


# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="etikettor", description="Create, inspect and print Brother P-touch .lbx labels from the "
                "command line. Without a subcommand, 'etikettor [file.lbx]' opens the editor.",
                epilog="Exit codes: 0 ok, 1 error, 2 usage error, 3 print refused (tape width not confirmed or "
                       "different). Nothing prints unless you run 'print' with --tape.")
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND", parser_class=_Parser)
    sub.required = True

    n = sub.add_parser("new", help="create a label with a simple layout",
                       description="Create a label: [image] [QR] [emoji] [text lines] [Code 128], left to right, "
                                   "each as high as the print area, automatic length. With one text line the emoji "
                                   "is put in front of the text ('🔌 Desk left').")
    n.add_argument("--tape", type=int, choices=(12, 24), required=True, help="tape width in mm")
    n.add_argument("--text", action="append", metavar="TEXT",
                   help="a text line (repeat for more lines; '\\n' also starts a new line)")
    n.add_argument("--emoji", metavar="CHAR", help="leading emoji/symbol, or a word to look up (e.g. plug)")
    n.add_argument("--qr", metavar="DATA", help="QR code with DATA, left of the text")
    n.add_argument("--code128", metavar="DATA", help="Code 128 barcode with DATA, right of the text")
    n.add_argument("--image", metavar="PATH", help="image (PNG/JPG/BMP) at the start, as high as the tape")
    n.add_argument("--font", default="Helsinki", help="font name as in P-touch Editor (default: %(default)s; "
                   "Impact = condensed bold)")
    n.add_argument("--size", type=float, metavar="PT", help="font size in pt (default: fill the tape height)")
    n.add_argument("--bold", action="store_true", help="bold text")
    n.add_argument("--align", choices=("left", "center", "right"), default="left", help="text alignment")
    n.add_argument("--length", type=float, metavar="MM", help="fixed label length in mm (default: automatic)")
    n.add_argument("-o", "--output", required=True, metavar="OUT.lbx", help="label file to write")
    n.add_argument("--preview", metavar="OUT.png", help="also write a PNG preview (exact print image)")
    n.add_argument("--json", action="store_true", help="print the result as JSON")

    t = sub.add_parser("template", help="list, show and fill templates",
                       description="Built-in templates and your own (File > Save as template in the editor).")
    tsub = t.add_subparsers(dest="tcmd", metavar="ACTION", parser_class=_Parser)
    tsub.required = True
    tl = tsub.add_parser("list", help="list templates")
    tl.add_argument("--json", action="store_true")
    ts = tsub.add_parser("show", help="show the fields of a template")
    ts.add_argument("name", help="template name (file name without .lbx, title or number)")
    ts.add_argument("--json", action="store_true")
    tf = tsub.add_parser("fill", help="create a label from a template")
    tf.add_argument("name", help="template name (file name without .lbx, title or number)")
    tf.add_argument("--set", action="append", metavar="FIELD=VALUE",
                    help="field value (repeat; FIELD = field or label name; missing fields keep the sample)")
    tf.add_argument("-o", "--output", required=True, metavar="OUT.lbx")
    tf.add_argument("--preview", metavar="OUT.png")
    tf.add_argument("--json", action="store_true")

    pv = sub.add_parser("preview", help="render a label to PNG (exact print image, 180 dpi)")
    pv.add_argument("file", metavar="FILE.lbx")
    pv.add_argument("-o", "--output", required=True, metavar="OUT.png")
    pv.add_argument("--scale", type=int, default=1, metavar="N", help="enlarge N times for viewing (1-10)")

    i = sub.add_parser("info", help="show tape, length and objects of a label")
    i.add_argument("file", metavar="FILE.lbx")
    i.add_argument("--json", action="store_true")

    pr = sub.add_parser("print", help="print a label (needs --tape every time)",
                        description="Print through CUPS (printer-driver-ptouch). --tape must name the loaded tape "
                                    "width and match the label; if the printer can be asked over USB and reports "
                                    "another tape, printing is refused. --dry-run prints nothing: it shows the lp "
                                    "command and runs the driver offline.")
    pr.add_argument("file", metavar="FILE.lbx")
    pr.add_argument("--tape", type=int, choices=(12, 24), help="loaded tape width in mm (required, confirm it)")
    pr.add_argument("--queue", help="CUPS queue (default: setting print/default_queue, PT-P700)")
    pr.add_argument("--host", help="CUPS server (lp -h)")
    pr.add_argument("--dev", help="printer USB device for the tape check (default: auto-detect)")
    pr.add_argument("--copies", type=int, default=1, metavar="N", help="number of labels (1-200)")
    pr.add_argument("--dry-run", action="store_true", help="print nothing; show what would be done")
    pr.add_argument("--cut", dest="cut", action="store_true", default=None,
                    help="auto cut between copies (default: setting print/auto_cut, on)")
    pr.add_argument("--no-cut", dest="cut", action="store_false", help="no auto cut between copies")
    pr.add_argument("--chain", action="store_true", help="chain printing (no feed and cut after the job)")
    pr.add_argument("--json", action="store_true")

    s = sub.add_parser("status", help="ask the printer which tape is loaded (USB, never prints)")
    s.add_argument("--queue", help="CUPS queue to check for active jobs (default: setting print/default_queue)")
    s.add_argument("--dev", help="printer device (default: auto-detect /dev/usb/lp*)")
    s.add_argument("--timeout", type=float, default=3.0, help="seconds to wait (default: %(default)s)")
    s.add_argument("--json", action="store_true")

    sy = sub.add_parser("symbols", help="search the symbol/emoji library")
    sysub = sy.add_subparsers(dest="scmd", metavar="ACTION", parser_class=_Parser)
    sysub.required = True
    ss = sysub.add_parser("search", help="find symbols by name, character or U+code")
    ss.add_argument("query", nargs="+", metavar="WORD")
    ss.add_argument("--limit", type=int, default=30, help="at most N results (default: %(default)s)")
    ss.add_argument("--json", action="store_true")

    c = sub.add_parser("config", help="show or change settings (shared with the editor and the MCP server)",
                       description="Settings live in QSettings(etikettor) (~/.config/etikettor/etikettor.conf), "
                                   "the same store the editor's Preferences dialog uses.")
    csub = c.add_subparsers(dest="ccmd", metavar="ACTION", parser_class=_Parser)
    csub.required = True
    cl = csub.add_parser("list", help="all settings with their values")
    cl.add_argument("--json", action="store_true")
    cg = csub.add_parser("get", help="value of one setting")
    cg.add_argument("key")
    cg.add_argument("--json", action="store_true")
    cs = csub.add_parser("set", help="change a setting (yes/no settings: on/off)")
    cs.add_argument("key")
    cs.add_argument("value")
    cu = csub.add_parser("unset", help="reset a setting to its default")
    cu.add_argument("key")
    return p


def cmd_config(a, out) -> int:
    from . import settings
    if a.ccmd == "list":
        vals = settings.all_values()
        if a.json:
            _dump({"file": settings.file_path(), "settings": vals}, out)
        else:
            print(f"# {settings.file_path()}", file=out)
            for k, st in settings.KEYS.items():
                mark = "" if settings.is_set(k) else "   (default)"
                print(f"{k} = {_fmt_setting(vals[k])}{mark}    # {st.help}", file=out)
            allowed, source = settings.mcp_print_allowed()
            print(f"# MCP printing effectively {'allowed' if allowed else 'off'} ({source}); "
                  f"MCP output folder: {settings.mcp_output_dir()}", file=out)
        return EXIT_OK
    try:
        if a.ccmd == "get":
            v = settings.get(a.key)
            print(json.dumps(v) if a.json else _fmt_setting(v), file=out)
        elif a.ccmd == "set":
            settings.set_value(a.key, settings.parse(a.key, a.value))
            print(f"{a.key} = {_fmt_setting(settings.get(a.key))}", file=out)
        else:                                   # unset
            settings.set_value(a.key, None)
            print(f"{a.key} = {_fmt_setting(settings.get(a.key))}   (default)", file=out)
    except KeyError as e:
        print(f"Error: {e.args[0]}", file=sys.stderr)
        return EXIT_USAGE
    return EXIT_OK


def _fmt_setting(v) -> str:
    return ("on" if v else "off") if isinstance(v, bool) else str(v)


COMMANDS = {"new": cmd_new, "template": cmd_template, "preview": cmd_preview, "info": cmd_info, "print": cmd_print,
            "status": cmd_status, "symbols": cmd_symbols, "config": cmd_config}


def main(argv: Optional[Sequence[str]] = None, out=None) -> int:
    """Entry point (argv without the program name). Returns the exit code."""
    # not at import time: __main__ imports this module for the editor too, whose window would stay invisible
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from .compose import ComposeError, PrintRefused
    out = out or sys.stdout
    try:
        a = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as e:
        return int(e.code or 0) if isinstance(e.code, int) or e.code is None else EXIT_USAGE
    try:
        return COMMANDS[a.cmd](a, out)
    except PrintRefused as e:
        print(f"Refusing to print: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except ComposeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return EXIT_USAGE
    except Exception as e:                          # file not found, broken .lbx, driver, lp …
        print(f"Error: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
