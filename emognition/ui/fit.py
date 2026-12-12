# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Windows that stay tall enough for their wrapped text.

A label that wraps needs more height the narrower it is and the longer its text
gets. Qt works that out *inside* a window -- a layout asks each label how tall
it is at the width it is given -- but not *for* the window: a window's minimum
height counts every wrapping label as a single line. So when a label's text
grows while the window is on screen (what an import would copy; the message
under a folder field), the window keeps its height and its layout has to share
out too little room: lines are cut off, and fields and buttons are squeezed
onto each other.

:func:`fit_height` asks the layout the question Qt doesn't -- how tall must you
be at this width? -- and makes the answer the window's minimum height; Qt
itself then grows a window that is shorter than its minimum. :class:`FitsText`
does that whenever the answer may have changed: the window is shown or resized,
or something inside it asks to be laid out again.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QWidget


def needed_height(window: QWidget) -> int:
    """The least height *window*'s layout needs at the window's present width.

    0 if the window has no layout, or one whose height doesn't depend on its
    width (Qt's own minimum is right then).
    """
    layout = window.layout()
    if layout is None or not layout.hasHeightForWidth():
        return 0
    margins = window.contentsMargins()
    width = window.width() - margins.left() - margins.right()
    return layout.minimumHeightForWidth(width) + margins.top() + margins.bottom()


def fit_height(window: QWidget) -> None:
    """Make *window* at least as tall as its text needs at its present width.

    Nothing is done for a window that isn't on screen: its width means nothing
    yet (:class:`FitsText` comes back when it is shown). The minimum also goes
    *down* when the text gets shorter, so the window can be made smaller again;
    it is never shrunk for the user.
    """
    if not window.isVisible():
        return
    needed = needed_height(window)
    if needed and needed != window.minimumHeight():
        window.setMinimumHeight(needed)


class FitsText:
    """Mix-in for a window with wrapping labels: it stays tall enough for them.

    List it before the Qt class -- ``class ImportDialog(FitsText, QDialog)`` --
    so that these handlers run and pass every event on.
    """

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        # A text changed, a row came or went: whatever is laid out again may
        # need another height. (Qt has re-done the layout before this arrives.)
        if event.type() == QEvent.Type.LayoutRequest:
            fit_height(self)
        return handled

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt signature)
        super().resizeEvent(event)
        fit_height(self)                # narrower: the text wraps onto more lines

    def showEvent(self, event) -> None:  # noqa: N802 (Qt signature)
        super().showEvent(event)
        fit_height(self)                # the first time its width is real
