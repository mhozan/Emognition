# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Where a sound file belongs in its video: the one rule, for calibration and sessions.

A stimulus's sound may be a separate file beside its video (``x.wav`` + ``x.mp4``).
Nothing in the files says how the two line up, so Emognition decides it once,
here:

* **A separate sound file starts with the first frame.** That is how databases
  publish their audio (RAVDESS's ``.wav`` files are exactly as long as their
  videos), so an untouched pair needs nothing else.
* **Unless calibration says otherwise.** Trimming silence shortens the sound
  file; ``calibration.json`` then records where its first sample falls in the
  video (``video_start_s``), and the player shows only that stretch.
* **Otherwise, lengths that differ are an error, never a guess.** A trimmed
  ``.wav`` beside an untrimmed video with no record would play out of step for
  every participant, silently. So when a separate sound file and its video
  differ in length by more than :data:`PAIR_TOLERANCE_S` and no record explains
  it, calibration refuses to write and a session refuses to show the picture.

A record only counts if it still matches the files: a sound file edited after
calibration no longer has the recorded length, and its record no longer says
where it belongs.

:func:`lag_between` compares a separate sound file with the video's own sound
track, which differ when an encoder added a delay the file doesn't declare (the
RAVDESS videos' own sound is one frame behind their published recordings). It
is for information: the separate file's timing is the one used.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# A separate sound file and its video "have the same length" within this. Viewers
# start to notice a voice leading the lips by roughly this much, and an untouched
# pair is far closer (RAVDESS: identical to the sample); a trimmed file is
# hundreds of milliseconds shorter.
PAIR_TOLERANCE_S = 0.050
# A calibration record still matches its files within this (copies are exact;
# this only absorbs rounding in the record).
RECORD_TOLERANCE_S = 0.002


@dataclass(frozen=True, slots=True)
class SoundRecord:
    """What calibration.json says about one calibrated sound file and its video."""

    duration_s: float            # the calibrated sound file's length
    video_start_s: float         # where its first sample falls in the video
    video_duration_s: float      # the video's length when the record was written


@dataclass(frozen=True, slots=True)
class SoundPlacement:
    """Where a stimulus's sound starts in its video, or why it can't be shown."""

    start_s: float = 0.0
    problem: str = ""            # non-empty: don't present the picture; this says why

    @property
    def ok(self) -> bool:
        return not self.problem


def where_sound_starts(
    sound_duration: float,
    video_duration: float,
    *,
    record: SoundRecord | None = None,
    sound_in_video: bool = False,
    sound_name: str = "the sound file",
    video_name: str = "the video",
) -> SoundPlacement:
    """Place a stimulus's sound in its video (see the module docstring).

    Args:
        sound_duration: The sound's length, in seconds.
        video_duration: The video's length (first frame to the end of the last).
        record: calibration.json's entry for this sound file and video, if any.
        sound_in_video: True when the sound *is* the video's own track (no
            separate file): it is on the picture's clock by construction.
        sound_name, video_name: File names, for the message.
    """
    if sound_in_video:
        return SoundPlacement(0.0)
    if record is not None:
        if abs(record.duration_s - sound_duration) > RECORD_TOLERANCE_S:
            return SoundPlacement(problem=(
                f"{sound_name} is not the file calibration wrote (it lasts {sound_duration:.3f} s; "
                f"calibration.json says {record.duration_s:.3f} s). Calibrate the folder again."))
        if abs(record.video_duration_s - video_duration) > RECORD_TOLERANCE_S:
            return SoundPlacement(problem=(
                f"{video_name} is not the video calibration saw (it lasts {video_duration:.3f} s; "
                f"calibration.json says {record.video_duration_s:.3f} s). Calibrate the folder again."))
        return SoundPlacement(record.video_start_s)
    if abs(sound_duration - video_duration) > PAIR_TOLERANCE_S:
        return SoundPlacement(problem=(
            f"{sound_name} lasts {sound_duration:.2f} s but {video_name} lasts {video_duration:.2f} s, "
            "and no calibration.json says where the sound belongs in the video. Use the untrimmed "
            "sound file, or remove it to use the video's own sound."))
    return SoundPlacement(0.0)


# -- comparing two recordings of one sound -------------------------------------------

_LAG_RATE = 8000            # both sounds are compared at this rate (0.125 ms steps)
_LAG_SECONDS = 10.0         # at most this much of each is compared
_LAG_RANGE_S = 0.5          # lags beyond this aren't looked for


def _mono_at(samples: np.ndarray, rate: int, new_rate: int) -> np.ndarray:
    """*samples* mixed to mono and linearly resampled to *new_rate* (enough for timing)."""
    mono = np.asarray(samples, dtype=np.float64)
    if mono.ndim == 2:
        mono = mono.mean(axis=1)
    mono = mono[: int(_LAG_SECONDS * rate)]
    n = int(mono.size * new_rate / rate)
    if n < 2:
        return np.zeros(0)
    return np.interp(np.arange(n) * rate / new_rate, np.arange(mono.size), mono)


def lag_between(a: np.ndarray, rate_a: int, b: np.ndarray, rate_b: int) -> tuple[float, float] | None:
    """How much later *b* plays the same sound as *a*: ``(seconds, similarity)``, or None.

    Cross-correlation over the first seconds of each; *similarity* (0..1) is the
    correlation at that lag -- near 1 for two copies of one recording. ``None``
    when either is silent or too short to tell.
    """
    x, y = _mono_at(a, rate_a, _LAG_RATE), _mono_at(b, rate_b, _LAG_RATE)
    n = min(x.size, y.size)
    if n < _LAG_RATE // 10:
        return None
    x, y = x[:n] - x[:n].mean(), y[:n] - y[:n].mean()
    norm = float(np.linalg.norm(x) * np.linalg.norm(y))
    if norm < 1e-12:
        return None
    size = 1 << int(np.ceil(np.log2(2 * n)))
    corr = np.fft.irfft(np.fft.rfft(y, size) * np.conj(np.fft.rfft(x, size)), size)
    reach = min(int(_LAG_RANGE_S * _LAG_RATE), n - 1)
    lags = np.concatenate([np.arange(0, reach + 1), np.arange(-reach, 0)])
    values = np.concatenate([corr[: reach + 1], corr[-reach:]])
    best = int(np.argmax(values))
    return float(lags[best] / _LAG_RATE), float(values[best] / norm)
