# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""A stimulus's picture, as Calibration's Clip check shows it beside the sound.

For the selected clip the Clip check draws a strip of its video's frames above
the waveform, **on the sound's own time axis**: the stretch of video that plays
with the sound is decoded once, small, and the chart then picks the frame shown
at each point in time -- however wide the window is. Where speech starts on the
waveform, the face is seen to start talking.

For a sound file with a video beside it, :func:`lag_note` also says how the
video's own sound track lines up with that file, as placed (cross-correlation;
for information only -- sessions play the sound file). In RAVDESS, for
instance, the video's own sound is one frame (33 ms) later than its .wav.

Nothing here imports Qt or PsychoPy.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass

import numpy as np

from .preprocess import ClipSource

# The strip's frames: this many pixels tall, and at most this much memory
# (a long clip is decoded smaller instead).
PREVIEW_HEIGHT = 72
_PREVIEW_BUDGET = 16_000_000
# Below this similarity the two sounds aren't two copies of one recording.
_SAME_RECORDING = 0.5
_LINED_UP_S = 0.002


@dataclass(frozen=True, slots=True)
class PicturePreview:
    """What the Clip check shows of one stimulus's video."""

    summary: str                   # "1280×720 · 29.97 fps"
    frames: np.ndarray             # (n, height, width, 3) uint8, top row first
    times: tuple[float, ...]       # each frame's start, seconds on the sound's clock
    aspect: float                  # width / height, as shown
    lag_note: str = ""             # how the video's own sound lines up with a separate sound file

    def frame_at(self, t: float) -> int:
        """The frame on screen *t* seconds into the sound (the first before it starts)."""
        return max(0, min(len(self.times) - 1, bisect.bisect_right(self.times, t) - 1))


def lag_note(source: ClipSource) -> str:
    """One sentence on how *source*'s video's own sound lines up with its sound file ("" if moot)."""
    import soundfile as sf

    from ..video import probe, read_audio
    from .sync import lag_between

    if not source.video or source.sound_in_video or not probe(source.video).has_audio:
        return ""
    own, own_rate = read_audio(source.video)              # on the video's clock
    sound, rate = sf.read(source.sound, dtype="float32", always_2d=True)
    found = lag_between(sound, rate, own, own_rate)
    if found is None:
        return "The video's own sound is silent or too short to compare with this sound file."
    lag, similarity = found
    if similarity < _SAME_RECORDING:
        return (f"The video's own sound doesn't match this sound file (similarity {similarity:.2f}): "
                "are they the same recording?")
    # The sound file plays from source.start_s on the video's clock; the own
    # track has the same sound at `lag` there. The difference is what a player
    # showing the video with its own sound would do differently.
    later = lag - source.start_s
    if abs(later) < _LINED_UP_S:
        return "The video's own sound lines up with this sound file."
    return (f"The video's own sound is {abs(later) * 1000:.0f} ms {'later' if later > 0 else 'earlier'} "
            "than this sound file (sessions play the sound file).")


def picture_preview(source: ClipSource, duration_s: float, *, height: int = PREVIEW_HEIGHT) -> PicturePreview:
    """Decode the stretch of *source*'s video that plays with its sound (*duration_s* long), small.

    Raises:
        VideoError: if the video can't be read.
    """
    from ..video import budget_size, decode_stretch, probe

    info = probe(source.video)
    size = (max(2, round(height * info.display_aspect) // 2 * 2), height)
    size = budget_size(size, int(duration_s * max(info.fps, 1.0)) + 2, _PREVIEW_BUDGET)
    clip = decode_stretch(source.video, source.start_s, max(duration_s, 1e-3), size)
    return PicturePreview(
        summary=info.summary(),
        frames=np.ascontiguousarray(clip.frames[:, ::-1]),     # decoded bottom row first (for OpenGL)
        times=tuple(clip.times),
        aspect=info.display_aspect,
        lag_note=lag_note(source),
    )
