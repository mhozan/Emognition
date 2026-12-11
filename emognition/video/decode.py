# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Decoding a stretch of a video into memory, at the size it will be shown.

A trial shows a few seconds of picture, so the whole stretch is decoded before
the trial starts -- nothing is decoded while a clip plays, and a replay costs
nothing. ffmpeg does the work in one pass:

* it seeks near the stretch, keeping the file's own timestamps (``-copyts``);
* a ``select`` filter keeps exactly the frames whose time falls in it,
  including the frame already on screen when the stretch begins;
* ``scale`` resizes them to the size on screen (after any rotation the file
  asks for), and ``vflip`` stores them bottom row first, as OpenGL reads them;
* ``showinfo`` reports each kept frame's timestamp, so every frame's time is
  the decoder's own -- reordered frames and variable frame rates need nothing
  special.

The pixels come through a pipe straight into one preallocated numpy array.
"""

from __future__ import annotations

import bisect
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .ffmpeg import VideoError, finish, spawn
from .probe import probe

# How far before the stretch ffmpeg is asked to seek (it then decodes from the
# keyframe before that and drops what it doesn't need).
_SEEK_MARGIN_S = 1.0
_PTS = re.compile(r"Parsed_showinfo.*?\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:(-?[\d.e+-]+)")


class DecodeStopped(VideoError):
    """A decode was stopped on request before it finished."""


@dataclass(frozen=True, slots=True)
class DecodedClip:
    """The frames of one stretch of video, ready for the screen."""

    frames: np.ndarray                # (n, height, width, 3) uint8 RGB, bottom row first
    times: tuple[float, ...]          # when each frame starts, seconds from the stretch's start
    complete: bool                    # every frame of the stretch was decoded

    @property
    def size(self) -> tuple[int, int]:
        """(width, height) in pixels."""
        return self.frames.shape[2], self.frames.shape[1]

    @property
    def nbytes(self) -> int:
        return int(self.frames.nbytes)

    def frame_index_at(self, t: float) -> int:
        """The frame showing at *t* seconds into the stretch (the first before 0, the last after the end)."""
        return max(0, min(len(self.times) - 1, bisect.bisect_right(self.times, t) - 1))


def stretch_frames(frame_times: tuple[float, ...], start_s: float, duration_s: float) -> tuple[int, int]:
    """The first and last frame (indices) of the stretch ``[start_s, start_s + duration_s)``.

    The first is the frame already on screen at *start_s*; the last, the last
    one that starts before the stretch ends.
    """
    first = max(0, bisect.bisect_right(frame_times, start_s) - 1)
    last = max(first, bisect.bisect_left(frame_times, start_s + duration_s) - 1)
    return first, min(last, len(frame_times) - 1)


def fit_size(aspect: float, box: tuple[int, int]) -> tuple[int, int]:
    """The largest size of *aspect* (width/height) inside *box*, in even pixels (>= 2)."""
    width, height = box
    if aspect <= 0 or width <= 0 or height <= 0:
        raise ValueError("a picture size needs a positive aspect and box")
    if width / height > aspect:
        width = height * aspect
    else:
        height = width / aspect
    return max(2, int(width) // 2 * 2), max(2, int(height) // 2 * 2)


def budget_size(size: tuple[int, int], n_frames: int, budget_bytes: int) -> tuple[int, int]:
    """*size*, shrunk (keeping its shape) until *n_frames* RGB frames fit in *budget_bytes*."""
    width, height = size
    need = n_frames * width * height * 3
    if need <= budget_bytes:
        return size
    scale = (budget_bytes / need) ** 0.5
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def decode_stretch(
    path: str,
    start_s: float,
    duration_s: float,
    size: tuple[int, int],
    *,
    should_stop: Callable[[], bool] | None = None,
) -> DecodedClip:
    """Decode the frames shown from *start_s* for *duration_s* (the video's clock) at *size*.

    Raises:
        DecodeStopped: if *should_stop* said so before the last frame.
        VideoError: if the file can't be decoded.
    """
    info = probe(path)
    first, last = stretch_frames(info.frame_times, start_s, duration_s)
    n = last - first + 1
    width, height = size
    # Times on the file's own clock (what select and showinfo see with -copyts).
    origin = info.first_frame_s
    gaps = np.diff(info.frame_times) if info.n_frames > 1 else np.array([info.duration or 0.04])
    slack = max(1e-4, float(np.min(gaps)) / 4)
    t0 = origin + info.frame_times[first] - slack
    t1 = origin + info.frame_times[last] + slack
    seek = max(0.0, origin + info.frame_times[first] - _SEEK_MARGIN_S)
    args = ["-nostdin", "-hide_banner", "-loglevel", "info", "-nostats"]
    if seek > 0:
        args += ["-ss", f"{seek:.6f}"]
    args += ["-copyts", "-i", path, "-map", "0:V:0", "-an", "-sn", "-dn",
             "-vf", f"select='between(t\\,{t0:.6f}\\,{t1:.6f})',showinfo,"
                    f"scale={width}:{height}:flags=area,setsar=1,vflip",
             "-fps_mode", "passthrough", "-frames:v", str(n),
             "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    frames = np.empty((n, height, width, 3), dtype=np.uint8)
    with tempfile.TemporaryFile() as log:          # a file, not a pipe: it can never fill up
        proc = spawn(args, low_priority=True, stderr=log)
        try:
            got = _read_frames(proc, frames, should_stop)
        finally:
            finish(proc, kill=True)
        if got < n and should_stop is not None and should_stop():
            raise DecodeStopped(f"Decoding {os.path.basename(path)} was stopped.")
        log.seek(0)
        stderr = log.read().decode("utf-8", "replace")
    if got == 0:
        last_line = stderr.strip().splitlines()[-1] if stderr.strip() else ""
        raise VideoError(f"Cannot decode {os.path.basename(path)}: {last_line}")
    times = _frame_times(stderr, got) or [info.frame_times[first + k] + origin for k in range(got)]
    window_start = origin + start_s
    return DecodedClip(frames[:got], tuple(t - window_start for t in times), complete=got == n)


def _read_frames(proc, frames: np.ndarray, should_stop: Callable[[], bool] | None) -> int:
    """Fill *frames* from ffmpeg's output; return how many whole frames arrived."""
    flat = memoryview(frames.reshape(-1))
    frame_bytes = frames[0].nbytes if len(frames) else 0
    filled = 0
    while filled < len(flat):
        if should_stop is not None and should_stop():
            break
        read = proc.stdout.readinto(flat[filled:])
        if not read:
            break
        filled += read
    return filled // frame_bytes if frame_bytes else 0


def _frame_times(stderr: str, count: int) -> list[float]:
    """Each output frame's time (file clock) from showinfo's lines; [] if they don't add up."""
    times = {int(n): float(t) for n, t in _PTS.findall(stderr)}
    if len(times) < count:
        return []
    return [times[k] for k in range(count)]


def filmstrip(path: str, n: int, height: int) -> list[np.ndarray]:
    """*n* frames spread evenly over the video, *height* pixels tall (top row first), for Calibration."""
    info = probe(path)
    width = max(2, int(round(height * info.display_aspect)) // 2 * 2)
    picks = sorted({round(k * (info.n_frames - 1) / max(1, n - 1)) for k in range(n)})
    strips = []
    for index in picks:
        clip = decode_stretch(path, info.frame_times[index], 1e-6, (width, height))
        strips.append(clip.frames[0][::-1])
    return strips
