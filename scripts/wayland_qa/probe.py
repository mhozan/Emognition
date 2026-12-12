# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Where does a pointer the program moves really land on this desktop? (Run inside desktop.sh.)

    scripts/wayland_qa/desktop.sh --scale 1.25 .venv/bin/python scripts/wayland_qa/probe.py

The measurement behind emognition/core/homing.py, worth repeating when the
desktop or its Xwayland is updated. For the circle's centre and for a point in
the top-left quarter of the screen, with the request divided by 1, 2 and 3, it
prints:

* what was asked for;
* what the X server echoed (it echoes every request, obliged or not);
* what the desktop reported once the pointer was shown again;
* where a step of the real hand then found the pointer: the truth.

As measured with mutter 50.1 and Xwayland 24.1.10: a visible pointer is never
moved; a hidden one lands at the X server's scale times the request (2 at
125 %...200 %) if that is inside the window, and is then reported; otherwise
nothing moves and nothing is reported.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, REPO)

from emognition.runtime import bootstrap  # noqa: E402

bootstrap()
from psychopy import visual  # noqa: E402
from pyglet.libs.x11 import xlib  # noqa: E402

from emognition.ui.geometry import ring_centre  # noqa: E402
from emognition.ui.pointer import window_system  # noqa: E402

hand = subprocess.Popen([os.environ.get("WAYLAND_QA_PYTHON", "/usr/bin/python3"),
                         os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand.py")],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
if hand.stdout.readline().strip() != "ready":
    raise SystemExit("probe.py: the hand didn't start. Is this running inside desktop.sh?")


def do(command: str) -> None:
    hand.stdin.write(command + "\n")
    hand.stdin.flush()
    assert hand.stdout.readline().strip() == "ok"


win = visual.Window(fullscr=True, units="height", color=(-0.3, -0.3, -0.3), allowGUI=True, screen=0, checkTiming=False)
handle = win.winHandle
display = handle._x_display
width, height = (int(v) for v in win.size)
reports: list[tuple[int, int]] = []          # every place the window is told the pointer is (from the top-left)
handle.push_handlers(on_mouse_motion=lambda x, y, dx, dy: reports.append((x, height - y)))


def frames(count: int = 3) -> None:
    for _ in range(count):
        win.flip()


def deliver() -> None:
    xlib.XSync(display, False)
    handle.dispatch_events()


def truly_at() -> tuple[int, int] | None:
    """One step of the real hand: the place then reported is where the pointer is."""
    del reports[:]
    do("rel 1 0")
    end = time.time() + 0.5
    while time.time() < end and not reports:
        handle.dispatch_events()
        time.sleep(0.002)
    return reports[-1] if reports else None


def move(target: tuple[int, int], divisor: int, hidden: bool = True) -> str:
    do("rel -9000 -9000")                    # park the pointer near the top-left corner, by hand
    do("rel 60 60")
    frames(6)
    win.mouseVisible = not hidden
    frames(4)
    deliver()
    del reports[:]
    asked = (target[0] // divisor, target[1] // divisor)
    handle.set_mouse_position(asked[0], height - asked[1])
    deliver()
    echo = reports[-1] if reports else None
    del reports[:]
    win.mouseVisible = True
    xlib.XFlush(display)
    frames(4)
    told = reports[-1] if reports else None
    found = truly_at()
    there = found is not None and abs(found[0] - target[0]) < 12 and abs(found[1] - target[1]) < 12
    return (f"  {'hidden ' if hidden else 'visible'} /{divisor}: asked {asked} | echo {echo} | the desktop then "
            f"reported {told} | truly at {found}{'  <- at the target' if there else ''}")


frames(40)
do("rel 3 3")                                # the first movement: the window learns where the pointer is
frames(20)
centre = ring_centre(width / height / 2.0)
targets = {"the circle's centre": (int(width / 2 + centre[0] * height), int(height / 2 - centre[1] * height)),
           "a point in the top-left quarter": (width // 5, height // 5)}
print(f"X screen {width}x{height}, window system: {window_system(handle)}", flush=True)
for name, target in targets.items():
    print(f"{name}, {target}:", flush=True)
    print(move(target, 1, hidden=False), flush=True)
    for divisor in (1, 2, 3):
        print(move(target, divisor), flush=True)
hand.stdin.write("quit\n")
hand.stdin.flush()
win.close()
