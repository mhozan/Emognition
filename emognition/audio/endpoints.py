# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Finding where speech starts and ends in a clip (and setting the silence around it).

Why this matters for the science: reaction time is most meaningful measured from
the **audio offset** -- the instant the participant has heard the whole word. If a
recording has a second of trailing silence, "offset" is a second too late and RTs
are inflated/unreliable. So we detect the real speech onset/offset and trim.

And the other side of that coin: a recording cut close to the speech -- 20 ms
of silence after the last word where its neighbours have 100 -- lets answers in
80 ms sooner than they do. Giving every clip the *same* margin means cutting a
long silence down to it and padding a short one up to it
(:func:`silence_bounds`, :func:`take`).

Method (simple, robust, dependency-free): slide a short window over the signal,
take each frame's RMS, and call a frame "speech" if it's within ``threshold_db``
of the loudest frame. The onset is the first such frame, the offset the last.
A relative threshold (vs. the clip's own peak) adapts to each recording's level.
"""

from __future__ import annotations

import numpy as np

from .loudness import to_mono


def frame_rms(mono: np.ndarray, rate: int, frame_ms: float = 20.0,
              hop_ms: float = 10.0) -> tuple[np.ndarray, int, int]:
    """Short-time RMS: one value per *frame_ms* window, every *hop_ms*.

    Returns ``(energies, frame, hop)`` with *frame* and *hop* in samples. This
    is what :func:`detect_endpoints` decides on, so the calibration window
    plots exactly the curve the detector saw.

    Every frame's sum of squares comes from one running sum -- the sum over
    samples ``s .. s + frame - 1`` is ``cum[s + frame - 1] - cum[s - 1]`` -- so
    the cost is one pass over the samples however much the frames overlap (it
    used to be a Python loop over frames: 5x slower on a 2 s clip). The running
    sum is float64 and built in place, so even a long file needs one temporary;
    a rounding residue below zero is clamped.
    """
    frame = max(1, int(rate * frame_ms / 1000.0))
    hop = max(1, int(rate * hop_ms / 1000.0))
    if mono.shape[0] < frame:
        return np.zeros(0), frame, hop
    cum = np.square(mono, dtype=np.float64)
    np.cumsum(cum, out=cum)
    starts = np.arange(0, mono.shape[0] - frame + 1, hop)
    ends = cum[starts + frame - 1]
    begins = np.empty_like(ends)
    begins[0] = 0.0                                      # the first frame starts at sample 0
    begins[1:] = cum[starts[1:] - 1]
    return np.sqrt(np.maximum(ends - begins, 0.0) / frame), frame, hop


def detect_endpoints(
    samples: np.ndarray,
    rate: int,
    *,
    threshold_db: float = -40.0,
    frame_ms: float = 20.0,
    hop_ms: float = 10.0,
) -> tuple[float, float]:
    """Return ``(onset_s, offset_s)`` -- the speech span within the clip.

    Args:
        samples: Audio, mono or multichannel (analysed in mono).
        rate: Sample rate (Hz).
        threshold_db: A frame counts as speech if its RMS is within this many dB
            of the loudest frame (default -40 dB below peak).
        frame_ms / hop_ms: Analysis window length and step.

    If the clip is effectively silent, returns ``(0.0, duration)`` so nothing is
    trimmed.
    """
    mono = to_mono(samples)
    energies, frame, hop = frame_rms(mono, rate, frame_ms, hop_ms)
    return endpoints_from_rms(energies, frame, hop, mono.shape[0], rate, threshold_db=threshold_db)


def endpoints_from_rms(
    energies: np.ndarray,
    frame: int,
    hop: int,
    n_samples: int,
    rate: int,
    *,
    threshold_db: float = -40.0,
) -> tuple[float, float]:
    """The speech span from a :func:`frame_rms` curve (the second half of
    :func:`detect_endpoints`, for a caller that has the curve already)."""
    duration = n_samples / rate
    if energies.size == 0:
        return 0.0, duration
    peak = float(energies.max())
    if peak <= 0.0:
        return 0.0, duration

    threshold = peak * (10.0 ** (threshold_db / 20.0))
    above = np.flatnonzero(energies >= threshold)
    if above.size == 0:
        return 0.0, duration

    first_frame, last_frame = int(above[0]), int(above[-1])
    onset_s = (first_frame * hop) / rate
    # offset is the END of the last speech frame.
    offset_s = min(duration, (last_frame * hop + frame) / rate)
    return onset_s, offset_s


def speech_span(path: str, **kwargs) -> tuple[float, float]:
    """:func:`detect_endpoints` for a stimulus's sound: ``(onset_s, offset_s)`` from its start.

    *path* may be a sound file or a video (its sound, on the picture's clock).
    """
    from .source import read_audio

    samples, rate = read_audio(path, dtype="float32", always_2d=True)
    return detect_endpoints(samples, rate, **kwargs)


def silence_bounds(n: int, rate: int, onset_s: float, offset_s: float, pad_s: float = 0.10, *,
                   start: bool = True, end: bool = True, pad_end_s: float | None = None,
                   pad: bool = True) -> tuple[int, int]:
    """Where a clip with its margins of silence begins and ends: ``[first, last)``, in the recording's samples.

    Trimming and padding are two sides of one coin. A side that is chosen
    (*start*, *end*) gets exactly its margin of silence -- *pad_s* before the
    speech, *pad_end_s* after it (the same as before it, unless given) -- so
    the range begins ``pad_s`` before the onset wherever that falls: inside the
    recording (what comes before it is trimmed) or before its first sample
    (*first* is negative: that much silence is to be added). Likewise *last*
    may lie beyond *n*. :func:`take` reads such a range.

    With *pad* False the range stays inside the recording: a longer silence is
    trimmed, a shorter one is left as it is. That is how a stimulus with a
    picture is treated -- a video has no frames to show before its first or
    after its last -- and it is all calibration did before it could pad. A
    video's picture is cut at exactly ``first / rate``, so sound and picture
    stay together.

    A side that isn't chosen keeps the recording's own edge. ``(0, n)`` --
    everything, as recorded -- when the range is degenerate.
    """
    after = pad_s if pad_end_s is None else pad_end_s
    first = int(round((onset_s - pad_s) * rate)) if start else 0
    last = int(round((offset_s + after) * rate)) if end else n
    if not pad:
        first, last = max(0, first), min(n, last)
    return (first, last) if last > first else (0, n)


def take(samples: np.ndarray, first: int, last: int) -> np.ndarray:
    """``samples[first:last]`` for a range that may reach outside the recording: silence fills the rest.

    The other half of :func:`silence_bounds`. What lies inside the recording
    is the recording, untouched; before its first sample and after its last
    comes digital silence, in the recording's own sample type and channels.

    Nothing new is heard at the joins. Before a file starts and after it ends
    a sound device plays silence anyway, so the step from zero to the first
    sample (and from the last one back to zero) is the one that was always
    there: it only comes a little later, or earlier.
    """
    n = samples.shape[0]
    inside = samples[max(first, 0):min(last, n)]
    before, after = max(0, -first), max(0, last - n)
    if not (before or after):
        return inside

    def silence(count: int) -> np.ndarray:
        return np.zeros((count,) + samples.shape[1:], dtype=samples.dtype)

    return np.concatenate([silence(before), inside, silence(after)])


def trim_bounds(n: int, rate: int, onset_s: float, offset_s: float, pad_s: float = 0.10, *,
                start: bool = True, end: bool = True, pad_end_s: float | None = None) -> tuple[int, int]:
    """The samples :func:`trim_samples` keeps, as ``[first, last)`` of *n*: trimming alone.

    :func:`silence_bounds` held inside the recording -- each side cut down to
    its margin, and a side with less than its margin left as it is.
    """
    return silence_bounds(n, rate, onset_s, offset_s, pad_s, start=start, end=end,
                          pad_end_s=pad_end_s, pad=False)


def trim_samples(
    samples: np.ndarray,
    rate: int,
    onset_s: float,
    offset_s: float,
    pad_s: float = 0.10,
) -> np.ndarray:
    """Return the clip cut to ``[onset_s - pad, offset_s + pad]`` (clamped).

    100 ms is conservative: enough to protect soft-onset fricatives and
    plosive release bursts without adding perceptible dead air. Works for
    mono and multichannel.
    """
    start, end = trim_bounds(samples.shape[0], rate, onset_s, offset_s, pad_s)
    return samples[start:end]
