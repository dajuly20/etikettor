# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit → Preferences …: settings shared by the editor, the command line and the MCP server (settings.py).

Sections: General (UI language), Printing (default CUPS queue, auto cut default, printer device for the tape
check), MCP (allow printing via MCP, output folder, command to register the server). Saved on OK.
"""
from __future__ import annotations

import os
from typing import Optional, Sequence

from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                             QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from . import i18n, settings
from .i18n import _

MCP_JSON = '{"mcpServers": {"etikettor": {"command": "python3", "args": ["-m", "etikettor.mcp_server"]}}}'


class SettingsDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, queues: Sequence[str] = ()):
        super().__init__(parent)
        self.setWindowTitle(_("Preferences"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)

        # General
        g = QGroupBox(_("General"))
        f = QFormLayout(g)
        self.language = QComboBox()
        self.language.addItem(_("System default"), "")
        for code in i18n.available_languages():
            self.language.addItem(i18n.LANGUAGE_NAMES.get(code, code), code)
        f.addRow(_("Language:"), self.language)
        f.addRow("", QLabel(_("A new language applies after restarting Etikettor.")))
        lay.addWidget(g)

        # Printing
        g = QGroupBox(_("Printing"))
        f = QFormLayout(g)
        self.queue = QComboBox()
        self.queue.setEditable(True)
        for q in queues:
            self.queue.addItem(q)
        self.queue.setToolTip(_("CUPS queue used by default (command line, MCP server, editor)"))
        f.addRow(_("Default printer queue:"), self.queue)
        self.auto_cut = QCheckBox(_("Auto cut between labels (default)"))
        f.addRow("", self.auto_cut)
        self.device = QLineEdit()
        self.device.setPlaceholderText(_("automatic (/dev/usb/lp*)"))
        self.device.setToolTip(_("USB device used to ask the printer which tape is loaded"))
        f.addRow(_("Printer device:"), self.device)
        lay.addWidget(g)

        # MCP
        g = QGroupBox(_("MCP server (AI assistants)"))
        v = QVBoxLayout(g)
        self.allow_print = QCheckBox(_("Allow printing via MCP"))
        v.addWidget(self.allow_print)
        warn = QLabel(_("When this is on, an AI assistant connected through the MCP server can print real labels. "
                        "It still has to confirm the tape width, and printing is refused if the printer reports "
                        "another tape. Off: only previews and dry runs."))
        warn.setWordWrap(True)
        warn.setStyleSheet("color: #8a5a00")
        v.addWidget(warn)
        env = os.environ.get(settings.ENV_ALLOW_PRINT)
        self.env_note = QLabel(_("Overridden by the environment variable {name}={value}.").format(
            name=settings.ENV_ALLOW_PRINT, value=env) if env else "")
        self.env_note.setVisible(bool(env))
        v.addWidget(self.env_note)
        row = QHBoxLayout()
        self.output_dir = QLineEdit()
        self.output_dir.setPlaceholderText(str(settings.documents_dir() / "Etikettor"))
        btn = QPushButton(_("Choose …"))
        btn.clicked.connect(self.choose_dir)
        row.addWidget(self.output_dir, 1)
        row.addWidget(btn)
        f = QFormLayout()
        f.addRow(_("Output folder:"), row)
        v.addLayout(f)
        v.addWidget(QLabel(_("Register the server with Claude Code (or use the JSON in other clients):")))
        self.command = QPlainTextEdit(f"python3 -m etikettor.mcp_server  # needs: pip install mcp\n"
                                      f"claude mcp add etikettor -- python3 -m etikettor.mcp_server\n{MCP_JSON}")
        self.command.setReadOnly(True)
        self.command.setMaximumHeight(80)
        v.addWidget(self.command)
        lay.addWidget(g)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.load()

    def load(self) -> None:
        i = self.language.findData(i18n.saved_language() or "")
        self.language.setCurrentIndex(max(0, i))
        self.queue.setCurrentText(settings.default_queue())
        self.auto_cut.setChecked(settings.auto_cut_default())
        self.device.setText(settings.printer_device() or "")
        self.allow_print.setChecked(bool(settings.get("mcp/allow_print")))
        self.output_dir.setText(str(settings.get("mcp/output_dir") or ""))

    def save(self) -> None:
        i18n.save_language(self.language.currentData() or None)
        settings.set_value("print/default_queue", self.queue.currentText().strip() or None)
        settings.set_value("print/auto_cut", self.auto_cut.isChecked())
        settings.set_value("printer/device", self.device.text().strip() or None)
        settings.set_value("mcp/allow_print", self.allow_print.isChecked())
        settings.set_value("mcp/output_dir", self.output_dir.text().strip() or None)

    def choose_dir(self) -> None:
        start = self.output_dir.text().strip() or str(settings.mcp_output_dir())
        d = QFileDialog.getExistingDirectory(self, _("Output folder for MCP labels"), start)
        if d:
            self.output_dir.setText(d)

    def accept(self) -> None:
        self.save()
        super().accept()
