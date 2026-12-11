# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""How a session presents its stimuli, and how one trial is played.

A session presents every stimulus one way (its *modality*):

* ``audio`` -- sound only, as Emognition always did;
* ``av``    -- sound and picture together;
* ``video`` -- picture only (no sound is played; the audio device isn't opened).

A :class:`Playback` says, for one trial, which sound file plays, which video
shows, and where in the video the sound's first sample falls -- everything the
participant's window needs, decided before it opens (see emognition/playlist.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Modality(str, Enum):
    """What the participant gets of each stimulus."""

    AUDIO = "audio"
    AV = "av"
    VIDEO = "video"

    @property
    def label(self) -> str:
        return {"audio": "Sound only", "av": "Sound and picture", "video": "Picture only"}[self.value]

    @property
    def has_picture(self) -> bool:
        return self is not Modality.AUDIO

    @property
    def has_sound(self) -> bool:
        return self is not Modality.VIDEO


@dataclass(frozen=True, slots=True)
class Playback:
    """How one trial is played."""

    sound: str = ""              # the sound file to play ("" = none: picture only)
    video: str = ""              # the video to show ("" = sound only)
    video_start_s: float = 0.0   # where the sound's first sample falls in the video
    duration_s: float = 0.0      # how long the stimulus lasts: the sound's length (or the picture's)

    @property
    def has_video(self) -> bool:
        return bool(self.video)
