# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Getting the pointer to the circle's centre on a Wayland desktop (the search, no window).

The desktops here behave as mutter 50.1 with Xwayland 24.1.10 was measured to
(a private copy of the desktop, driven by real pointer motion): the pointer is
put at *scale* times the place asked for, if that is inside the window, and the
desktop then reports where it is; otherwise nothing happens and nothing is said.
"""

from __future__ import annotations

import pytest

from emognition.core.homing import AGAIN, HOME, LOST, MAX_REQUESTS, PATIENCE, WAIT, Homing

SCREEN = (3072, 1920)                 # the X server's pixels on a 1920x1200 display at 125 %
CENTRE = (2457, 960)                  # about where the circle's centre is there
TOLERANCE = 0.08 * SCREEN[1]
REFRESH = 1 / 60                      # seconds between two looks at what came back


class Desktop:
    """A desktop whose X server draws at *scale* (1 = an unscaled display)."""

    def __init__(self, scale: int = 1, size: tuple[int, int] = SCREEN, moves_pointers: bool = True) -> None:
        self.scale, self.size, self.moves_pointers = scale, size, moves_pointers
        self.pointer = (200.0, 200.0)             # where the hand left it
        self.asked: list[tuple[int, int]] = []

    def ask(self, request: tuple[int, int]) -> tuple[float, float] | None:
        """Hide, ask, show: the desktop's report of where the pointer now is (None: it said nothing)."""
        self.asked.append(request)
        x, y = request[0] * self.scale, request[1] * self.scale
        if not self.moves_pointers or not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            return None
        self.pointer = (float(x), float(y))
        return self.pointer


def settle(homing: Homing, desktop: Desktop, hand=None) -> str:
    """What the session's window does: ask, pass the reports on every refresh, ask again when told."""
    while True:
        report = desktop.ask(homing.request)
        state = WAIT
        if report is not None:
            state = homing.heard(*report)
        frame = 0
        while state == WAIT:
            if hand is not None:                  # a hand in motion: the pointer moves, and is reported
                desktop.pointer = hand(desktop.pointer, frame)
                state = homing.heard(*desktop.pointer)
                if state != WAIT:
                    break
            state = homing.waited(frame * REFRESH)
            frame += 1
        if state != AGAIN:
            return state


def give_up_waiting(homing: Homing) -> str:
    """Refreshes go by until the search stops waiting."""
    frame = 0
    while (state := homing.waited(frame * REFRESH)) == WAIT:
        frame += 1
    return state


def off_by(desktop: Desktop, target=CENTRE) -> float:
    return max(abs(desktop.pointer[0] - target[0]), abs(desktop.pointer[1] - target[1]))


def test_an_unscaled_desktop_takes_the_first_request():
    homing, desktop = Homing(CENTRE, TOLERANCE), Desktop(scale=1)
    assert homing.request == CENTRE
    assert settle(homing, desktop) == HOME
    assert desktop.asked == [CENTRE] and desktop.pointer == CENTRE and homing.divisor == 1


def test_at_125_percent_the_first_request_is_refused_and_half_of_it_lands_on_the_target():
    """The desktop the problem was found on: the X server at 2x, the centre in the right half."""
    homing, desktop = Homing(CENTRE, TOLERANCE), Desktop(scale=2)
    assert settle(homing, desktop) == HOME
    assert desktop.asked == [CENTRE, (1228, 480)]          # (2457, 960) read at 2x is off the screen
    assert off_by(desktop) <= 1 and homing.divisor == 2


def test_the_divisor_found_is_right_at_once_the_next_time():
    desktop = Desktop(scale=2)
    first = Homing(CENTRE, TOLERANCE)
    settle(first, desktop)
    again = Homing(CENTRE, TOLERANCE, divisor=first.divisor)
    desktop.pointer = (300.0, 1500.0)                       # the hand moved it during the next clip
    assert settle(again, desktop) == HOME
    assert len(desktop.asked) == 3 and off_by(desktop) <= 1


def test_above_200_percent_it_takes_a_third():
    homing, desktop = Homing((3686, 1440), 0.08 * 2880), Desktop(scale=3, size=(4608, 2880))
    assert settle(homing, desktop) == HOME
    assert [r[0] for r in desktop.asked] == [3686, 1843, 1229] and homing.divisor == 3
    assert off_by(desktop, (3686, 1440)) <= 2


def test_a_pointer_that_lands_at_twice_the_request_shows_the_scale():
    """A target in the top-left quarter is honoured at double the coordinates, and reported there."""
    target = (700, 500)
    homing, desktop = Homing(target, TOLERANCE), Desktop(scale=2)
    assert settle(homing, desktop) == HOME
    assert desktop.asked == [(700, 500), (350, 250)] and desktop.pointer == (700.0, 500.0)


@pytest.mark.parametrize("start", [2, 3])
def test_a_divisor_too_large_is_corrected_from_where_the_pointer_lands(start):
    """Kept from a display that was scaled, on one that isn't: the pointer lands at the request itself."""
    homing, desktop = Homing(CENTRE, TOLERANCE, divisor=start), Desktop(scale=1)
    assert settle(homing, desktop) == HOME
    assert homing.divisor == 1 and desktop.pointer == CENTRE and len(desktop.asked) == 2


def test_a_third_on_a_2x_desktop_is_corrected_to_a_half():
    homing, desktop = Homing(CENTRE, TOLERANCE, divisor=3), Desktop(scale=2)
    assert settle(homing, desktop) == HOME
    assert homing.divisor == 2 and off_by(desktop) <= 1 and len(desktop.asked) == 2


def test_a_desktop_that_moves_no_pointer_is_given_up_on_after_every_divisor():
    homing, desktop = Homing(CENTRE, TOLERANCE), Desktop(scale=2, moves_pointers=False)
    assert settle(homing, desktop) == LOST
    assert [r[0] for r in desktop.asked] == [2457, 1228, 819] and desktop.pointer == (200.0, 200.0)
    assert homing.outcome == LOST
    assert homing.heard(*CENTRE) == LOST and homing.waited(1.0) == LOST   # nothing later changes it


def test_a_hand_in_motion_does_not_hide_a_refusal():
    """The pointer stayed where it was and the hand moves it about: no whole multiple of the request."""
    def hand(pointer, frame):
        return (pointer[0] + 9.0, pointer[1] + 5.0)

    homing, desktop = Homing(CENTRE, TOLERANCE), Desktop(scale=2)
    assert settle(homing, desktop, hand) == HOME
    assert homing.divisor == 2 and len(desktop.asked) == 2
    assert off_by(desktop) < TOLERANCE                      # at the centre, give or take the hand's own steps


def test_a_hand_in_motion_on_an_unscaled_desktop_is_still_at_home():
    def hand(pointer, frame):
        return (pointer[0] + 20.0, pointer[1] - 12.0)        # quick: 1200 pixels a second

    homing, desktop = Homing(CENTRE, TOLERANCE), Desktop(scale=1)
    assert settle(homing, desktop, hand) == HOME and desktop.asked == [CENTRE]


def test_with_the_divisor_one_the_last_report_counts_not_the_first():
    """Request and target are one point there, so a report of the X server's own imagining can look
    like home; the true reports that follow say otherwise."""
    homing = Homing(CENTRE, TOLERANCE)
    assert homing.heard(CENTRE[0] + 2, CENTRE[1] + 1) == WAIT     # imagined: the request plus the hand's step
    assert homing.heard(340, 271) == WAIT                         # the pointer itself, where it was left
    assert give_up_waiting(homing) == AGAIN and homing.divisor == 2


def test_with_a_divisor_above_one_a_report_at_the_target_is_enough():
    homing = Homing(CENTRE, TOLERANCE, divisor=2)
    assert homing.heard(1230, 482) == WAIT                        # near the request: imagined, or not moved yet
    assert homing.heard(2460, 963) == HOME


def test_a_report_is_waited_for_before_a_request_counts_as_refused():
    homing = Homing(CENTRE, TOLERANCE)
    assert homing.waited(0.0) == WAIT and homing.waited(PATIENCE - 0.001) == WAIT
    assert homing.waited(PATIENCE) == AGAIN and homing.request == (1228, 480)
    patient = Homing(CENTRE, TOLERANCE, patience=0.1)
    assert [patient.waited(t) for t in (0.0, 0.05, 0.099, 0.1)] == [WAIT, WAIT, WAIT, AGAIN]


def test_a_report_at_home_within_the_wait_is_home_when_the_wait_is_over():
    """(With the divisor 1 it is the last report that counts, so the answer comes then.)"""
    homing = Homing(CENTRE, TOLERANCE)
    assert homing.heard(*CENTRE) == WAIT and homing.waited(0.017) == WAIT
    assert homing.waited(PATIENCE) == HOME and homing.outcome == HOME


def test_the_search_ends_even_if_the_reports_contradict_each_other():
    """A desktop that doubles a whole request but takes a halved one as it is: never at the target."""
    homing = Homing((700, 500), TOLERANCE)
    asked = 1
    while True:
        x, y = homing.request
        homing.heard(*((2 * x, 2 * y) if homing.divisor == 1 else (x, y)))
        state = give_up_waiting(homing)
        if state != AGAIN:
            break
        asked += 1
    assert state == LOST and asked == MAX_REQUESTS


def test_an_unknown_divisor_starts_from_one():
    assert Homing(CENTRE, TOLERANCE, divisor=7).request == CENTRE
