# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Windows that stay tall enough for their wrapped text (offscreen: nothing is shown).

Qt lets a window be shorter than its wrapped labels need and then squeezes
every row into the room there is; :mod:`emognition.ui.fit` grows the window
instead.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from emognition.ui.config_window import configure_app  # noqa: E402
from emognition.ui.fit import FitsText, SteadyLabel, fit_height, needed_height  # noqa: E402

LONG = "A sentence that is long enough to need several lines in a narrow window. " * 6


class _Window(FitsText, QtWidgets.QWidget):
    """A field, a label that wraps, a button: the shape of every window that had the problem."""

    def __init__(self) -> None:
        super().__init__()
        self.field = QtWidgets.QLineEdit()
        self.label = QtWidgets.QLabel("One line.")
        self.label.setWordWrap(True)
        self.button = QtWidgets.QPushButton("OK")
        layout = QtWidgets.QVBoxLayout(self)
        for widget in (self.field, self.label, self.button):
            layout.addWidget(widget)


@pytest.fixture(scope="module")
def app():
    return configure_app(QtWidgets.QApplication.instance() or QtWidgets.QApplication([]))


@pytest.fixture
def window(app):
    w = _Window()
    w.resize(320, 10)                 # (Qt makes it as tall as its one line needs)
    w.show()
    _settle(app)
    w.at_ease = (w.field.height(), w.button.height())      # with all the room they ask for
    yield w
    w.hide()
    w.deleteLater()


def _settle(app) -> None:
    for _ in range(5):
        app.processEvents()


def _nothing_is_squeezed(w: _Window) -> bool:
    """The label has every line of its text, and the field and the button gave up nothing for it."""
    return (w.label.height() >= w.label.heightForWidth(w.label.width())
            and (w.field.height(), w.button.height()) == w.at_ease
            and w.field.geometry().bottom() < w.label.geometry().top()
            and w.label.geometry().bottom() < w.button.geometry().top()
            and w.button.geometry().bottom() <= w.height())


def test_a_window_grows_when_its_text_does(app, window):
    one_line = window.height()
    assert _nothing_is_squeezed(window)
    window.label.setText(LONG)
    _settle(app)
    assert window.height() > one_line and window.height() >= needed_height(window)
    assert _nothing_is_squeezed(window)


def test_a_narrower_window_gets_taller(app, window):
    window.label.setText(LONG)
    window.resize(640, window.height())
    _settle(app)
    wide = needed_height(window)
    window.resize(320, window.height())
    _settle(app)
    assert needed_height(window) > wide and window.height() >= needed_height(window)
    assert _nothing_is_squeezed(window)


def test_shorter_text_lets_the_window_be_made_smaller_but_does_not_shrink_it(app, window):
    window.label.setText(LONG)
    _settle(app)
    tall = window.height()
    window.label.setText("One line.")
    _settle(app)
    assert window.height() == tall                    # left as the user sees it
    assert window.minimumHeight() < tall              # ...but free to be made smaller
    window.resize(window.width(), window.minimumHeight())
    _settle(app)
    assert window.height() < tall and _nothing_is_squeezed(window)


def test_a_window_that_is_not_on_screen_is_left_alone(app):
    w = _Window()                                     # never shown: its width means nothing yet
    w.label.setText(LONG)
    fit_height(w)
    assert w.minimumHeight() == 0
    w.deleteLater()


def test_a_layout_whose_height_does_not_depend_on_its_width_needs_nothing(app):
    w = QtWidgets.QWidget()
    QtWidgets.QVBoxLayout(w).addWidget(QtWidgets.QPushButton("OK"))
    assert needed_height(w) == 0 and needed_height(QtWidgets.QWidget()) == 0
    w.deleteLater()


def test_a_steady_label_is_as_tall_for_one_word_as_for_two_lines(app):
    """A status line that is one line now and two at the next message moves everything under it."""
    holder = QtWidgets.QWidget()
    label = SteadyLabel("One line.")
    under = QtWidgets.QPushButton("under it")
    layout = QtWidgets.QVBoxLayout(holder)
    layout.addWidget(label)
    layout.addWidget(under)
    layout.addStretch(1)
    holder.resize(360, 300)
    holder.show()
    _settle(app)
    one_line = (label.height(), under.geometry().top())
    for text in ("", "A line \u2192 with an arrow and a minus \u2212 from another font",
                 "Two lines of it: " + "word " * 14):
        label.setText(text)
        _settle(app)
        assert (label.height(), under.geometry().top()) == one_line, text
    label.setText("Three lines and more: " + "word " * 40)          # nothing is cut off: it grows
    _settle(app)
    assert label.height() > one_line[0] and label.height() >= label.heightForWidth(label.width())
    holder.hide()
    holder.deleteLater()
