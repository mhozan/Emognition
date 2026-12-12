# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The field that takes a key press (ui/key_field.py), under Qt's offscreen platform.

What matters: a Qt key press becomes the chord the *session's* window will
receive (the names are pyglet's, read from its sources), and a press that
wouldn't arrive the same on every system is refused with a sentence.
"""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtCore = pytest.importorskip("PyQt6.QtCore")
QtGui = pytest.importorskip("PyQt6.QtGui")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
QtTest = pytest.importorskip("PyQt6.QtTest")

from emognition.ui.config_window import configure_app  # noqa: E402
from emognition.ui.key_field import KeyField, chord_from_qt, chord_label  # noqa: E402

K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
# The Control key as Qt names it on the computer running the tests: on a Mac it is
# Qt's Meta (Qt's Control is the Command key there, which the field refuses).
CTRL = M.MetaModifier if sys.platform == "darwin" else M.ControlModifier


@pytest.fixture(scope="module")
def app():
    return configure_app(QtWidgets.QApplication.instance() or QtWidgets.QApplication([]))


@pytest.mark.parametrize("key, modifiers, platform, chord", [
    (K.Key_5, M.NoModifier, "linux", "5"),
    (K.Key_5, M.ControlModifier, "linux", "ctrl+5"),
    (K.Key_5, M.AltModifier, "win32", "alt+5"),
    (K.Key_5, M.KeypadModifier, "linux", "num_5"),                       # the numeric keypad (Num Lock on)
    (K.Key_5, M.KeypadModifier | M.ControlModifier, "win32", "ctrl+num_5"),
    (K.Key_A, M.NoModifier, "darwin", "a"),
    (K.Key_K, M.ControlModifier | M.ShiftModifier, "linux", "ctrl+shift+k"),
    (K.Key_F9, M.ShiftModifier, "linux", "shift+f9"),
    (K.Key_Space, M.NoModifier, "linux", "space"),
    (K.Key_Return, M.NoModifier, "linux", "return"),
    (K.Key_Enter, M.KeypadModifier, "linux", "num_enter"),
    (K.Key_Enter, M.KeypadModifier, "win32", "return"),                  # Windows doesn't tell them apart
    (K.Key_Left, M.NoModifier, "linux", "left"),
    (K.Key_Left, M.KeypadModifier, "darwin", "left"),                    # a Mac flags every arrow as keypad
    (K.Key_PageDown, M.ControlModifier, "linux", "ctrl+pagedown"),
    (K.Key_Plus, M.KeypadModifier, "linux", "num_add"),
    (K.Key_Comma, M.NoModifier, "linux", "comma"),
    (K.Key_QuoteLeft, M.NoModifier, "linux", "quoteleft"),               # pyglet's name for `
    (K.Key_5, M.MetaModifier, "darwin", "ctrl+5"),                       # Qt calls a Mac's Control key Meta
])
def test_a_qt_key_press_is_named_as_the_session_will_receive_it(key, modifiers, platform, chord):
    assert chord_from_qt(key, modifiers, platform) == chord


@pytest.mark.parametrize("key", [K.Key_Shift, K.Key_Control, K.Key_Alt, K.Key_Meta, K.Key_CapsLock, K.Key_NumLock])
def test_a_modifier_alone_is_not_a_chord_yet(key):
    assert chord_from_qt(key, M.ControlModifier, "linux") == ""


@pytest.mark.parametrize("key, modifiers, platform, why", [
    (K.Key_Percent, M.ShiftModifier, "linux", "With Shift this key has another name"),   # Shift+5
    (K.Key_5, M.ControlModifier | M.AltModifier, "linux", "Ctrl\\+Alt"),
    (K.Key_F4, M.AltModifier, "linux", "Alt\\+F4"),
    (K.Key_End, M.KeypadModifier, "linux", "Num Lock"),                  # the keypad's 1 with Num Lock off
    (K.Key_Left, M.KeypadModifier, "linux", "Num Lock"),
    (K.Key_Clear, M.KeypadModifier, "win32", "Num Lock"),
    (K.Key_5, M.MetaModifier, "linux", "Windows key"),
    (K.Key_5, M.ControlModifier, "darwin", "Command key"),               # Qt calls a Mac's Command key Control
    (K.Key_5, M.GroupSwitchModifier, "linux", "AltGr"),
    (K.Key_F13, M.NoModifier, "linux", "F1-F12"),
    (K.Key_Tab, M.ControlModifier, "linux", "Tab"),
    (K.Key_P, M.NoModifier, "linux", "pauses"),
    (K.Key_Escape, M.NoModifier, "linux", "quit"),
    (K.Key_Y, M.ControlModifier, "linux", "Quit this session"),
    (0x0633, M.NoModifier, "linux", "English layout"),                   # a Persian letter
])
def test_a_press_that_would_not_reach_the_session_the_same_everywhere_is_refused(key, modifiers, platform, why):
    with pytest.raises(ValueError, match=why):
        chord_from_qt(key, modifiers, platform)


def test_the_field_takes_a_press_shows_it_and_says_so(app):
    field = KeyField("its number")
    heard, refused = [], []
    field.chord_changed.connect(heard.append)
    field.refused.connect(refused.append)
    assert field.chord == "" and field.text() == "" and field.placeholderText() == "its number"

    QtTest.QTest.keyClick(field, K.Key_5, CTRL)
    assert (field.chord, field.text(), heard) == ("ctrl+5", "Ctrl+5", ["ctrl+5"])
    QtTest.QTest.keyClick(field, K.Key_5, CTRL)                          # the same again: no news
    assert heard == ["ctrl+5"]
    QtTest.QTest.keyClick(field, K.Key_Control, CTRL)                    # a modifier alone: still waiting
    assert field.chord == "ctrl+5" and not refused

    QtTest.QTest.keyClick(field, K.Key_P)                                # the experimenter's own key
    assert field.chord == "ctrl+5" and "pauses" in refused[-1] and heard == ["ctrl+5"]
    QtTest.QTest.keyClick(field, K.Key_F9)
    assert (field.chord, field.text(), heard[-1]) == ("f9", "F9", "f9")

    field.clear_chord()
    assert (field.chord, field.text(), heard[-1]) == ("", "", "")
    field.clear_chord()                                                  # nothing to clear: no news
    assert len(heard) == 3
    field.set_chord("alt+a")                                             # shown, not announced
    assert field.text() == "Alt+A" and len(heard) == 3
    assert chord_label("num_3") == "Num 3" and chord_label("") == ""


def test_a_held_key_is_one_press_and_typing_does_nothing_else(app):
    field = KeyField()
    heard = []
    field.chord_changed.connect(heard.append)
    repeat = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, K.Key_A, M.NoModifier, "a", True)   # auto-repeat
    field.keyPressEvent(repeat)
    assert heard == [] and field.text() == ""
    assert field.isReadOnly()
    QtTest.QTest.keyClick(field, K.Key_A)
    assert heard == ["a"] and field.text() == "A"                        # the chord, not a typed letter
