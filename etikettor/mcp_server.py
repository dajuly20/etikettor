# SPDX-License-Identifier: GPL-3.0-or-later
"""MCP server for Etikettor (stdio or HTTP): lets an AI assistant create, preview and (only if allowed) print labels.

Start:   python3 -m etikettor.mcp_server                      (stdio, started by the client)
         python3 -m etikettor.mcp_server --http 127.0.0.1:8790  (streamable HTTP at http://HOST:PORT/mcp, e.g. in
                                                              Docker; env ETIKETTOR_MCP_HTTP does the same)
Needs the official MCP Python SDK (optional dependency):  pip install "etikettor[mcp]"  (or: pip install mcp)

Register with Claude Code:   claude mcp add etikettor -- python3 -m etikettor.mcp_server
                       HTTP: claude mcp add --transport http etikettor http://127.0.0.1:8790/mcp
Claude Desktop (claude_desktop_config.json):
    {"mcpServers": {"etikettor": {"command": "python3", "args": ["-m", "etikettor.mcp_server"]}}}

Tools (thin wrappers over compose.py, the same functions the command line uses):
    create_label, list_templates, fill_template, preview_label, label_info, search_symbols, printer_status,
    print_label

Safety:
- Files are written only inside the output folder (env ETIKETTOR_MCP_DIR > setting mcp/output_dir > documents
  folder/Etikettor); relative paths are relative to it, nothing outside it is written, existing files are only
  replaced with overwrite=true. Reading: .lbx files in that folder or any absolute path to a .lbx file.
- print_label defaults to dry_run=true. A real print needs ALL of: printing via MCP allowed (setting
  mcp/allow_print, editor: Edit > Preferences > MCP, or `etikettor config set mcp/allow_print on`; env
  ETIKETTOR_MCP_ALLOW_PRINT=1/0 overrides it), dry_run=false, confirm_tape_mm equal to the label's tape width,
  and, if the printer status can be read, the loaded tape equal to the label's tape.
- The printer status is read only while CUPS has no active job (printerstatus.query_status refuses otherwise).

The tool logic is in EtikettorTools (no MCP import), so it can be tested without the SDK.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SERVER_NAME = "etikettor"
INSTALL_HINT = 'The MCP server needs the MCP Python SDK: pip install "etikettor[mcp]"  (or: pip install mcp)'
REGISTER_COMMAND = "claude mcp add etikettor -- python3 -m etikettor.mcp_server"
STATUS_TIMEOUT = 2.5

PRINT_DESCRIPTION = (
    "Print a saved .lbx label on the Brother P-touch printer via CUPS. dry_run defaults to true (nothing is "
    "printed, the result shows the command and driver check). BEFORE calling with dry_run=false you MUST: "
    "1) show the user the preview image of exactly this label (preview_label), 2) ask which tape width is loaded "
    "(12 or 24 mm) and get the user's explicit OK to print, in this conversation, for this print. Pass that "
    "width as confirm_tape_mm; never guess or reuse an earlier confirmation. Printing is refused if the width does "
    "not match the label, if the printer reports another tape, or if printing via MCP is disabled by the user "
    "(setting 'Allow printing via MCP', off by default; tell the user how to enable it instead of retrying).")


class ToolError(Exception):
    """User-facing error of a tool (becomes an MCP error result)."""


def _slug(text: str, limit: int = 32) -> str:
    s = re.sub(r"[^\w\-]+", "-", text.strip(), flags=re.UNICODE).strip("-_").lower()
    return s[:limit].rstrip("-_") or "label"


def _png_bytes(lab) -> bytes:
    from . import render
    buf = io.BytesIO()
    render.render(lab).save(buf, "PNG", dpi=(render.DPI, render.DPI))
    return buf.getvalue()


class EtikettorTools:
    """The tools as plain methods. Results: (dict, png bytes or None). Hooks for tests: status_fn (returns a
    printerstatus.PrinterStatus or raises PrinterStatusError), print_fn (render.print_label signature)."""

    def __init__(self, status_fn: Optional[Callable] = None, print_fn: Optional[Callable] = None,
                 output_dir: Optional[Path] = None):
        self.status_fn = status_fn
        self.print_fn = print_fn
        self._output_dir = output_dir

    # ------------------------------------------------------------ paths
    def output_dir(self) -> Path:
        from . import settings
        d = Path(self._output_dir or settings.mcp_output_dir()).expanduser()
        d.mkdir(parents=True, exist_ok=True)
        return d.resolve()

    def write_path(self, path: Optional[str], stem: str, overwrite: bool = False) -> Path:
        """Target .lbx inside the output folder (relative to it unless absolute; absolute must be inside too)."""
        root = self.output_dir()
        if not path:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            base = f"{_slug(stem)}-{stamp}"
            p, n = root / f"{base}.lbx", 2
            while p.exists():
                p, n = root / f"{base}-{n}.lbx", n + 1
            return p
        p = Path(path).expanduser()
        p = (p if p.is_absolute() else root / p).resolve()
        if p.suffix.lower() != ".lbx":
            raise ToolError(f"Label files must end in .lbx: {path}")
        if root != p.parent and root not in p.parents:
            raise ToolError(f"Writing is only allowed inside the output folder {root} (got {p}).")
        if p.exists() and not overwrite:
            raise ToolError(f"{p} exists; pass overwrite=true to replace it or choose another name.")
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def read_path(self, path: str) -> Path:
        """A .lbx to read: relative = inside the output folder; absolute = any existing .lbx file."""
        if not path:
            raise ToolError("No path given.")
        root = self.output_dir()
        given = Path(path).expanduser()
        p = (given if given.is_absolute() else root / given).resolve()
        if p.suffix.lower() != ".lbx":
            raise ToolError(f"Only .lbx label files can be read: {path}")
        if not given.is_absolute() and root not in p.parents:
            raise ToolError(f"Relative paths must stay inside the output folder {root}.")
        if not p.is_file():
            raise ToolError(f"No such label file: {p}")
        return p

    def _load(self, path: str):
        from . import lbx
        p = self.read_path(path)
        try:
            return p, lbx.load(p)
        except Exception as e:
            raise ToolError(f"Cannot read {p}: {type(e).__name__}: {e}") from e

    # ------------------------------------------------------------ printer
    def _query(self):
        if self.status_fn is not None:
            return self.status_fn()
        from . import settings
        from .printerstatus import query_status
        return query_status(None, settings.default_queue(), STATUS_TIMEOUT)

    def printer_status(self, queue: Optional[str] = None) -> dict:
        """Loaded tape and printer state; never raises for printer problems."""
        from .printerstatus import PermissionDenied, PrinterBusy, PrinterStatusError
        try:
            if self.status_fn is not None:
                st = self.status_fn()
            else:
                from . import settings
                from .printerstatus import query_status
                st = query_status(None, queue or settings.default_queue(), STATUS_TIMEOUT)
        except PermissionDenied as e:
            return {"accessible": False, "error": f"{e} {PermissionDenied.hint}", "tape_mm": None}
        except PrinterBusy as e:
            return {"accessible": False, "busy": True, "error": str(e), "tape_mm": None}
        except PrinterStatusError as e:
            return {"accessible": False, "error": str(e), "tape_mm": None}
        return {"accessible": True, "ok": st.ok, "summary": st.summary(), "tape_mm": st.tape_mm,
                "media_width_mm": st.media_width_mm, "media_type": st.media_type, "tape_colour": st.tape_colour,
                "text_colour": st.text_colour, "errors": st.errors, "model": st.model, "device": st.device}

    def _printer_note(self, lab) -> dict:
        """Current printer tape for create/fill results, with a clear note if it differs from the label."""
        st = self.printer_status()
        out = {"accessible": st.get("accessible", False), "tape_mm": st.get("tape_mm")}
        if not out["accessible"]:
            out["note"] = f"Printer status not readable: {st.get('error')}"
        elif st.get("tape_mm") is None:
            out["note"] = f"The printer reports no usable tape ({st.get('summary')})."
        elif st["tape_mm"] != lab.tape_mm:
            out["matches_label"] = False
            out["note"] = (f"WARNING: the printer has {st['tape_mm']} mm tape loaded, but this label is for "
                           f"{lab.tape_mm} mm tape. Change the tape or create the label for {st['tape_mm']} mm.")
        else:
            out["matches_label"] = True
            out["note"] = f"The printer has {st['tape_mm']} mm tape loaded, matching the label."
        return out

    # ------------------------------------------------------------ tools
    def _save(self, lab, path, stem, overwrite) -> tuple[dict, bytes]:
        from . import lbx
        from .compose import label_info
        p = self.write_path(path, stem, overwrite)
        lbx.save(lab, p)
        png = _png_bytes(lab)
        preview = p.with_suffix(".png")
        preview.write_bytes(png)
        info = label_info(lab, str(p))
        info["preview_png"] = str(preview)
        info["printer"] = self._printer_note(lab)
        return info, png

    def create_label(self, tape_mm: int, text_lines: Optional[list[str]] = None, emoji: Optional[str] = None,
                     qr: Optional[str] = None, code128: Optional[str] = None, path: Optional[str] = None,
                     bold: bool = False, align: str = "left", length_mm: Optional[float] = None,
                     font_size: Optional[float] = None, overwrite: bool = False) -> tuple[dict, bytes]:
        from .compose import ComposeError, build_label
        try:
            lab = build_label(int(tape_mm), text_lines or [], emoji=emoji, qr=qr, code128=code128, bold=bold,
                              align=align, length_mm=length_mm, size=font_size)
        except ComposeError as e:
            raise ToolError(str(e)) from e
        stem = " ".join(text_lines or []) or emoji or qr or code128 or "label"
        return self._save(lab, path, stem, overwrite)

    def list_templates(self) -> list[dict]:
        from .compose import template_info
        from .templatedialog import all_templates
        return [template_info(t) for t in all_templates()]

    def fill_template(self, name: str, fields: Optional[dict] = None, path: Optional[str] = None,
                      overwrite: bool = False) -> tuple[dict, bytes]:
        from .compose import ComposeError, fill_template, find_template
        try:
            t = find_template(name)
            lab = fill_template(t, {str(k): str(v) for k, v in (fields or {}).items()})
        except ComposeError as e:
            raise ToolError(str(e)) from e
        stem = next((str(v) for v in (fields or {}).values() if str(v).strip()), t.path.stem)
        info, png = self._save(lab, path, stem, overwrite)
        info["template"] = t.path.stem
        return info, png

    def preview_label(self, path: str) -> tuple[dict, bytes]:
        p, lab = self._load(path)
        return {"path": str(p), "tape_mm": lab.tape_mm}, _png_bytes(lab)

    def label_info(self, path: str) -> dict:
        from .compose import label_info
        p, lab = self._load(path)
        return label_info(lab, str(p))

    def search_symbols(self, query: str, limit: int = 20) -> list[dict]:
        from .symbols import search
        return [{"char": c, "name": n} for c, n in search(query)[: max(1, min(int(limit), 100))]]

    def print_label(self, path: str, confirm_tape_mm: int, queue: Optional[str] = None, copies: int = 1,
                    dry_run: bool = True) -> dict:
        from . import settings
        from .compose import PrintRefused, check_print, dry_run_report
        p, lab = self._load(path)
        queue = queue or settings.default_queue()
        auto_cut = settings.auto_cut_default()
        copies = int(copies)
        if not dry_run:
            allowed, source = settings.mcp_print_allowed()
            if not allowed:
                raise ToolError("Printing via MCP is disabled (" + source + "). The user can enable it in the "
                                "editor (Edit > Preferences > MCP > Allow printing via MCP) or with "
                                "'etikettor config set mcp/allow_print on'. Nothing was printed; a dry run "
                                "(dry_run=true) is still possible.")
        status = None if dry_run else self._query
        try:
            note = check_print(lab, int(confirm_tape_mm) if confirm_tape_mm is not None else None, copies, status)
        except PrintRefused as e:
            raise ToolError(f"Refusing to print: {e} Nothing was printed.") from e
        if dry_run:
            rep = dry_run_report(lab, queue=queue, copies=copies, auto_cut=auto_cut)
            rep["path"] = str(p)
            rep["printer"] = self._printer_note(lab)
            rep["note"] = ("Dry run: nothing was printed. For a real print show the preview to the user, get their "
                           "explicit OK and the loaded tape width, then call again with dry_run=false.")
            return rep
        fn = self.print_fn
        if fn is None:
            from .render import print_label as fn
        res = fn(lab, queue=queue, dry_run=False, copies=copies, auto_cut=auto_cut)
        return {"printed": True, "path": str(p), "tape_mm": lab.tape_mm, "copies": copies, "queue": queue,
                "printer": {"note": note}, "lp": res}


# ---------------------------------------------------------------- MCP wiring

def _sdk():
    """(ServerClass, ImageClass, ToolErrorClass) from the installed SDK: mcp 2.x MCPServer or mcp 1.x FastMCP."""
    try:
        from mcp.server.mcpserver import Image, MCPServer
        from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
        return MCPServer, Image, SdkToolError
    except ImportError:
        pass
    try:
        from mcp.server.fastmcp import FastMCP, Image
        from mcp.server.fastmcp.exceptions import ToolError as SdkToolError
        return FastMCP, Image, SdkToolError
    except ImportError as e:
        raise ImportError(INSTALL_HINT) from e


def build_server(tools: Optional[EtikettorTools] = None):
    Server, Image, SdkToolError = _sdk()
    t = tools or EtikettorTools()
    server = Server(SERVER_NAME, instructions=(
        "Create Brother P-touch labels (.lbx) for 12 or 24 mm tape. Always show the preview image to the user. "
        "Never print without the user's explicit OK and their confirmation of the loaded tape width."))

    def _with_image(info: dict, png: Optional[bytes]):
        out = [json.dumps(info, ensure_ascii=False, indent=2)]
        if png:
            out.append(Image(data=png, format="png"))
        return out

    def _call(fn, *a, **kw):
        """Run a tool; errors reach the client with their message (SDK ToolError)."""
        try:
            return fn(*a, **kw)
        except ToolError as e:
            raise SdkToolError(str(e)) from e
        except Exception as e:
            raise SdkToolError(f"{type(e).__name__}: {e}") from e

    @server.tool(name="create_label", description=(
        "Create a label and save it as .lbx in the Etikettor output folder; returns path, summary, the current "
        "printer tape and a PNG preview (show it to the user). Layout left to right: [QR] [emoji] [text lines] "
        "[Code 128]. With one text line the emoji goes in front of the text (convention: '🔌 Desk left'). "
        "tape_mm: 12 or 24. emoji may be a character or a word (e.g. 'plug'). path: optional file name inside the "
        "output folder."))
    def create_label(tape_mm: int, text_lines: Optional[list[str]] = None, emoji: Optional[str] = None,
                     qr: Optional[str] = None, code128: Optional[str] = None, path: Optional[str] = None,
                     bold: bool = False, align: str = "left", length_mm: Optional[float] = None,
                     font_size: Optional[float] = None, overwrite: bool = False):
        return _with_image(*_call(t.create_label, tape_mm, text_lines, emoji, qr, code128, path, bold, align,
                                  length_mm, font_size, overwrite))

    @server.tool(name="list_templates", description="List label templates (built-in and the user's) with their "
                 "tape width and fillable fields.")
    def list_templates():
        return json.dumps(_call(t.list_templates), ensure_ascii=False, indent=2)

    @server.tool(name="fill_template", description=(
        "Create a label from a template (name from list_templates; fields: {field or label: value}); saves .lbx "
        "in the output folder, returns path, summary, current printer tape and a PNG preview (show it)."))
    def fill_template(name: str, fields: Optional[dict[str, str]] = None, path: Optional[str] = None,
                      overwrite: bool = False):
        return _with_image(*_call(t.fill_template, name, fields, path, overwrite))

    @server.tool(name="preview_label", description="Render a .lbx label as PNG (exact 180 dpi print image). "
                 "path: file in the output folder or an absolute path to a .lbx file.")
    def preview_label(path: str):
        return _with_image(*_call(t.preview_label, path))

    @server.tool(name="label_info", description="Tape width, length and objects of a .lbx label.")
    def label_info(path: str):
        return json.dumps(_call(t.label_info, path), ensure_ascii=False, indent=2)

    @server.tool(name="search_symbols", description="Search the emoji/symbol library by English or German name, "
                 "character or U+code; use the char as emoji in create_label.")
    def search_symbols(query: str, limit: int = 20):
        return json.dumps(_call(t.search_symbols, query, limit), ensure_ascii=False)

    @server.tool(name="printer_status", description=(
        "Ask the printer over USB which tape is loaded (width, media type, colours, errors) and whether the "
        "device is accessible. Never prints; not asked while a CUPS job is active."))
    def printer_status(queue: Optional[str] = None):
        return json.dumps(_call(t.printer_status, queue), ensure_ascii=False, indent=2)

    @server.tool(name="print_label", description=PRINT_DESCRIPTION)
    def print_label(path: str, confirm_tape_mm: int, queue: Optional[str] = None, copies: int = 1,
                    dry_run: bool = True):
        return json.dumps(_call(t.print_label, path, confirm_tape_mm, queue, copies, dry_run),
                          ensure_ascii=False, indent=2)

    return server


def main(argv: Optional[list[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    http = os.environ.get("ETIKETTOR_MCP_HTTP", "")
    if args and args[0] == "--http":
        if len(args) < 2:
            print("--http needs [HOST:]PORT, e.g. --http 127.0.0.1:8790", file=sys.stderr)
            return 2
        http = args[1]
    try:
        host, port = parse_http(http) if http else (None, None)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    try:
        server = build_server()
    except ImportError as e:
        print(str(e), file=sys.stderr)
        return 1
    if host is None:
        server.run("stdio")
    elif hasattr(getattr(server, "settings", None), "host"):    # mcp 1.x FastMCP: host/port are settings
        server.settings.host, server.settings.port = host, port
        server.run("streamable-http")
    else:                                                     # mcp 2.x MCPServer: run() arguments
        server.run("streamable-http", host=host, port=port)
    return 0


def parse_http(value: str) -> tuple[str, int]:
    """'8790' -> ('127.0.0.1', 8790); '0.0.0.0:8790' -> ('0.0.0.0', 8790). Default host is loopback only."""
    host, _, port = value.rpartition(":")
    if not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"Invalid --http value {value!r}: expected [HOST:]PORT, e.g. 127.0.0.1:8790")
    return host or "127.0.0.1", int(port)


if __name__ == "__main__":
    sys.exit(main())
