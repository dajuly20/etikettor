# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo/Redo for the editor: snapshot-based commands on a QUndoStack (own code).

Every edit is recorded after the fact: the main window keeps a deep copy of the label as it was after the last
recorded edit (the "base"). When the label changes, ``describe_change(base, now)`` names the change and finds the
affected objects, and a ``SnapshotCommand(before=base, after=now)`` is pushed. Undo/redo copy a snapshot back
into the live label (the Label object itself keeps its identity, its objects are fresh copies).

Consecutive edits with the same merge key (same kind of change on the same selection, no mouse release or
selection change in between) merge into one command: a mouse drag or typing a word is one undo step.
"""
from __future__ import annotations

import copy
from dataclasses import fields
from typing import Callable, Optional

from PyQt5.QtWidgets import QUndoCommand

from .i18n import N_, _
from .model import Label

# Descriptions (English source, translated when the command is created)
MOVE = N_("Move")
RESIZE = N_("Resize")
EDIT_TEXT = N_("Edit text")
CHANGE_FONT = N_("Change font")
CHANGE_PROPS = N_("Change properties")
INSERT = N_("Insert object")
DELETE = N_("Delete object")
DELETE_N = N_("Delete {n} objects")
TAPE = N_("Change tape width")
LENGTH = N_("Change label length")
MARGINS = N_("Change margins")
LABEL = N_("Change label settings")
REPLACE_SYMBOLS = N_("Replace Brother symbols")

_TEXT_FIELDS = {"text", "datetime_format"}
_FONT_FIELDS = {"font", "runs"}
_TOL = 0.002          # pt


def snapshot(label: Label) -> Label:
    """Independent copy of the label (image bytes are immutable and shared)."""
    return copy.deepcopy(label)


def restore_into(label: Label, snap: Label) -> None:
    """Make `label` equal to `snap` without sharing mutable parts with it."""
    fresh = copy.deepcopy(snap)
    for f in fields(Label):
        setattr(label, f.name, getattr(fresh, f.name))


def _object_change(a, b) -> str:
    if type(a) is not type(b):
        return CHANGE_PROPS
    changed = {f.name for f in fields(a) if f.name != "box" and getattr(a, f.name) != getattr(b, f.name)}
    if changed & _TEXT_FIELDS:
        return EDIT_TEXT
    if changed and changed <= _FONT_FIELDS:
        return CHANGE_FONT
    if changed:
        return CHANGE_PROPS
    ba, bb = a.box, b.box
    # Toleranz: die Arbeitsfläche rundet Maße beim ersten Verschieben auf 1/1000 pt
    resized = abs(ba.width - bb.width) > _TOL or abs(ba.height - bb.height) > _TOL
    if resized:
        return RESIZE
    if (ba.x, ba.y) != (bb.x, bb.y):
        return MOVE
    return CHANGE_PROPS          # z. B. Sperre, Name, Drehung


def describe_change(before: Label, after: Label, selected: list[int]):
    """(description, merge kind or None, selection before, selection after) for the step before -> after.

    Descriptions are English source strings (translate with _()). Selections are object indices."""
    lb_changed = [f.name for f in fields(Label) if f.name not in ("objects", "raw_objects")
                  and getattr(before, f.name) != getattr(after, f.name)]
    sel = [i for i in selected if i < len(after.objects)]
    if "tape_mm" in lb_changed:
        return TAPE, None, sel, sel
    if lb_changed:
        if lb_changed == ["length"]:
            return LENGTH, LENGTH, sel, sel
        if lb_changed == ["margin_along"]:
            return MARGINS, MARGINS, sel, sel
        return LABEL, LABEL, sel, sel
    bo, ao = before.objects, after.objects
    if len(ao) > len(bo):
        i = next((n for n in range(len(bo)) if bo[n] != ao[n]), len(bo))
        return INSERT, None, [], list(range(i, i + len(ao) - len(bo)))
    if len(ao) < len(bo):
        deleted, j = [], 0
        for i, o in enumerate(bo):
            if j < len(ao) and ao[j] == o:
                j += 1
            else:
                deleted.append(i)
        return (DELETE if len(deleted) == 1 else DELETE_N), None, deleted, []
    changed = [i for i in range(len(bo)) if bo[i] != ao[i]]
    kinds = {_object_change(bo[i], ao[i]) for i in changed}
    desc = kinds.pop() if len(kinds) == 1 else CHANGE_PROPS
    return desc, desc, changed, changed


class SnapshotCommand(QUndoCommand):
    """One undoable step: label state before and after. The first redo() (from QUndoStack.push) does nothing,
    because the edit has already happened."""

    ID = 0x45544b          # same id for all: merging is decided by `key`

    def __init__(self, text: str, before: Label, after: Label, key, sel_before: list[int], sel_after: list[int],
                 apply: Callable[[Label, list[int]], None]):
        super().__init__(text)
        self.before, self.after = before, after
        self.key = key
        self.sel_before, self.sel_after = sel_before, sel_after
        self._apply = apply
        self._pushed = False

    def id(self) -> int:
        return self.ID

    def mergeWith(self, other: QUndoCommand) -> bool:
        if self.key is None or not isinstance(other, SnapshotCommand) or other.key != self.key:
            return False
        self.after = other.after
        self.sel_before = sorted(set(self.sel_before) | set(other.sel_before))
        self.sel_after = sorted(set(self.sel_after) | set(other.sel_after))
        if self.after == self.before:       # z. B. hin und zurück gezogen: Schritt entfällt
            self.setObsolete(True)
        return True

    def redo(self) -> None:
        if not self._pushed:
            self._pushed = True
            return
        self._apply(self.after, self.sel_after)

    def undo(self) -> None:
        self._apply(self.before, self.sel_before)


def make_command(before: Label, after: Label, selected: list[int], seq: int,
                 apply: Callable[[Label, list[int]], None], text: Optional[str] = None) -> SnapshotCommand:
    """Command for the step before -> after; `seq` separates merge groups (bumped on mouse release etc.)."""
    desc, kind, sb, sa = describe_change(before, after, selected)
    key = None if (kind is None or text) else (kind, tuple(selected), seq)
    label = _(text) if text else _(desc).format(n=len(sb))
    return SnapshotCommand(label, before, after, key, sb, sa, apply)
