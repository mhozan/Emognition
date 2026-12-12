# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The pointer at the circle's centre when an answer opens -- and whether it got there.

With the faces on a circle, a reaction time taken with the mouse is fair only
if every answer starts from the circle's centre. :class:`PointerHome` puts the
pointer there and then finds out, from what the window system reports, whether
the pointer really started there. How depends on who moves pointers:

``other`` (Windows, macOS)
    The program moves the pointer (PsychoPy's ``Mouse.setPos``). Where the
    pointer is *first reported* afterwards says where it started.

``x11`` (a plain X server)
    The same, with the X server's queue emptied before and after the move, so
    that a report from before it -- a hand already in motion -- can't be taken
    for the pointer's start.

``xwayland`` (an X window on a Wayland desktop: GNOME, KDE...)
    The X server can only ask the desktop, and only for a *hidden* pointer:
    hide, ask, show. Its own echo of the request says nothing (it would come
    for a refused request too); what counts is the desktop's report once the
    pointer is shown. On a scaled display the request has to be divided by the
    X server's scale, which nothing states: :class:`~emognition.core.homing.Homing`
    finds it from those reports, and the divisor is kept for the session.

    Two things about those reports:

    * A desktop reports a pointer that *moved*. One that is at the centre
      already -- the last answer was a key -- moves nowhere, and silence would
      read as a refusal (seen on the desktop this was written for: the search
      then went off through the other divisors, and the pointer with it). So
      the desktop's reports are followed all along, and a pointer last
      reported at the centre is left where it is.
    * Some desktops move the pointer and say nothing at all (those built on
      wlroots don't report it). The search then finds nothing; the pointer is
      asked for once more in the plain way, and from then on only that is done
      and the pointer's first movement is what tells -- as on an X server. If
      an answer then turns out not to have started at the centre, the next one
      searches again.

Nothing here decides what to do about a pointer that didn't start at the
centre: the session counts those answers (``TestExperiment._count_mouse_answer``).

No PsychoPy import: the window and its mouse are handed in, and the tests
drive this class with a window of their own making.
"""

from __future__ import annotations

import math
import time
from ctypes import byref, c_int

from ..core.homing import AGAIN, HOME, LOST, WAIT, Homing

OTHER, X11, XWAYLAND = "other", "x11", "xwayland"

# Xwayland: a pointer last reported within this many pixels of home is there
# (the desktop's report of a pointer it has just put there is a pixel or two
# off, more on a scaled display).
AT_HOME = 6.0


def window_system(handle) -> str:
    """Who moves the pointer over the pyglet window *handle*: :data:`OTHER`, :data:`X11` or :data:`XWAYLAND`.

    Xwayland says what it is with an X extension of that name (since 21.1). An
    older one passes for a plain X server, which is safe: its answers are then
    judged by the pointer's first movement, as everywhere else.
    """
    display = getattr(handle, "_x_display", None)
    if display is None:
        return OTHER
    try:
        from pyglet.libs.x11 import xlib

        opcode, event, error = c_int(), c_int(), c_int()
        found = xlib.XQueryExtension(display, b"XWAYLAND", byref(opcode), byref(event), byref(error))
    except Exception:  # noqa: BLE001 -- then it is treated as a plain X server
        return X11
    return XWAYLAND if found else X11


class PointerHome:
    """Puts the pointer at *home* when an answer opens; says whether it started there.

    *home* and *tolerance* are in the window's ``height`` units (the centre of
    the screen is (0, 0), up is positive). Call :meth:`send` when the answer
    opens -- the pointer hidden, as it is while a clip plays -- and
    :meth:`started_at_home` once per refresh until it answers.
    """

    def __init__(self, win, mouse, home: tuple[float, float], tolerance: float, kind: str | None = None) -> None:
        self.win, self.mouse = win, mouse
        self.home = (float(home[0]), float(home[1]))
        self._handle = win.winHandle
        self.kind = kind or window_system(self._handle)
        self.divisor = 1                       # xwayland: what a request is divided by (the last one that worked)
        self.searched = 0                      # xwayland: requests that had to be repeated (a diagnostic)
        self.searching = self.kind == XWAYLAND   # xwayland: look for the desktop's report (see the module's notes)
        width, height = (float(v) for v in win.size)
        self._width, self._height = width, height
        # Pixels from the window's top-left corner: the frame Xwayland's requests are stated in.
        self._home_px = (width / 2.0 + self.home[0] * height, height / 2.0 - self.home[1] * height)
        self._tolerance_px = float(tolerance) * height
        self._reports: list[tuple[float, float]] = []    # where the pointer is reported, oldest first
        self._at: tuple[float, float] | None = None      # xwayland: where the desktop last reported it
        self._homing: Homing | None = None
        self._asked_at = 0.0                   # when the last request was made (time.monotonic)
        self._started: bool | None = None
        self._handle.push_handlers(on_mouse_motion=self._on_motion, on_mouse_drag=self._on_drag)

    # -- the window system's reports ---------------------------------------------------

    def _on_motion(self, x, y, dx, dy) -> None:
        if len(self._reports) > 512:           # (nobody is reading: a break, a long clip)
            del self._reports[:-1]
        self._reports.append((float(x), self._height - float(y)))    # (pyglet counts y from the bottom)

    def _on_drag(self, x, y, dx, dy, buttons, modifiers) -> None:
        self._on_motion(x, y, dx, dy)

    def _deliver(self) -> None:
        """Have every report made so far delivered."""
        display = getattr(self._handle, "_x_display", None)
        if display is not None:
            from pyglet.libs.x11 import xlib

            xlib.XSync(display, False)         # the X server has done all it was asked, and said all it had to
        self._handle.dispatch_events()

    def _catch_up(self) -> None:
        """Before a request: what was reported until now is where the pointer is; then it is history."""
        self._deliver()
        if self._reports:
            self._at = self._reports[-1]
        self._reports.clear()

    def _drop_echo(self) -> None:
        """After a request: the X server's echo of it, which says nothing about the pointer."""
        self._deliver()
        self._reports.clear()

    # -- moving it -----------------------------------------------------------------------

    def send(self) -> None:
        """The answer opens: put the hidden pointer at home and show it."""
        self._started, self._homing = None, None
        try:
            if self.kind == OTHER:
                self._handle.dispatch_events()
                self.mouse.setPos(self.home)
                self._reports.clear()
            elif self.kind == XWAYLAND and self.searching:
                self._catch_up()
                if self._at is not None and math.dist(self._at, self._home_px) <= AT_HOME:
                    self._started = True       # it is there already, and asking would bring no report
                else:
                    self._homing = Homing(self._home_px, self._tolerance_px, self.divisor)
                    self._ask(self._homing.request)
            else:
                self._ask(self._home_px)
        except Exception:  # noqa: BLE001 -- a pointer that can't be moved shows in where the answers start
            self._homing = None
        self._show(True)

    def _ask(self, place: tuple[float, float]) -> None:
        """Ask the X server for the (hidden) pointer at *place* -- pixels from the top-left.

        What was reported before the request is read first (a hand already in
        motion: those reports are from before the move), and the X server's own
        echo of the request after it (under Xwayland it comes whether or not the
        desktop obliges). Until told otherwise the window takes the pointer to
        be at home, as PsychoPy's ``Mouse.setPos`` has it.
        """
        self._catch_up()
        self._handle.set_mouse_position(int(round(place[0])), int(round(self._height - place[1])))
        self._drop_echo()
        self._asked_at = time.monotonic()
        self._handle._mouse_x = int(round(self._home_px[0]))
        self._handle._mouse_y = int(round(self._height - self._home_px[1]))

    def _show(self, visible: bool) -> None:
        try:
            self.win.mouseVisible = visible
            display = getattr(self._handle, "_x_display", None)
            if display is not None:
                from pyglet.libs.x11 import xlib

                xlib.XFlush(display)           # now, not at the next refresh
        except Exception:  # noqa: BLE001 -- cosmetic
            pass

    # -- did it start there? -------------------------------------------------------------

    def started_at_home(self) -> bool | None:
        """Once per refresh after :meth:`send`: True or False once it is known, None until then."""
        if self._started is not None:
            return self._started
        reports, self._reports = self._reports, []
        if reports:
            self._at = reports[-1]
        if self._homing is not None:
            self._search(reports)
        elif reports:
            # Not asked through a desktop, or the desktop says nothing: the first
            # place the pointer is reported at is where it started from.
            self._started = self._near_home(reports[0])
            if self.kind == XWAYLAND and not self._started:
                self.searching = True          # the plain request didn't do it: search again next time
        return self._started

    def _search(self, reports: list[tuple[float, float]]) -> None:
        """Xwayland: pass the desktop's reports to the search, and do what it says."""
        homing = self._homing
        state = WAIT
        for x, y in reports:
            state = homing.heard(x, y)
        if state == WAIT:
            state = homing.waited(time.monotonic() - self._asked_at)
        if state == HOME:
            self.divisor, self._started, self._homing = homing.divisor, True, None
        elif state == AGAIN:
            self.searched += 1
            self._ask_again(homing.request)
        elif state == LOST:
            # No request brought a report: a desktop that moves the pointer and
            # doesn't say so, or one that moves none. Ask once more the plain way
            # (the search has left the pointer where its last request put it, if
            # anywhere), and let the pointer's first movement tell -- now and for
            # the answers to come.
            self._homing, self.searching = None, False
            self._ask_again(self._home_px)

    def _ask_again(self, place: tuple[float, float]) -> None:
        try:
            self._show(False)                  # only a hidden pointer can be asked for
            self._ask(place)
        except Exception:  # noqa: BLE001
            self._homing = None
        self._show(True)

    def _near_home(self, place: tuple[float, float]) -> bool:
        return math.hypot(place[0] - self._home_px[0], place[1] - self._home_px[1]) <= self._tolerance_px
