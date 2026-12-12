# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""A field that takes a key: click it, press the key (or the response pad's button).

The experimenter's windows are Qt; the session's window is PsychoPy's (pyglet),
in another process, and names keys its own way. :func:`chord_from_qt` turns a Qt
key press into the chord the session will receive (``core/keys.py``: ``ctrl+5``,
``num_3``, ``f9``), from a table read out of pyglet's and PsychoPy's sources --
and refuses, with a sentence for the experimenter, the presses that wouldn't
arrive the same on every system.

:class:`KeyField` is the widget: a read-only line that shows the chord as people
read it (``Ctrl+5``) and announces a new one with :attr:`KeyField.chord_changed`
or a refused press with :attr:`KeyField.refused`.
"""

from __future__ import annotations

import sys

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtWidgets import QLineEdit

from ..core.keys import Chord, parse_chord

_K = Qt.Key
_M = Qt.KeyboardModifier

# Keys that are only modifiers or locks: a chord isn't complete with them alone.
_NOT_YET = frozenset({_K.Key_Shift, _K.Key_Control, _K.Key_Alt, _K.Key_Meta, _K.Key_AltGr,
                      _K.Key_CapsLock, _K.Key_NumLock, _K.Key_ScrollLock, _K.Key_Super_L, _K.Key_Super_R,
                      _K.Key_Hyper_L, _K.Key_Hyper_R, _K.Key_unknown})

_ARROWS = {_K.Key_Left: "left", _K.Key_Right: "right", _K.Key_Up: "up", _K.Key_Down: "down"}
_MOVEMENT = {_K.Key_Insert: "insert", _K.Key_Delete: "delete", _K.Key_Home: "home", _K.Key_End: "end",
             _K.Key_PageUp: "pageup", _K.Key_PageDown: "pagedown"}
_PLAIN = {_K.Key_Space: "space", _K.Key_Return: "return", _K.Key_Backspace: "backspace",
          _K.Key_Escape: "escape",          # (named so that it is refused for what it is: the quit key)
          _K.Key_Comma: "comma", _K.Key_Period: "period", _K.Key_Slash: "slash",
          _K.Key_Semicolon: "semicolon", _K.Key_Apostrophe: "apostrophe",
          _K.Key_BracketLeft: "bracketleft", _K.Key_BracketRight: "bracketright",
          _K.Key_Backslash: "backslash", _K.Key_Minus: "minus", _K.Key_Equal: "equal",
          _K.Key_QuoteLeft: "quoteleft"}
_KEYPAD_OPERATORS = {_K.Key_Plus: "num_add", _K.Key_Minus: "num_subtract", _K.Key_Asterisk: "num_multiply",
                     _K.Key_Slash: "num_divide", _K.Key_Period: "num_decimal"}

_NUM_LOCK = "Turn Num Lock on to use the numeric keypad's keys."
_OTHER_LAYOUT = ("That key can't be used. If the keyboard is set to another language, switch it to "
                 "an English layout, here and for the sessions.")


def _modifiers(modifiers: Qt.KeyboardModifier, platform: str) -> list[str]:
    """Ctrl / Alt / Shift as the session names them (ValueError for one it can't take)."""
    if modifiers & _M.GroupSwitchModifier:
        raise ValueError("AltGr can't be used: it changes what the key is.")
    mac = platform == "darwin"
    # On a Mac, Qt calls the Command key Control and the Control key Meta.
    control, system = (_M.MetaModifier, _M.ControlModifier) if mac else (_M.ControlModifier, _M.MetaModifier)
    if modifiers & system:
        raise ValueError(f"The {'Command' if mac else 'Windows'} key can't be used: it belongs to the "
                         "system. Use Ctrl, Alt or Shift.")
    return [name for name, flag in (("ctrl", control), ("alt", _M.AltModifier), ("shift", _M.ShiftModifier))
            if modifiers & flag]


def _key_name(key: int, keypad: bool, shift: bool, platform: str) -> str:
    """The session's name for a Qt key (ValueError, with a sentence, for one it can't take)."""
    if key in _ARROWS:
        if keypad and platform != "darwin":       # (a Mac flags every arrow key as keypad)
            raise ValueError(_NUM_LOCK)
        return _ARROWS[key]
    if key in _MOVEMENT:
        if keypad:
            raise ValueError(_NUM_LOCK)
        return _MOVEMENT[key]
    if _K.Key_A <= key <= _K.Key_Z:
        return chr(ord("a") + key - _K.Key_A)
    if _K.Key_0 <= key <= _K.Key_9:
        digit = str(key - _K.Key_0)
        return f"num_{digit}" if keypad else digit
    if _K.Key_F1 <= key <= _K.Key_F12:
        return f"f{key - _K.Key_F1 + 1}"
    if key == _K.Key_Enter:                       # the keypad's Enter (Windows doesn't tell it from Return)
        return "return" if platform == "win32" else "num_enter"
    if keypad:
        if key in _KEYPAD_OPERATORS:
            return _KEYPAD_OPERATORS[key]
        raise ValueError(_NUM_LOCK if key == _K.Key_Clear else "That keypad key can't be used.")
    if key in _PLAIN:
        return _PLAIN[key]
    if _K.Key_F13 <= key <= _K.Key_F35:
        raise ValueError("Function keys above F12 don't reach the session on every system: use F1-F12.")
    if key == _K.Key_Tab or key == _K.Key_Backtab:
        raise ValueError("Tab can't be used: it moves between fields.")
    if shift:
        raise ValueError("With Shift this key has another name on some systems. Use Ctrl or Alt "
                         "with it, or Shift with a letter or a function key.")
    raise ValueError(_OTHER_LAYOUT)


def chord_from_qt(key: int, modifiers: Qt.KeyboardModifier, platform: str = sys.platform) -> str:
    """The chord a Qt key press stands for, as settings write it (``ctrl+5``).

    ``""`` for a press that is only a modifier or a lock (the chord isn't
    complete yet).

    Raises:
        ValueError: with a sentence for the experimenter, for a press the
            session wouldn't receive the same way on every system, or one
            Emognition keeps for itself (``core.keys.parse_chord``'s rules too).
    """
    if key in _NOT_YET:
        return ""
    held = _modifiers(modifiers, platform)
    name = _key_name(int(key), bool(modifiers & _M.KeypadModifier), "shift" in held, platform)
    return parse_chord("+".join([*held, name])).text


class KeyField(QLineEdit):
    """Shows a chord; takes a new one when a key is pressed while it has the focus."""

    chord_changed = pyqtSignal(str)       # the new chord's text ("" = cleared)
    refused = pyqtSignal(str)             # why a press wasn't taken

    def __init__(self, placeholder: str = "", parent=None) -> None:
        super().__init__(parent)
        self._chord = ""
        self.setReadOnly(True)                      # nothing is typed: a press is taken whole
        self.setPlaceholderText(placeholder)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

    @property
    def chord(self) -> str:
        """The chord's text as settings write it (``""`` for none)."""
        return self._chord

    def set_chord(self, text: str) -> None:
        """Show *text* (a chord as settings write it, or ``""``); announces nothing."""
        self._chord = text or ""
        self.setText(parse_chord(self._chord).label if self._chord else "")

    def take(self, key: int, modifiers: Qt.KeyboardModifier) -> None:
        """A key was pressed: take it as the new chord, or say why not."""
        try:
            text = chord_from_qt(key, modifiers)
        except ValueError as exc:
            self.refused.emit(str(exc))
            return
        if text and text != self._chord:
            self.set_chord(text)
            self.chord_changed.emit(text)

    def clear_chord(self) -> None:
        """Back to no chord (the usual key), announcing it if there was one."""
        if self._chord:
            self.set_chord("")
            self.chord_changed.emit("")

    # -- Qt -------------------------------------------------------------------------------

    def event(self, event) -> bool:  # noqa: A003 (Qt's name)
        # A shortcut of the window's (Ctrl+A...) must reach this field as a key press.
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt signature)
        if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not event.modifiers() & ~_M.ShiftModifier:
            super().keyPressEvent(event)            # Tab still moves to the next field
            return
        if not event.isAutoRepeat():                # a held key is one press
            self.take(event.key(), event.modifiers())
        event.accept()


def chord_label(text: str) -> str:
    """A chord's text as people read it (``""`` stays ``""``)."""
    return parse_chord(text).label if text else ""


__all__ = ["KeyField", "chord_from_qt", "chord_label", "Chord"]
