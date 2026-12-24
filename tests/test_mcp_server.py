# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the MCP server (etikettor/mcp_server.py). Skipped if the MCP SDK (`mcp`) is not installed.

Nothing is ever printed: the printer status and the print function are fakes; the stdio round trip runs the
server with printing disabled and a missing printer device.

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_mcp_server     (needs: pip install mcp)
"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import mcp  # noqa: F401
    HAVE_MCP = True
except ImportError:
    HAVE_MCP = False

if not HAVE_MCP:
    raise unittest.SkipTest("MCP SDK not installed (pip install mcp)")

from PyQt5.QtCore import QSettings  # noqa: E402

_SETTINGS_DIR = tempfile.mkdtemp(prefix="etikettor-mcp-settings-")
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, _SETTINGS_DIR)   # not ~/.config
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _SETTINGS_DIR)

from etikettor import lbx, settings  # noqa: E402
from etikettor.compose import build_label  # noqa: E402
from etikettor.mcp_server import EtikettorTools, ToolError, build_server  # noqa: E402
from etikettor.printerstatus import DeviceNotFound, PrinterBusy, build_status, parse_status  # noqa: E402

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def status(width):
    return lambda: parse_status(build_status(width=width))


def no_printer():
    raise DeviceNotFound("no printer in tests")


class FakePrint:
    def __init__(self):
        self.calls = []

    def __call__(self, label, queue="PT-P700", host=None, dry_run=False, copies=1, auto_cut=True, chain=False,
                 mirror=False):
        self.calls.append(dict(tape=label.tape_mm, queue=queue, dry_run=dry_run, copies=copies))
        return "fake job"


class ToolsBase(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="etikettor-mcp-out-"))
        for k in settings.KEYS:
            settings.set_value(k, None)
        env = mock.patch.dict(os.environ, {settings.ENV_MCP_DIR: str(self.dir)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(settings.ENV_ALLOW_PRINT, None)
        self.fake = FakePrint()
        self.tools = EtikettorTools(status_fn=status(12), print_fn=self.fake)


class CreateAndRead(ToolsBase):
    def test_create_label(self):
        info, png = self.tools.create_label(12, ["Desk left"], emoji="🔌")
        self.assertTrue(png.startswith(PNG_MAGIC))
        p = Path(info["path"])
        self.assertEqual(p.parent, self.dir.resolve())
        self.assertTrue(p.exists() and Path(info["preview_png"]).exists())
        self.assertEqual(info["objects"][0]["text"], "🔌 Desk left")
        self.assertEqual(info["printer"]["tape_mm"], 12)
        self.assertTrue(info["printer"]["matches_label"])

    def test_printer_tape_differs_note(self):
        t = EtikettorTools(status_fn=status(24))
        info, _png = t.create_label(12, ["x"], path="x.lbx")
        self.assertFalse(info["printer"]["matches_label"])
        self.assertIn("24 mm", info["printer"]["note"])
        info, _png = EtikettorTools(status_fn=no_printer).create_label(12, ["y"], path="y.lbx")
        self.assertFalse(info["printer"]["accessible"])

    def test_write_restrictions(self):
        with self.assertRaises(ToolError):
            self.tools.create_label(12, ["x"], path="../escape.lbx")
        with self.assertRaises(ToolError):
            self.tools.create_label(12, ["x"], path="/tmp/elsewhere-etikettor.lbx")
        with self.assertRaises(ToolError):
            self.tools.create_label(12, ["x"], path="note.txt")
        self.tools.create_label(12, ["x"], path="sub/one.lbx")
        with self.assertRaises(ToolError):
            self.tools.create_label(12, ["x"], path="sub/one.lbx")            # no silent overwrite
        self.tools.create_label(12, ["y"], path="sub/one.lbx", overwrite=True)
        self.assertFalse(Path("/tmp/elsewhere-etikettor.lbx").exists())

    def test_read_restrictions(self):
        outside = Path(tempfile.mkdtemp(prefix="etikettor-mcp-ext-")) / "ext.lbx"
        lbx.save(build_label(24, ["External"]), outside)
        self.assertEqual(self.tools.label_info(str(outside))["tape_mm"], 24)      # absolute .lbx: allowed
        with self.assertRaises(ToolError):
            self.tools.label_info("../" + outside.name)
        with self.assertRaises(ToolError):
            self.tools.preview_label("/etc/passwd")
        info, png = self.tools.preview_label(str(outside))
        self.assertTrue(png.startswith(PNG_MAGIC))

    def test_templates_and_symbols(self):
        names = [t["name"] for t in self.tools.list_templates()]
        self.assertIn("qr-link-24mm", names)
        info, png = self.tools.fill_template("qr-link-24mm", {"Link": "https://example.org/a", "Caption": "Hi"})
        self.assertEqual(info["template"], "qr-link-24mm")
        self.assertEqual(info["tape_mm"], 24)
        with self.assertRaises(ToolError):
            self.tools.fill_template("nope", {})
        self.assertIn("🔌", [h["char"] for h in self.tools.search_symbols("plug")])

    def test_printer_status(self):
        st = self.tools.printer_status()
        self.assertTrue(st["accessible"])
        self.assertEqual((st["tape_mm"], st["media_type"]), (12, "laminated"))

        def busy():
            raise PrinterBusy("job active")
        st = EtikettorTools(status_fn=busy).printer_status()
        self.assertFalse(st["accessible"])
        self.assertTrue(st["busy"])


class PrintRules(ToolsBase):
    def setUp(self):
        super().setUp()
        info, _png = self.tools.create_label(12, ["Desk left"], emoji="🔌", path="desk.lbx")
        self.path = info["path"]

    def test_default_is_dry_run(self):
        with mock.patch("etikettor.compose.driver_available", lambda: False):
            rep = self.tools.print_label(self.path, 12)
        self.assertTrue(rep["dry_run"])
        self.assertFalse(rep["printed"])
        self.assertEqual(self.fake.calls, [])

    def test_blocked_by_setting(self):
        with self.assertRaises(ToolError) as cm:
            self.tools.print_label(self.path, 12, dry_run=False)
        self.assertIn("disabled", str(cm.exception))
        self.assertEqual(self.fake.calls, [])

    def test_allowed_by_setting(self):
        settings.set_value("mcp/allow_print", True)
        rep = self.tools.print_label(self.path, 12, copies=2, dry_run=False)
        self.assertTrue(rep["printed"])
        self.assertEqual(self.fake.calls, [dict(tape=12, queue="PT-P700", dry_run=False, copies=2)])

    def test_env_overrides_setting(self):
        settings.set_value("mcp/allow_print", True)
        with mock.patch.dict(os.environ, {settings.ENV_ALLOW_PRINT: "0"}):
            with self.assertRaises(ToolError):
                self.tools.print_label(self.path, 12, dry_run=False)
        settings.set_value("mcp/allow_print", False)
        with mock.patch.dict(os.environ, {settings.ENV_ALLOW_PRINT: "1"}):
            self.tools.print_label(self.path, 12, dry_run=False)
        self.assertEqual(len(self.fake.calls), 1)

    def test_tape_rules_when_allowed(self):
        settings.set_value("mcp/allow_print", True)
        with self.assertRaises(ToolError):
            self.tools.print_label(self.path, 24, dry_run=False)               # confirmation differs
        with self.assertRaises(ToolError):
            EtikettorTools(status_fn=status(24), print_fn=self.fake).print_label(self.path, 12, dry_run=False)
        with self.assertRaises(ToolError):
            self.tools.print_label(self.path, None, dry_run=False)
        self.assertEqual(self.fake.calls, [])
        rep = EtikettorTools(status_fn=no_printer, print_fn=self.fake).print_label(self.path, 12, dry_run=False)
        self.assertIn("Printer not asked", rep["printer"]["note"])
        self.assertEqual(len(self.fake.calls), 1)


class Server(ToolsBase):
    def test_tools_registered(self):
        server = build_server(self.tools)
        tools = asyncio.run(server.list_tools())
        names = {t.name for t in tools}
        self.assertEqual(names, {"create_label", "list_templates", "fill_template", "preview_label", "label_info",
                                 "search_symbols", "printer_status", "print_label"})
        desc = next(t.description for t in tools if t.name == "print_label")
        self.assertIn("explicit OK", desc)

    def test_stdio_round_trip(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        env = dict(os.environ, PYTHONPATH=str(ROOT), QT_QPA_PLATFORM="offscreen",
                   XDG_CONFIG_HOME=tempfile.mkdtemp(prefix="etikettor-mcp-xdg-"),
                   ETIKETTOR_MCP_DIR=str(self.dir), ETIKETTOR_MCP_ALLOW_PRINT="0",
                   ETIKETTOR_PRINTER_DEV="/nonexistent/etikettor-lp")
        params = StdioServerParameters(command=sys.executable, args=["-m", "etikettor.mcp_server"], env=env)

        async def session():
            with open(os.devnull, "w") as errlog:
                async with stdio_client(params, errlog=errlog) as (r, w):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        tools = await s.list_tools()
                        res = await s.call_tool("create_label", {"tape_mm": 12, "text_lines": ["Desk left"],
                                                                 "emoji": "🔌", "path": "rt.lbx"})
                        refused = await s.call_tool("print_label", {"path": "rt.lbx", "confirm_tape_mm": 12,
                                                                    "dry_run": False})
                        return tools, res, refused

        tools, res, refused = asyncio.run(asyncio.wait_for(session(), 60))
        self.assertIn("print_label", [t.name for t in tools.tools])
        self.assertEqual([c.type for c in res.content], ["text", "image"])
        info = json.loads(res.content[0].text)
        self.assertEqual(info["tape_mm"], 12)
        self.assertTrue((self.dir / "rt.lbx").exists())
        self.assertTrue(getattr(refused, "is_error", getattr(refused, "isError", False)))
        self.assertIn("disabled", refused.content[0].text)




class ParseHttp(unittest.TestCase):
    def test_values(self):
        from etikettor.mcp_server import parse_http
        self.assertEqual(parse_http("8790"), ("127.0.0.1", 8790))
        self.assertEqual(parse_http("0.0.0.0:8790"), ("0.0.0.0", 8790))
        for bad in ("", "x", "1.2.3.4:", "host:70000", "host:0"):
            with self.assertRaises(ValueError):
                parse_http(bad)


if __name__ == "__main__":
    unittest.main()
