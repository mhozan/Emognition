# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Getting the pointer to the circle's centre on a Wayland desktop.

With the faces on a circle, the pointer is put at the circle's centre when an
answer opens, so that every face is equally far (:mod:`emognition.ui.pointer`
does it; this module only decides). On Windows, macOS and a plain X server a
program simply moves the pointer. On a **Wayland** desktop it can't: the
session's window is an X window, shown by *Xwayland*, and Xwayland can only
*ask* the desktop -- "when you give the pointer back, put it here". The desktop
(GNOME's mutter here) does so if the place lies inside the window.

**The catch** (measured with mutter 50.1 and Xwayland 24.1.10, on a private
copy of the desktop driven by real pointer motion): Xwayland states the place
in the X server's pixels, and the desktop reads it in its own, larger, units.
On a display scaled to 125 % the X server draws at 2x, so a request for
(1836, 960) is read as a point twice as far out: outside the window, and
refused -- or, for a point in the top-left quarter, honoured at double the
coordinates. Nothing tells the program which.

What the desktop *does* tell: once the pointer is shown again it reports where
the pointer now is -- a report of its own, not the X server's echo of the
request. So the right request can be found, and checked, on the spot:

* ask for the target divided by a whole number (1, then 2, then 3: the X
  server's scale is a whole number);
* a report at the target: done, and that divisor is kept for the session;
* a report at twice (or three times) the request: that is the scale -- ask
  again, divided by it;
* no report within a few hundredths of a second: refused -- try the next divisor;
* nothing brings a report: the desktop moves no pointers, or moves them and
  doesn't say so. The pointer's first movement then tells which, as on any
  other system; if the answers don't start at the centre, the session puts a
  button there to click before each clip instead.

A desktop only reports a pointer that moved, so a pointer already at the target
would look like a refusal: :mod:`emognition.ui.pointer` keeps track of where
the pointer was last reported, and doesn't ask for one that is there already.

:class:`Homing` is that search for one opening of an answer. It never touches
a window, so every case above is a unit test (``tests/test_homing.py``).

A report made while the pointer was still hidden doesn't count, and
:mod:`emognition.ui.pointer` doesn't pass those on: until the pointer is shown
the X server moves a pointer of its own imagining (from the hand's relative
movements), which looks exactly like a pointer that went where it was asked.
With the divisor 1 one such report could still slip through -- request and
target are the same point -- so that case is judged by the *last* report once
the wait is over, not by the first.
"""

from __future__ import annotations

import math

# What Homing answers to "what now?".
HOME = "home"       # the pointer is at the target
AGAIN = "again"     # ask again: Homing.request has changed
WAIT = "wait"       # nothing to do yet
LOST = "lost"       # nothing worked: this desktop doesn't put the pointer where it's asked

# The X server's scale is a whole number: 1 at 100 %, 2 up to 200 %, 3 up to 300 %.
DIVISORS: tuple[int, ...] = (1, 2, 3)
# Seconds to wait for the desktop's report before a request counts as refused.
# (Measured, on the private desktop and on a real one: it is there by the next
# refresh, about 15 ms on. This is two refreshes at 60 Hz.)
PATIENCE = 0.03
# Requests in all for one answer. The search needs three at most; the rest is
# for a report that sends it back to a divisor it had left.
MAX_REQUESTS = 5


class Homing:
    """The search for the request that puts the pointer on *target*, for one answer.

    Positions are in the window's pixels from its top-left corner: the frame in
    which a request and where the pointer lands are simply proportional.

    Use: ask the window system for :attr:`request`; pass every report the
    desktop makes after the pointer is shown to :meth:`heard`, and call
    :meth:`waited` every refresh with the seconds since the request; on
    :data:`AGAIN` ask for the new :attr:`request`. :attr:`divisor` is worth
    keeping for the next answer once :data:`HOME` came.
    """

    def __init__(self, target: tuple[float, float], tolerance: float, divisor: int = 1,
                 patience: float = PATIENCE) -> None:
        self.target = (float(target[0]), float(target[1]))
        self.tolerance = float(tolerance)
        self.divisor = divisor if divisor in DIVISORS else 1
        self.patience = float(patience)
        self.outcome = WAIT                       # WAIT while searching, then HOME or LOST
        self._tried = [self.divisor]              # every divisor asked with, in order
        self._last: tuple[float, float] | None = None   # the latest report since the last request

    # -- what to ask for ---------------------------------------------------------------

    @property
    def request(self) -> tuple[int, int]:
        """Where to ask the window system to put the pointer now."""
        return round(self.target[0] / self.divisor), round(self.target[1] / self.divisor)

    # -- what came back ----------------------------------------------------------------

    def heard(self, x: float, y: float) -> str:
        """The desktop reports the pointer at (x, y), after it was shown."""
        if self.outcome != WAIT:
            return self.outcome
        self._last = (float(x), float(y))
        # With a divisor above 1 the request is nowhere near the target, so a
        # report at the target can only be the pointer itself: no need to wait.
        if self.divisor > 1 and self._near(self._last, self.target):
            self.outcome = HOME
        return self.outcome

    def waited(self, seconds: float) -> str:
        """*seconds* have passed since the request was made."""
        if self.outcome != WAIT:
            return self.outcome
        if seconds < self.patience:
            return WAIT
        if self._last is not None and self._near(self._last, self.target):
            self.outcome = HOME
            return HOME
        return self._ask_with(self._scale_seen() or self._untried())

    # -- the search --------------------------------------------------------------------

    def _ask_with(self, divisor: int | None) -> str:
        if divisor is None or len(self._tried) >= MAX_REQUESTS:
            self.outcome = LOST
            return LOST
        self.divisor = divisor
        self._tried.append(divisor)
        self._last = None
        return AGAIN

    def _untried(self) -> int | None:
        return next((d for d in DIVISORS if d not in self._tried), None)

    def _scale_seen(self) -> int | None:
        """The scale the last report shows: the pointer at that many times the request.

        None if there was no report, or it is no whole multiple of the request
        (a hand moving a pointer that stayed where it was), or the multiple is
        the divisor in use (then the pointer would be at the target).
        """
        if self._last is None:
            return None
        rx, ry = self.request
        for scale in DIVISORS:
            if scale != self.divisor and self._near(self._last, (rx * scale, ry * scale)):
                return scale
        return None

    def _near(self, a: tuple[float, float], b: tuple[float, float]) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= self.tolerance
