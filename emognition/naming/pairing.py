# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Which files in a folder make up one stimulus.

A stimulus is a *name*. Its sound and its picture are files that share it::

    speaker-01_emotion-angry_sex-m.wav      the sound
    speaker-01_emotion-angry_sex-m.mp4      the picture (a video)

Three shapes are possible:

* a sound file alone -- an audio stimulus, as Emognition always had;
* a video alone -- the picture, with its sound in the video's own track (or none);
* a video and a sound file of the same name -- the picture, with the separate
  file as its sound. The separate file wins over the video's own track: that is
  how a calibrated sound, or a database's lossless audio, replaces a compressed
  track without touching the video.

Letter case is ignored when pairing (``A.wav`` and ``a.mp4`` are one stimulus),
as the file systems of Windows and macOS do.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, replace

from ..core.emotions import Stimulus
from ..core.stimuli import (
    AUDIO_EXTENSIONS,
    MEDIA_EXTENSIONS,
    VIDEO_EXTENSIONS,
    is_audio_name,
    is_hidden,
    is_video_name,
)
from .entities import parse_any


def pairing_key(filename: str) -> str:
    """What two files must share to be one stimulus: the name without its extension."""
    return os.path.splitext(os.path.basename(filename))[0].casefold()


@dataclass(frozen=True, slots=True)
class MediaGroup:
    """The files of one stimulus: bare file names, all in one folder."""

    key: str
    sound: str = ""                    # the separate sound file; "" if there is none
    video: str = ""                    # the video; "" if there is none
    extras: tuple[str, ...] = ()       # files of the same name that aren't used

    @property
    def name(self) -> str:
        """The file that names the stimulus and carries its sound."""
        return self.sound or self.video

    def stimulus(self, directory: str = "") -> Stimulus | None:
        """What a session can present, or ``None`` if the name isn't a usable one."""
        stim = parse_any(os.path.join(directory, self.name))
        if stim is None or not self.video:
            return stim
        return replace(stim, video=os.path.join(directory, self.video))


def _preferred(names: list[str], extensions: tuple[str, ...]) -> tuple[str, list[str]]:
    """The one of *names* to use and the rest.

    Two videos of one name (``x.mp4`` and ``x.mov``) can't both be the picture:
    the earlier extension in *extensions* wins, then the name, so the choice is
    the same on every computer.
    """
    ranked = sorted(names, key=lambda n: (extensions.index(os.path.splitext(n)[1].lower()), n))
    return ranked[0], ranked[1:]


def group_files(names: Iterable[str]) -> list[MediaGroup]:
    """Group file *names* into stimuli, sorted by each one's naming file.

    Hidden files, and files that are neither sound nor video, are left out. A
    folder of sound files alone comes out in plain file-name order -- the order
    sessions have always shuffled from, so a recorded seed still reproduces.
    """
    by_key: dict[str, list[str]] = {}
    for name in names:
        if is_hidden(name) or not name.lower().endswith(MEDIA_EXTENSIONS):
            continue
        by_key.setdefault(pairing_key(name), []).append(name)

    groups: list[MediaGroup] = []
    for key, members in by_key.items():
        sounds = [n for n in members if is_audio_name(n)]
        videos = [n for n in members if is_video_name(n)]
        sound, spare_sounds = _preferred(sounds, AUDIO_EXTENSIONS) if sounds else ("", [])
        video, spare_videos = _preferred(videos, VIDEO_EXTENSIONS) if videos else ("", [])
        groups.append(MediaGroup(key, sound, video, tuple(spare_sounds + spare_videos)))
    return sorted(groups, key=lambda g: g.name)


def scan_folder(directory: str, *, extensions: tuple[str, ...] = MEDIA_EXTENSIONS) -> list[MediaGroup]:
    """Every stimulus's files in *directory*, whether or not its name can be read.

    Raises OSError if the folder can't be listed.
    """
    exts = tuple(e.lower() for e in extensions)
    return group_files(n for n in os.listdir(directory) if n.lower().endswith(exts))


def scan_stimuli(directory: str, *, extensions: tuple[str, ...] = MEDIA_EXTENSIONS) -> list[Stimulus]:
    """Every stimulus a session can present from *directory*, sorted.

    Canonical (BIDS-style) and legacy names are both read; a video is paired
    with the sound file of the same name. Files whose names can't be read, or
    whose emotion isn't one of Emognition's, are left out.
    """
    return [stim for group in scan_folder(directory, extensions=extensions)
            if (stim := group.stimulus(directory)) is not None]
