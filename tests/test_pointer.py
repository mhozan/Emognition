# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The pointer at the circle's centre when an answer opens (no display: a window of the tests' own).

The window here answers as the three kinds of window system were found to:

* Windows / macOS (``other``): the program moves the pointer, and it is reported there;
* a plain X server (``x11``): the same; the X server echoes the move;
* Xwayland (``xwayland``): the X server echoes every request, and the desktop
  moves a pointer only if it was hidden when asked -- to *scale* times the
  place asked for, if that is inside the window -- and, once it is shown,
  reports it if it moved (some desktops never report: ``reports=False``).
"""

from __future__ import annotations

import pytest

from emognition.core.homing import PATIENCE
from emognition.ui import pointer as pointer_module
from emognition.ui.pointer import OTHER, X11, XWAYLAND, PointerHome, window_system

SIZE = (3072, 1920)
HOME = (0.3, 0.03)                    # the circle's centre, in the window's height units
HOME_PX = (SIZE[0] / 2 + HOME[0] * SIZE[1], SIZE[1] / 2 - HOME[1] * SIZE[1])
TOLERANCE = 0.08
LEFT_AT = (400.0, 1500.0)             # where the hand left the pointer: on a face, far from home


class Handle:
    """The pyglet window, as PointerHome uses it."""

    def __init__(self, kind: str, scale: int = 1, moves_pointers: bool = True, reports: bool = True) -> None:
        self.kind, self.scale, self.moves_pointers, self.reports = kind, scale, moves_pointers, reports
        self.width, self.height = SIZE
        self._mouse_x = self._mouse_y = 0
        self.pointer = LEFT_AT            # where the pointer truly is (pixels from the top-left)
        self.visible = True
        self.asked: list[tuple[tuple[int, int], bool]] = []     # (place, was the pointer visible?)
        self._queue: list[tuple[float, float]] = []            # reports not yet delivered
        self._pending: tuple[int, int] | None = None           # Xwayland: asked while hidden, not yet shown
        self._handlers: dict = {}

    def push_handlers(self, **handlers) -> None:
        self._handlers.update(handlers)

    def dispatch_events(self) -> None:
        queue, self._queue = self._queue, []
        for x, y in queue:
            self._mouse_x, self._mouse_y = int(x), int(self.height - y)
            self._handlers["on_mouse_motion"](x, self.height - y, 0, 0)

    def set_mouse_position(self, x: int, y: int) -> None:
        place = (x, self.height - y)
        self.asked.append((place, self.visible))
        if self.kind == XWAYLAND:
            self._queue.append(place)                 # the X server's echo: it comes whatever happens
            self._pending = place if not self.visible else None
        elif self.moves_pointers:
            self.pointer = (float(place[0]), float(place[1]))
            self._queue.append(self.pointer)

    def show(self, visible: bool) -> None:
        if visible and not self.visible and self._pending is not None:
            x, y = self._pending[0] * self.scale, self._pending[1] * self.scale
            if self.moves_pointers and 0 <= x < self.width and 0 <= y < self.height:
                moved = (float(x), float(y)) != self.pointer
                self.pointer = (float(x), float(y))
                if moved and self.reports:
                    self._queue.append(self.pointer)  # the desktop's own report: of a pointer that moved
            self._pending = None
        self.visible = visible

    def hand(self, dx: float, dy: float) -> None:
        """The participant's hand: the pointer moves, and is reported where it is."""
        self.pointer = (self.pointer[0] + dx, self.pointer[1] + dy)
        self._queue.append(self.pointer)


class Window:
    def __init__(self, handle: Handle) -> None:
        self.winHandle, self.size = handle, SIZE

    @property
    def mouseVisible(self) -> bool:  # noqa: N802 (PsychoPy's name)
        return self.winHandle.visible

    @mouseVisible.setter
    def mouseVisible(self, visible: bool) -> None:  # noqa: N802
        self.winHandle.show(visible)


class Mouse:
    """PsychoPy's mouse: setPos moves the pointer (Windows, macOS) and notes it as the window's."""

    def __init__(self, handle: Handle) -> None:
        self.handle, self.sent = handle, []

    def setPos(self, pos) -> None:  # noqa: N802 (PsychoPy's name)
        self.sent.append(tuple(pos))
        x, y = SIZE[0] / 2 + pos[0] * SIZE[1], SIZE[1] / 2 - pos[1] * SIZE[1]
        self.handle.set_mouse_position(int(x), int(SIZE[1] - y))


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(pointer_module.time, "monotonic", clock.monotonic)
    return clock


def make(kind: str, **desktop):
    handle = Handle(kind, **desktop)
    mouse = Mouse(handle)
    return PointerHome(Window(handle), mouse, HOME, TOLERANCE, kind=kind), handle, mouse


def answer_opens(home: PointerHome, handle: Handle, clock: Clock, frames: int = 12):
    """The session's part: the pointer hidden (a clip played), sent home, then asked about every refresh."""
    handle.show(False)
    home.send()
    started = None
    for _ in range(frames):
        handle.dispatch_events()               # (the session's key poll reads the window's events)
        started = home.started_at_home()
        if started is not None:
            break
        clock.now += 1 / 60
    return started


def off_by(handle: Handle) -> float:
    return max(abs(handle.pointer[0] - HOME_PX[0]), abs(handle.pointer[1] - HOME_PX[1]))


def places(handle: Handle) -> list[int]:
    """Where the pointer was asked for (x), request by request."""
    return [place[0] for place, _visible in handle.asked]


# -- Xwayland ---------------------------------------------------------------------------

def test_on_an_unscaled_wayland_desktop_the_pointer_is_at_home_and_known_to_be(clock):
    home, handle, _mouse = make(XWAYLAND)
    assert answer_opens(home, handle, clock) is True
    assert off_by(handle) <= 1 and handle.visible and places(handle) == [round(HOME_PX[0])]
    assert home.divisor == 1 and home.searched == 0


def test_at_125_percent_the_request_is_halved_and_the_pointer_gets_home(clock):
    """What went wrong on the desktop this was found on: the first request is refused, silently."""
    home, handle, _mouse = make(XWAYLAND, scale=2)
    assert answer_opens(home, handle, clock) is True
    assert off_by(handle) <= 1 and home.divisor == 2 and home.searched == 1
    assert places(handle) == [round(HOME_PX[0]), round(HOME_PX[0] / 2)]
    # Each time, the pointer was hidden when asked for (a visible one is never moved) and shown after.
    assert not any(visible for _place, visible in handle.asked) and handle.visible


def test_the_scale_found_is_used_at_once_for_the_next_answer(clock):
    home, handle, _mouse = make(XWAYLAND, scale=2)
    answer_opens(home, handle, clock)
    handle.hand(-900.0, 400.0)                         # off to a face, and the next clip plays
    handle.dispatch_events()
    assert answer_opens(home, handle, clock, frames=4) is True
    assert places(handle)[2:] == [round(HOME_PX[0] / 2)] and off_by(handle) <= 1 and home.searched == 1


def test_above_200_percent_a_third_of_the_request_does_it(clock):
    home, handle, _mouse = make(XWAYLAND, scale=3)
    assert answer_opens(home, handle, clock, frames=20) is True
    assert home.divisor == 3 and off_by(handle) <= 2 and len(places(handle)) == 3


@pytest.mark.parametrize("scale", [1, 2])
def test_a_pointer_already_at_home_is_left_there_and_not_taken_for_a_refusal(scale, clock):
    """The last answer was a key: the pointer is where the last opening put it, and a desktop reports
    only a pointer that moved. (Found on a real desktop: the silence read as "refused", and the search
    went off through the other divisors -- and the pointer with it.)"""
    home, handle, _mouse = make(XWAYLAND, scale=scale)
    assert answer_opens(home, handle, clock) is True
    asked, at = len(handle.asked), handle.pointer
    assert answer_opens(home, handle, clock, frames=1) is True         # known at once
    assert len(handle.asked) == asked and handle.pointer == at         # nothing asked, nothing moved
    assert handle.visible and home.searched == scale - 1


def test_a_pointer_the_hand_moved_during_the_clip_is_sent_home_again(clock):
    home, handle, _mouse = make(XWAYLAND, scale=2)
    answer_opens(home, handle, clock)
    asked = len(handle.asked)
    handle.show(False)                                 # the next clip: hidden, and the hand fidgets
    handle.hand(40.0, -25.0)
    assert answer_opens(home, handle, clock, frames=4) is True
    assert len(handle.asked) == asked + 1 and off_by(handle) <= 1


def test_a_desktop_that_moves_the_pointer_without_saying_so_is_left_to_the_first_movement(clock):
    """Desktops built on wlroots put the pointer where it is asked and report nothing."""
    home, handle, _mouse = make(XWAYLAND, reports=False)
    assert answer_opens(home, handle, clock, frames=20) is None        # searched in vain: not known yet
    assert off_by(handle) <= 1 and handle.visible                      # ...but asked for once more, plainly
    assert places(handle) == [round(HOME_PX[0]), round(HOME_PX[0] / 2), round(HOME_PX[0] / 3), round(HOME_PX[0])]
    handle.hand(6.0, -4.0)
    handle.dispatch_events()
    assert home.started_at_home() is True                              # its first movement: from home
    # From then on the plain request alone: no search, no wandering about.
    asked = len(handle.asked)
    handle.hand(-900.0, 400.0)
    handle.dispatch_events()
    assert answer_opens(home, handle, clock, frames=6) is None and not home.searching
    assert [place[0] for place, _visible in handle.asked[asked:]] == [round(HOME_PX[0])] and off_by(handle) <= 1
    handle.hand(5.0, 5.0)
    handle.dispatch_events()
    assert home.started_at_home() is True


def test_a_desktop_that_moves_no_pointer_shows_in_where_the_pointer_first_moves(clock):
    home, handle, _mouse = make(XWAYLAND, moves_pointers=False)
    assert answer_opens(home, handle, clock, frames=20) is None        # every divisor tried; not known yet
    assert len(places(handle)) == 4 and handle.pointer == LEFT_AT and handle.visible
    handle.hand(6.0, -4.0)                                             # the hand moves: from where it was left
    handle.dispatch_events()
    assert home.started_at_home() is False
    assert home.started_at_home() is False                             # ...and that stays the answer
    assert home.searching                                              # the next answer searches again


def test_the_x_servers_echo_is_not_taken_for_the_pointer(clock):
    """It comes for a refused request too, at the very place asked for: the centre."""
    home, handle, _mouse = make(XWAYLAND, moves_pointers=False)
    handle.show(False)
    home.send()
    handle.dispatch_events()
    assert home.started_at_home() is None
    clock.now += PATIENCE / 2
    assert home.started_at_home() is None and len(places(handle)) == 1  # still waiting for the desktop


def test_reports_from_before_the_move_are_not_taken_for_its_result(clock):
    """A hand in motion while the clip ends: what it reported belongs to before."""
    home, handle, _mouse = make(XWAYLAND, scale=2)
    handle.show(False)
    handle.hand(15.0, 9.0)                             # (not yet delivered when the answer opens)
    assert answer_opens(home, handle, clock) is True and off_by(handle) <= 1


def test_a_hand_in_motion_as_the_answer_opens_still_starts_from_home(clock):
    home, handle, _mouse = make(XWAYLAND, scale=2)
    handle.show(False)
    home.send()
    started = None
    for _ in range(12):
        handle.hand(14.0, 7.0)                         # moving all the while
        handle.dispatch_events()
        started = home.started_at_home()
        if started is not None:
            break
        clock.now += 1 / 60
    assert started is True and home.divisor == 2


# -- a plain X server, Windows, macOS -------------------------------------------------------

def test_on_windows_and_macos_the_systems_report_of_the_move_says_it_started_at_home(clock):
    home, handle, mouse = make(OTHER)
    assert answer_opens(home, handle, clock) is True       # moved, and reported there
    assert mouse.sent == [HOME] and off_by(handle) <= 1 and handle.visible      # PsychoPy's own way there


def test_on_an_x_server_the_pointers_first_movement_says_where_it_started(clock):
    """(The X server's echo of the move is set aside, as under Xwayland, where it says nothing.)"""
    home, handle, mouse = make(X11)
    assert answer_opens(home, handle, clock) is None       # moved, shown; nothing reported since
    assert off_by(handle) <= 1 and handle.visible and mouse.sent == []
    handle.hand(5.0, 3.0)
    handle.dispatch_events()
    assert home.started_at_home() is True


@pytest.mark.parametrize("kind", [X11, OTHER])
def test_a_pointer_the_system_did_not_move_is_found_out_at_its_first_movement(kind, clock):
    home, handle, _mouse = make(kind, moves_pointers=False)
    assert answer_opens(home, handle, clock) is None
    handle.hand(5.0, 3.0)
    handle.dispatch_events()
    assert home.started_at_home() is False and handle.pointer[0] == LEFT_AT[0] + 5.0


def test_on_an_x_server_a_report_from_before_the_move_does_not_count(clock):
    home, handle, _mouse = make(X11)
    handle.show(False)
    handle.hand(40.0, 25.0)                            # in motion as the clip ends; delivered late
    assert answer_opens(home, handle, clock) is None   # (not False: that report was from before)
    handle.hand(3.0, 2.0)
    handle.dispatch_events()
    assert home.started_at_home() is True


# -- which window system -------------------------------------------------------------------

def test_a_window_that_is_not_an_x_window_is_moved_the_programs_way():
    assert window_system(object()) == OTHER
