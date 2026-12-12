#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""A hand for the private desktop (desktop.sh): REAL pointer motion and button presses.

They go in through the compositor's remote desktop interface, so the desktop
treats them as it treats a mouse. That is the point: under Xwayland a pointer
"moved" by an X client (``XWarpPointer``) only moves in the X server's
imagination, and a harness built on it proves nothing about where the pointer
really is.

Commands on stdin, one per line; each is answered with ``ok`` once the
compositor has taken it:

    rel DX DY          move the pointer by (DX, DY) -- desktop pixels, so DX times
                       the X server's scale in a window's own pixels
    stream DX DY N MS  N such moves, MS milliseconds apart, in the background
                       (a hand in motion while something else happens)
    btn CODE 0|1       a mouse button up/down (272 = left)
    quit

The session with the compositor lasts as long as this process: run it for the
whole test and feed it over a pipe (``Hand`` in session.py does).

Run with the system's Python (it has ``gi``, PyGObject; the project's
environment doesn't): ``/usr/bin/python3 hand.py``.
"""

import sys
import threading
import time

from gi.repository import Gio, GLib

NAME, SESSION = "org.gnome.Mutter.RemoteDesktop", "org.gnome.Mutter.RemoteDesktop.Session"
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)


def call(path, interface, method, args=None, reply=None):
    return bus.call_sync(NAME, path, interface, method, args, reply, Gio.DBusCallFlags.NONE, 5000, None)


def move(dx: float, dy: float) -> None:
    call(session, SESSION, "NotifyPointerMotionRelative", GLib.Variant("(dd)", (dx, dy)))


def stream(dx: float, dy: float, count: int, pause_ms: float) -> None:
    for _ in range(count):
        move(dx, dy)
        time.sleep(pause_ms / 1000.0)


(session,) = call("/org/gnome/Mutter/RemoteDesktop", NAME, "CreateSession", None, GLib.VariantType("(o)")).unpack()
call(session, SESSION, "Start")
print("ready", flush=True)
for line in sys.stdin:
    parts = line.split()
    if not parts:
        continue
    if parts[0] == "quit":
        break
    if parts[0] == "rel":
        move(float(parts[1]), float(parts[2]))
    elif parts[0] == "stream":
        threading.Thread(target=stream, daemon=True,
                         args=(float(parts[1]), float(parts[2]), int(parts[3]), float(parts[4]))).start()
    elif parts[0] == "btn":
        call(session, SESSION, "NotifyPointerButton", GLib.Variant("(ib)", (int(parts[1]), parts[2] == "1")))
    print("ok", flush=True)
call(session, SESSION, "Stop")
