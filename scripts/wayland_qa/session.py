# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""A whole session on the private desktop (desktop.sh), answered by a real hand.

    scripts/wayland_qa/desktop.sh --scale 1.25 \\
        .venv/bin/python scripts/wayland_qa/session.py [--hand still|wander|moving] [--trace] [-- SESSION ARGS]

The question it answers: with the faces on a circle, does every answer really
start with the pointer at the circle's centre on this desktop, at this scale --
and does the app know? (See emognition/ui/pointer.py for why that is not a
given under Wayland.)

Nothing is emulated inside the program. The pointer is moved and the button
pressed through the compositor (hand.py), as a mouse would, so where the
pointer truly is can be read independently of what the app believes:

* a few frames after an answer opens the hand moves by one step, and the
  position the desktop then reports is the pointer's true place;
* ``--hand wander``: during each clip the hidden pointer is moved about;
* ``--hand moving``: the hand is in motion at the moment the answer opens (the
  true place is then read three frames after the opening, hand and all).

The session is a short, silent one (picture only: no sound device is opened)
with the bundled audiovisual samples; anything after ``--`` is passed on to
Emognition and wins over these defaults. ``--trace`` prints, for each answer,
what the app asked the window system for and what it was told, with the
milliseconds since the answer opened.

The exit status is 0 if every answer truly started at the centre and the app
counted it so, 1 otherwise.

It reaches into the session's window (``TestExperiment._await_response`` and
friends) to know when to act: a tool for this repository, to be kept in step
with emognition/ui/experiment_window.py.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

parser = argparse.ArgumentParser(description="A session on the private desktop, answered by a real hand.")
parser.add_argument("--hand", choices=["still", "wander", "moving"], default="still",
                    help="what the hand does besides answering (default: still)")
parser.add_argument("--trace", action="store_true", help="print what the app asked for and was told, per answer")
parser.add_argument("--out", default=None, help="folder for the session's reports and qa.json (default: a new temporary one)")
parser.add_argument("session", nargs="*", help="after --: arguments for Emognition, on top of the defaults")
options = parser.parse_args()
out = options.out or tempfile.mkdtemp(prefix="emognition-wayland-qa-")
os.makedirs(out, exist_ok=True)
session_args = ["--participant", "sub-qa", "--experimenter", "qa", "--save-dir", os.path.join(out, "save"),
                "--stimulus-dir", "bundled:audiovisual", "--modality", "video", "--emotions", "hap,sad,ang",
                "--fullscreen", "--seed", "11", *options.session]

from emognition.runtime import bootstrap  # noqa: E402

bootstrap()
from psychopy import visual  # noqa: E402

import emognition.io as emognition_io  # noqa: E402
from emognition import app  # noqa: E402
from emognition.ui import experiment_window  # noqa: E402
from emognition.ui import pointer as pointer_module  # noqa: E402

emognition_io.open_path = lambda *_args, **_kwargs: None      # no report is opened in a browser

LEFT_BUTTON = 272                 # the mouse's left button, as the kernel numbers it
# When, in screen refreshes after a phase began, the hand does what.
FIRST_MOVE, MEASURE_GAIN, CLICK_FROM = 20, 24, 30        # on a button's screen (Begin, Next...)
NUDGE, READ_TRUE_PLACE, ANSWER_FROM = 8, 11, 14          # after an answer opened
LATER = 14                                               # ...all of it this much later for a hand in motion
READ_MOVING = 5                                          # a hand in motion: its true place, this soon after
REST = 12                                                # refreshes between two clicks


class Hand:
    """The real hand: hand.py, kept running and fed over a pipe."""

    def __init__(self) -> None:
        python = os.environ.get("WAYLAND_QA_PYTHON", "/usr/bin/python3")
        self._process = subprocess.Popen([python, os.path.join(HERE, "hand.py")], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True)
        if self._process.stdout.readline().strip() != "ready":
            raise SystemExit("session.py: the hand didn't start. Is this running inside desktop.sh?")

    def do(self, command: str) -> None:
        self._process.stdin.write(command + "\n")
        self._process.stdin.flush()
        if self._process.stdout.readline().strip() != "ok":
            raise SystemExit(f"session.py: the hand didn't take {command!r}")

    def stop(self) -> None:
        try:
            self._process.stdin.write("quit\n")
            self._process.stdin.flush()
        except Exception:  # noqa: BLE001
            pass


hand = Hand()
# What the hooks below share: the session's window, the phase it is in and how many
# refreshes into it, what to click, and what was found.
state = {"exp": None, "phase": "", "frame": 0, "trial": 0, "target": None, "button": None,
         "gain": None, "release_in": 0, "rest_until": 0, "streamed": False, "clip_began": 0.0,
         "clip_seconds": 0.0, "first_seen": None, "now": None, "answers": []}
trace: list[list] = []            # per answer: (milliseconds since it opened, what, details...)
trace_began = [0.0]


def seen(win) -> tuple[float, float]:
    """Where the window was last told the pointer is: pixels from its top-left corner."""
    handle = win.winHandle
    return float(handle._mouse_x), float(handle.height - handle._mouse_y)


def in_pixels(win, place) -> tuple[float, float]:
    """A place in the window's height units, in pixels from its top-left corner."""
    width, height = (float(v) for v in win.size)
    return width / 2 + place[0] * height, height / 2 - place[1] * height


def step_towards(win, goal, most: float = 140.0) -> bool:
    """One movement of the hand towards *goal* (pixels); True once the pointer is there."""
    here = seen(win)
    dx, dy = goal[0] - here[0], goal[1] - here[1]
    far = math.hypot(dx, dy)
    if far < 4:
        return True
    part = min(1.0, most / far) / (state["gain"] or 1.0)
    hand.do(f"rel {dx * part:.2f} {dy * part:.2f}")
    return False


def measure_gain(win) -> None:
    """How many of the window's pixels one unit of hand movement is (about the display's scale)."""
    win.winHandle.dispatch_events()
    before = seen(win)
    hand.do("rel 40 0")
    for _ in range(3):
        _flip(win)
    win.winHandle.dispatch_events()
    state["gain"] = max(0.25, abs(seen(win)[0] - before[0]) / 40.0)
    hand.do("rel -40 0")


def click(frame: int) -> None:
    """Button down now, up two refreshes on, and no other click for a while."""
    hand.do(f"btn {LEFT_BUTTON} 1")
    state["release_in"], state["rest_until"] = 2, frame + REST


# -- knowing what the session is doing ---------------------------------------------------

_await_response = experiment_window.TestExperiment._await_response
_wait_for_button = experiment_window.TestExperiment._wait_for_button
_play = experiment_window.TestExperiment._play
_flip = visual.Window.flip


def await_response(self, exclude=frozenset(), prompt=None, can_replay=None):
    choices = [button for button in self.buttons if button.emotion not in exclude]
    state.update(exp=self, phase="answer", frame=0, rest_until=0, target=choices[state["trial"] % len(choices)])
    try:
        return _await_response(self, exclude, prompt, can_replay)
    finally:
        state["phase"] = ""
        state["trial"] += 1


def wait_for_button(self, button, backdrop):
    place = getattr(button, "_pos", None)
    if place is None:
        place = tuple(float(v) for v in button._shape.pos)
    state.update(exp=self, phase="button", frame=0, rest_until=0, button=place)
    try:
        return _wait_for_button(self, button, backdrop)
    finally:
        state["phase"] = ""


def play(self, duration):
    state.update(exp=self, phase="clip", frame=0, streamed=False, clip_began=time.time(), clip_seconds=float(duration))
    try:
        return _play(self, duration)
    finally:
        state["phase"] = ""


def flip(self, *args, **kwargs):
    """Every refresh: let the hand do what is due in the session's present phase."""
    exp = state["exp"]
    if state["release_in"]:
        state["release_in"] -= 1
        if not state["release_in"]:
            hand.do(f"btn {LEFT_BUTTON} 0")
    if exp is not None and state["phase"]:
        state["frame"] += 1
        frame = state["frame"]
        if state["phase"] == "button":
            on_a_button(self, frame)
        elif state["phase"] == "clip":
            during_a_clip(frame)
        else:
            after_an_answer_opened(self, exp, frame)
    return _flip(self, *args, **kwargs)


def on_a_button(win, frame: int) -> None:
    if state["gain"] is None and frame == FIRST_MOVE:
        hand.do("rel 3 3")                         # the first movement: the window learns where the pointer is
    elif state["gain"] is None and frame == MEASURE_GAIN:
        measure_gain(win)
    elif frame >= CLICK_FROM and not state["release_in"] and frame >= state["rest_until"]:
        if step_towards(win, in_pixels(win, state["button"])):
            click(frame)


def during_a_clip(frame: int) -> None:
    if options.hand == "wander" and 5 < frame < 60 and frame % 3 == 0:
        hand.do(f"rel {-9 if (frame // 20) % 2 else 13} {7 if (frame // 30) % 2 else -5}")
    if (options.hand == "moving" and not state["streamed"]
            and time.time() - state["clip_began"] > state["clip_seconds"] - 0.15):
        # In motion for 0.4 s, across the opening of the answer (to the left and to the
        # right by turns, so that the pointer is never pinned to an edge of the screen).
        hand.do(f"stream {2 if state['trial'] % 2 else -2} 1 200 2")
        state["streamed"] = True


def after_an_answer_opened(win, exp, frame: int) -> None:
    moving = options.hand == "moving"
    later = LATER if moving else 0
    home = in_pixels(win, exp._home)
    if frame == 2:
        state["now"], state["first_seen"] = {"trial": state["trial"], "emotion": state["target"].emotion.name}, None
    if moving and frame == READ_MOVING:
        state["first_seen"] = seen(win)
    if not moving and frame == NUDGE:
        hand.do("rel 1 0")                         # one step: what is then reported is the pointer's true place
    if frame == READ_TRUE_PLACE + later:
        truly_at = state["first_seen"] or seen(win)
        knows = exp._pointer_home.started_at_home() if exp._pointer_home and not exp._home_by_click else None
        state["now"].update(
            home=[round(v) for v in home], truly_at=[round(v) for v in truly_at],
            truly_from_centre=bool(math.dist(truly_at, home) <= experiment_window._HOME_TOLERANCE * float(win.size[1])),
            app_says=knows, divisor=exp._pointer_home.divisor if exp._pointer_home else None,
            centre_button=bool(exp._home_by_click))
        state["answers"].append(state["now"])
    if frame >= ANSWER_FROM + later and not state["release_in"] and frame >= state["rest_until"]:
        if step_towards(win, in_pixels(win, state["target"].pos)):
            click(frame)


experiment_window.TestExperiment._await_response = await_response
experiment_window.TestExperiment._wait_for_button = wait_for_button
experiment_window.TestExperiment._play = play
visual.Window.flip = flip


# -- what the app asked for and was told (--trace) -----------------------------------------

def note(what: str, *details) -> None:
    if trace:
        trace[-1].append((round((time.monotonic() - trace_began[0]) * 1000), what, *details))


def follow_the_pointer_code() -> None:
    home = pointer_module.PointerHome
    send, ask, on_motion, search = home.send, home._ask, home._on_motion, home._search

    def traced_send(self):
        trace.append([])
        trace_began[0] = time.monotonic()
        note("send", f"divisor {self.divisor}", f"home {[round(v) for v in self._home_px]}")
        send(self)
        if self._started is not None:
            note("known at once", self._started)

    def traced_ask(self, place):
        note("ask", [round(v) for v in place])
        ask(self, place)

    def traced_motion(self, x, y, dx, dy):
        note("report", [round(x), round(self._height - y)])
        on_motion(self, x, y, dx, dy)

    def traced_search(self, reports):
        search(self, reports)
        if self._started is not None:
            note("home", f"divisor {self.divisor}")
        elif self._homing is None:
            note("gave up searching")

    home.send, home._ask, home._on_motion, home._search = traced_send, traced_ask, traced_motion, traced_search


if options.trace:
    follow_the_pointer_code()

# -- the session ---------------------------------------------------------------------------

code = None
try:
    code = app.main(session_args)
except SystemExit as exc:
    code = exc.code
finally:
    exp = state["exp"]
    pointer = exp.timing_summary().get("pointer") if exp is not None else None
    hand.stop()
    with open(os.path.join(out, "qa.json"), "w", encoding="utf-8") as fh:
        json.dump({"exit": code, "hand": options.hand, "gain": state["gain"], "answers": state["answers"],
                   "pointer": pointer, "trace": trace}, fh, indent=1, default=str)

answers = state["answers"]
truly = sum(1 for answer in answers if answer["truly_from_centre"])
for index, events in enumerate(trace):
    print(f"answer {index + 1}: " + " | ".join(f"{e[0]} ms {e[1]}" + (f" {' '.join(str(d) for d in e[2:])}" if len(e) > 2 else "")
                                             for e in events[:14]))
print(f"{len(answers)} answers; the pointer truly started at the centre in {truly}.")
print(f"The app's own count: {pointer}")
print(f"Reports and qa.json: {out}")
good = (code in (0, None) and answers and truly == len(answers) and pointer is not None
        and pointer["from_centre"] == pointer["mouse_answers"] == len(answers) and not pointer["by_click"])
print("OK" if good else "NOT OK")
sys.exit(0 if good else 1)
