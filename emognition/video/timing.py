# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Showing a video in step with its sound: the arithmetic, apart from any window.

The screen refreshes at fixed instants; a picture can only change on one. So a
trial with a video works on that grid:

1. **The refresh period** is measured from the window's own recent refreshes
   (:func:`steady_period`): the median of the latest intervals, ignoring missed
   refreshes. Without a steady run -- a variable-refresh display, a busy
   computer -- the period is unknown and playback runs free (each frame is
   picked for the moment it is drawn).
2. **The start** is put on a refresh (:func:`onset_flip`): the sound is
   scheduled with PsychToolbox for exactly the instant the first frame appears,
   and the reaction-time clock starts there.
3. **Each refresh** shows the frame whose time span covers the *middle* of the
   refresh interval (:func:`frame_for_refresh`). Picking for the start instead
   would make a frame boundary that falls on a refresh flicker between two
   frames with the smallest timing noise; the middle leaves half a refresh of
   margin either way.

:class:`PlaybackLog` records what each refresh showed, and :func:`summarize`
says how it went against an ideal display: how late the first frame was,
how many refreshes came late, how many frames were never shown.
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

# A run of refresh intervals counts as steady when each is within this share
# of their median; this many of them are needed.
_STEADY_SHARE = 0.10
_STEADY_RUN = 30
_RECENT = 120


def steady_period(flip_times: Sequence[float], *, min_run: int = _STEADY_RUN) -> float | None:
    """The refresh period, from the latest refresh timestamps; ``None`` if not steady.

    Intervals far from the median -- a missed refresh is twice as long -- are
    left out; if fewer than *min_run* remain, the display isn't steady enough
    to schedule on.
    """
    recent = list(flip_times)[-(_RECENT + 1):]
    intervals = [b - a for a, b in zip(recent, recent[1:]) if b > a]
    if len(intervals) < min_run:
        return None
    median = sorted(intervals)[len(intervals) // 2]
    steady = [d for d in intervals if abs(d - median) <= _STEADY_SHARE * median]
    if len(steady) < min_run:
        return None
    return sum(steady) / len(steady)


def next_flip(last_flip: float, period: float | None, now: float) -> float:
    """When the next refresh after *now* happens: the last one plus whole periods.

    With no known period, "now": playback then picks frames for the moment
    they are drawn.
    """
    if period is None or period <= 0:
        return now
    steps = math.floor((now - last_flip) / period) + 1
    return last_flip + max(1, steps) * period


def onset_flip(last_flip: float, period: float | None, earliest: float) -> float:
    """The first refresh at or after *earliest*: where a clip starts."""
    if period is None or period <= 0:
        return earliest
    steps = math.ceil((earliest - last_flip) / period - 1e-9)
    return last_flip + max(1, steps) * period


def frame_for_refresh(times: Sequence[float], refresh_t: float, period: float | None) -> int:
    """The frame to draw for a refresh at *refresh_t* (seconds from the clip's start).

    It is the frame showing at the middle of that refresh interval; the first
    frame before the start, the last after the end.
    """
    t = refresh_t + (period / 2 if period else 0.0)
    return max(0, min(len(times) - 1, bisect.bisect_right(times, t) - 1))


@dataclass(slots=True)
class PlaybackLog:
    """What each refresh of one playback showed."""

    onset: float = 0.0                          # when the first frame was due (PTB clock)
    period: float | None = None
    refreshes: list[tuple[float, float, int]] = field(default_factory=list)   # (due, flipped, frame)

    def note(self, due: float, flipped: float, frame: int) -> None:
        """Record one refresh: when it was due, when the flip happened, which frame it showed."""
        self.refreshes.append((due, flipped, frame))


def summarize(log: PlaybackLog, times: Sequence[float], duration: float) -> dict:
    """How a playback went: first-frame delay, late refreshes, frames never shown (ms and counts).

    A refresh is *late* when it flipped more than half a period after it was
    due. A frame is *skipped* when an ideal display would have shown it during
    the clip and no refresh did.
    """
    if not log.refreshes:
        return {"late_start_ms": None, "late_refreshes": 0, "skipped_frames": 0, "frames_shown": 0}
    period = log.period
    first_due, first_flip, _ = log.refreshes[0]
    late = sum(1 for due, flipped, _ in log.refreshes if period and flipped - due > period / 2)
    shown = {frame for _, _, frame in log.refreshes}
    if period:
        ideal = {frame_for_refresh(times, k * period, period) for k in range(max(1, round(duration / period)))}
    else:
        ideal = shown
    return {
        "late_start_ms": round((first_flip - log.onset) * 1000.0, 3),
        "late_refreshes": late,
        "skipped_frames": len(ideal - shown),
        "frames_shown": len(shown),
    }


def session_summary(summaries: Sequence[dict], av_offset: float) -> dict:
    """A session's picture timing, from each playback's :func:`summarize` (for the reports)."""
    late = [s["late_start_ms"] for s in summaries if s["late_start_ms"] is not None]
    return {
        "playbacks": len(summaries),
        "late_start_ms_mean": round(sum(late) / len(late), 3) if late else None,
        "late_start_ms_max": round(max(late), 3) if late else None,
        "late_refreshes": sum(s["late_refreshes"] for s in summaries),
        "skipped_frames": sum(s["skipped_frames"] for s in summaries),
        "free_running_playbacks": sum(1 for s in summaries if s.get("free_running")),
        "av_offset_ms": round(av_offset * 1000.0, 3),
    }


def start_clock_at(clock, at: float) -> None:
    """Make a PsychoPy *clock* read 0 at *at* (PsychToolbox time) -- from one reading of the clock.

    ``reset(at - now)`` would read the clock twice (in reset, and to get "now");
    a thread switch between the two would put zero late. Reset, then move the
    zero by exactly the difference instead (``addTime`` moves the clock's base).
    """
    clock.reset()
    clock.addTime(clock.getLastResetTime() - at)
