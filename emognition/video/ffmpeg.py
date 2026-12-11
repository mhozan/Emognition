# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Running ffmpeg, the program that reads every video for Emognition.

Why a separate program instead of a Python video library? The ``imageio-ffmpeg``
package, already locked on all three systems (PsychoPy depends on it), ships one
self-contained ffmpeg executable per platform. Talking to it through pipes needs
nothing but the standard library and numpy, decodes every common format, and
keeps any decoding crash in another process -- never in the session.

Every ffmpeg started here:

* gets no console window on Windows, and nothing on its standard input;
* runs with the computer's own libraries in a frozen Linux build (see
  :func:`emognition.io.openfile.system_env`);
* is killed if Emognition exits while it still runs.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
from collections.abc import Sequence
from functools import lru_cache

from ..io.openfile import system_env

# Windows: start ffmpeg without opening a console window, and below the
# session's priority (decoding happens while the participant answers).
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_BELOW_NORMAL_PRIORITY_CLASS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
# Elsewhere: the nice value given to a low-priority ffmpeg (0 = normal, 19 = lowest).
_LOW_PRIORITY_NICE = 10

_live: set[subprocess.Popen] = set()        # ffmpegs started by spawn() and not yet finished
_live_lock = threading.Lock()


class VideoError(Exception):
    """A video couldn't be read; the message says which file and why, in plain words."""


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str:
    """The ffmpeg program to run.

    ``IMAGEIO_FFMPEG_EXE`` if it is set (a lab may prefer its own ffmpeg), else
    the one bundled with imageio-ffmpeg. Looked up on first use, never at import,
    so audio-only work never depends on it.

    Raises:
        VideoError: if no ffmpeg can be found.
    """
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise VideoError(
            "ffmpeg, which Emognition uses to read video, can't be found. Reinstall "
            "Emognition, or set IMAGEIO_FFMPEG_EXE to an ffmpeg program."
        ) from exc


def _base_kwargs(*, low_priority: bool = False) -> dict:
    """``subprocess`` options every ffmpeg gets (see the module docstring)."""
    kwargs: dict = {"env": system_env()}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = _CREATE_NO_WINDOW | (_BELOW_NORMAL_PRIORITY_CLASS if low_priority else 0)
    return kwargs


def last_line(stderr: bytes) -> str:
    """ffmpeg's last message: the one that says what went wrong."""
    lines = [line.strip() for line in stderr.decode("utf-8", "replace").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def run(args: Sequence[str], *, timeout: float = 120.0,
        input: bytes | None = None) -> subprocess.CompletedProcess:
    """Run ``ffmpeg <args>`` to the end; return its result (bytes on both pipes).

    *input*, if given, is written to ffmpeg's standard input (``pipe:0``);
    otherwise it gets none. A non-zero exit is returned, not raised: callers
    know what an error means for their file.

    Raises:
        VideoError: if ffmpeg can't be started or doesn't finish in *timeout* s.
    """
    cmd = [ffmpeg_exe(), *args]
    kwargs = _base_kwargs()
    if input is None:
        kwargs["stdin"] = subprocess.DEVNULL
    try:
        return subprocess.run(cmd, input=input, capture_output=True, timeout=timeout, check=False, **kwargs)
    except subprocess.TimeoutExpired as exc:
        raise VideoError(f"ffmpeg took longer than {timeout:.0f} s and was stopped.") from exc
    except OSError as exc:
        raise VideoError(f"ffmpeg could not be started: {exc}") from exc


def spawn(args: Sequence[str], *, low_priority: bool = False,
          stdout: int | None = subprocess.PIPE, stderr=subprocess.DEVNULL) -> subprocess.Popen:
    """Start ``ffmpeg <args>`` and return it running (for reading frames as they come).

    The process is remembered until :func:`finish` is called, and killed if
    Emognition exits first. *low_priority* lowers its scheduling priority, so a
    decode never competes with the participant's window.

    Raises:
        VideoError: if ffmpeg can't be started.
    """
    try:
        proc = subprocess.Popen([ffmpeg_exe(), *args], stdin=subprocess.DEVNULL, stdout=stdout,
                                stderr=stderr, **_base_kwargs(low_priority=low_priority))
    except OSError as exc:
        raise VideoError(f"ffmpeg could not be started: {exc}") from exc
    if low_priority and not sys.platform.startswith("win"):
        try:
            os.setpriority(os.PRIO_PROCESS, proc.pid, _LOW_PRIORITY_NICE)
        except (OSError, AttributeError):
            pass                     # it ran at normal priority: slower answers, nothing worse
    with _live_lock:
        _live.add(proc)
    return proc


def finish(proc: subprocess.Popen, *, kill: bool = False) -> None:
    """Wait for (or, with *kill*, stop) a spawned ffmpeg, close its pipes, forget it."""
    if kill and proc.poll() is None:
        proc.kill()
    for pipe in (proc.stdout, proc.stderr):
        if pipe is not None:
            pipe.close()
    try:
        proc.wait(timeout=5.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    with _live_lock:
        _live.discard(proc)


def live_processes() -> int:
    """How many spawned ffmpegs are still remembered (for tests and diagnostics)."""
    with _live_lock:
        return len(_live)


@atexit.register
def _kill_leftovers() -> None:
    """Never leave an ffmpeg running after Emognition has gone."""
    with _live_lock:
        leftovers = list(_live)
    for proc in leftovers:
        try:
            finish(proc, kill=True)
        except Exception:  # noqa: BLE001 -- exiting anyway
            pass


def ffmpeg_version() -> str:
    """ffmpeg's first ``-version`` line, e.g. ``ffmpeg version 7.0.2-static ...``."""
    result = run(["-hide_banner", "-version"], timeout=30.0)
    lines = result.stdout.decode("utf-8", "replace").splitlines()
    return lines[0].strip() if lines else ""
