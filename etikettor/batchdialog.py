# SPDX-License-Identifier: GPL-3.0-or-later
"""Dialog “Batch print from CSV …” (File menu and Database menu).

Template = the label in the editor. Choose a CSV file, see which columns fill which objects (warnings for columns
without a matching object), tick the rows to print (all / none), preview the current row, then “Print selected …”
opens the normal print dialog: the tape width must be confirmed there as for every print, nothing is pre-ticked.
The print dialog gets a small adapter as its render module: its preview shows all selected labels side by side,
its print function prints them with ``batch.print_batch`` (one job per row; the dialog's copies multiply the
copies of each row; Dry run never prints).
"""
from __future__ import annotations

import html
import os
from typing import Callable, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import batch as batchmod
from .barcodedialog import pil_to_pixmap
from .i18n import _
from .model import Label

PREVIEW_MAX_W, PREVIEW_MAX_H = 520, 150


class BatchPrintAdapter:
    """Stands in for the render module in PrintDialog: render() = selected rows side by side, print_label() =
    one job per selected row (copies = row copies × dialog copies)."""

    def __init__(self, batch: batchmod.Batch, rows: list[int], print_fn: Optional[Callable] = None):
        self.batch = batch
        self.rows = list(rows)
        self.print_fn = print_fn
        self.calls: list[dict] = []

    def render(self, _label: Label, *_a, **_kw):
        return batchmod.strip_image(self.batch, self.rows)

    def print_label(self, _label: Label, queue: str = "PT-P700", host: Optional[str] = None, dry_run: bool = False,
                    copies: int = 1, auto_cut: bool = True, chain: bool = False, mirror: bool = False) -> str:
        self.calls.append(dict(queue=queue, host=host, dry_run=dry_run, copies=copies, auto_cut=auto_cut,
                               chain=chain, mirror=mirror))
        lines = batchmod.print_batch(self.batch, self.rows, queue=queue, host=host, dry_run=dry_run, copies=copies,
                                     auto_cut=auto_cut, chain=chain, mirror=mirror, print_fn=self.print_fn)
        return _("{rows} row(s), {n} label(s)").format(
            rows=len(self.rows), n=self.batch.total_labels(self.rows, copies)) + "\n" + "\n".join(lines)


class BatchDialog(QDialog):
    """CSV rows -> labels from `template`. print_dialog_factory(render_module=…) builds the print dialog (the
    editor passes its make_print_dialog, so the tape confirmation stays linked to the label panel)."""

    def __init__(self, template: Label, parent=None, csv_path: Optional[str] = None,
                 print_dialog_factory: Optional[Callable] = None, print_fn: Optional[Callable] = None,
                 start_dir: Optional[str] = None):
        super().__init__(parent)
        self.setWindowTitle(_("Batch print from CSV"))
        self.resize(900, 620)
        self.template = template
        self.batch: Optional[batchmod.Batch] = None
        self.print_dialog_factory = print_dialog_factory
        self.print_fn = print_fn
        self.start_dir = start_dir or os.getcwd()
        self.last_print_dialog = None

        root = QVBoxLayout(self)
        names = batchmod.fillable_objects(template)
        info = QLabel(_("Template: the current label ({mm} mm tape). Fillable objects: {names}").format(
            mm=template.tape_mm, names=", ".join(names) or "–") + "<br><span style='color:#71717a'>"
            + _("The CSV header row names the objects (object name in the “More” tab); an optional column "
                "“copies” sets the copies per row.") + "</span>")
        info.setWordWrap(True)
        root.addWidget(info)

        row = QHBoxLayout()
        row.addWidget(QLabel(_("CSV file:")))
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        row.addWidget(self.path_edit, 1)
        self.btn_choose = QPushButton(_("Choose …"))
        self.btn_choose.clicked.connect(self.choose_csv)
        row.addWidget(self.btn_choose)
        root.addLayout(row)

        self.mapping_label = QLabel()
        self.mapping_label.setWordWrap(True)
        self.mapping_label.setTextFormat(Qt.RichText)
        root.addWidget(self.mapping_label)

        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.currentCellChanged.connect(lambda *_a: self.update_preview())
        self.table.itemChanged.connect(lambda *_a: self._update_count())
        tl.addWidget(self.table, 1)
        sel = QHBoxLayout()
        self.btn_all = QPushButton(_("Select all"))
        self.btn_all.clicked.connect(lambda: self.set_all_checked(True))
        self.btn_none = QPushButton(_("Select none"))
        self.btn_none.clicked.connect(lambda: self.set_all_checked(False))
        sel.addWidget(self.btn_all)
        sel.addWidget(self.btn_none)
        sel.addStretch(1)
        self.count_label = QLabel()
        sel.addWidget(self.count_label)
        tl.addLayout(sel)
        split.addWidget(top)

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(QLabel(_("Preview of the current row:")))
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(90)
        self.preview.setStyleSheet("background: white; border: 1px solid #d4d4d8;")
        bl.addWidget(self.preview, 1)
        split.addWidget(bottom)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

        bar = QHBoxLayout()
        bar.addStretch(1)
        self.btn_print = QPushButton(_("Print selected …"))
        self.btn_print.clicked.connect(self.print_selected)
        self.btn_close = QPushButton(_("Close"))
        self.btn_close.clicked.connect(self.reject)
        bar.addWidget(self.btn_print)
        bar.addWidget(self.btn_close)
        root.addLayout(bar)

        if csv_path:
            self.load_csv(csv_path)
        else:
            self._show_mapping()
            self._update_count()

    # ---- loading
    def choose_csv(self) -> None:
        p, _filter = QFileDialog.getOpenFileName(self, _("Choose CSV file"), self.start_dir,
                                                 _("CSV files (*.csv *.tsv *.txt);;All files (*)"))
        if p:
            self.load_csv(p)

    def load_csv(self, path: str) -> bool:
        try:
            data = batchmod.read_csv(path)
        except Exception as e:
            self.batch = None
            self.path_edit.setText(path)
            self.mapping_label.setText("<span style='color:#b91c1c'>{}</span>".format(html.escape(
                _("Error: {kind}: {message}").format(kind=type(e).__name__, message=e))))
            self._fill_table()
            return False
        self.start_dir = os.path.dirname(os.path.abspath(path))
        self.path_edit.setText(path)
        self.batch = batchmod.Batch(self.template, data)
        self._show_mapping()
        self._fill_table()
        return True

    def _show_mapping(self) -> None:
        b = self.batch
        if b is None:
            self.mapping_label.setText(_("No CSV file loaded."))
            return
        parts = []
        if b.mapping.matched:
            parts.append(_("Columns → objects: {pairs}").format(pairs=", ".join(
                html.escape(c if c == o else f"{c} → {o}") for c, o in b.mapping.matched.items())))
        if b.mapping.copies_column:
            parts.append(_("Copies per row from column “{col}”.").format(col=html.escape(b.mapping.copies_column)))
        if b.mapping.unfilled:
            parts.append(_("Objects without a column keep the template text: {names}").format(
                names=html.escape(", ".join(b.mapping.unfilled))))
        for w in b.warnings:
            parts.append("<span style='color:#b45309'>⚠ {}</span>".format(html.escape(w)))
        parts.append(_("{n} row(s)").format(n=len(b)))
        self.mapping_label.setText("<br>".join(parts))

    def _fill_table(self) -> None:
        self.table.blockSignals(True)
        self.table.clear()
        b = self.batch
        cols = b.data.columns if b else []
        self.table.setColumnCount(len(cols) + 1)
        self.table.setHorizontalHeaderLabels([_("Print")] + cols)
        self.table.setRowCount(len(b) if b else 0)
        for r in range(len(b) if b else 0):
            chk = QTableWidgetItem(str(r + 1))
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked)
            self.table.setItem(r, 0, chk)
            for c, col in enumerate(cols, start=1):
                val = b.data.rows[r].get(col, "")
                it = QTableWidgetItem(val.replace("\n", " ⏎ "))
                it.setToolTip(val)
                if col not in b.mapping.matched and col != b.mapping.copies_column:
                    it.setForeground(Qt.gray)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        self.table.blockSignals(False)
        if self.table.rowCount():
            self.table.setCurrentCell(0, 0)
        self.update_preview()
        self._update_count()

    # ---- selection
    def row_count(self) -> int:
        return self.table.rowCount()

    def selected_rows(self) -> list[int]:
        return [r for r in range(self.table.rowCount())
                if self.table.item(r, 0) is not None and self.table.item(r, 0).checkState() == Qt.Checked]

    def set_row_checked(self, row: int, on: bool) -> None:
        it = self.table.item(row, 0)
        if it is not None:
            it.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def set_all_checked(self, on: bool) -> None:
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            self.set_row_checked(r, on)
        self.table.blockSignals(False)
        self._update_count()

    def _update_count(self) -> None:
        rows = self.selected_rows()
        n = self.batch.total_labels(rows) if self.batch and rows else 0
        self.count_label.setText(_("{rows} of {total} row(s) selected, {n} label(s)").format(
            rows=len(rows), total=self.table.rowCount(), n=n))
        self.btn_print.setEnabled(bool(rows) and self.batch is not None and bool(self.batch.mapping.matched))

    # ---- preview
    def current_row(self) -> int:
        return self.table.currentRow()

    def update_preview(self) -> None:
        r = self.current_row()
        if self.batch is None or not (0 <= r < len(self.batch)):
            self.preview.clear()
            return
        try:
            from . import render
            img = render.render(self.batch.label(r))
            scale = min(1.0, PREVIEW_MAX_W / max(1, img.width), PREVIEW_MAX_H / max(1, img.height))
            if img.height * scale < 60:
                scale = min(2.0, 60 / max(1, img.height), PREVIEW_MAX_W / max(1, img.width))
            self.preview.setPixmap(pil_to_pixmap(img, scale, smooth=scale < 1))
        except Exception as e:  # e.g. a QR code with too much data
            self.preview.setText(_("Rendering error: {error}").format(error=e))

    # ---- printing
    def make_print_dialog(self):
        """Print dialog for the selected rows (not executed; for tests and print_selected)."""
        rows = self.selected_rows()
        if self.batch is None or not rows:
            return None
        adapter = BatchPrintAdapter(self.batch, rows, self.print_fn)
        if self.print_dialog_factory is not None:
            dlg = self.print_dialog_factory(render_module=adapter)
        else:
            from .printdialog import PrintDialog
            dlg = PrintDialog(self.template, self, render_module=adapter)
        dlg.setWindowTitle(_("Print – batch ({rows} row(s))").format(rows=len(rows)))

        def count_text(*_a) -> None:
            dlg.count_label.setText(_("Rows: {rows}, labels: {n}").format(
                rows=len(rows), n=f"<b>{self.batch.total_labels(rows, dlg.copies.value())}</b>"))
        dlg.copies.setToolTip(_("Multiplies the copies of every row"))
        dlg.copies.valueChanged.connect(count_text)
        count_text()
        dlg.batch_adapter = adapter
        self.last_print_dialog = dlg
        return dlg

    def print_selected(self) -> None:
        dlg = self.make_print_dialog()
        if dlg is not None:
            dlg.exec_()
