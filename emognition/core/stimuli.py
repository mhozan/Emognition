# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Discovering and parsing stimuli from a folder.

This is the Python re-implementation of the filename-parsing half of the original
``analyzeaudiodir.m``. The naming contract (verbatim spirit of the MATLAB tooltip
in Emognition2.m) is:

    Any filename that ends with the pattern   ..._EMO_G.wav
        EMO -> one of {ANG, HAP, SAD, NEU, SCA}   (case-insensitive)
               (and CAL, DIS, SUR for calm, disgusted and surprised, which the
               original didn't have)
        G   -> F, M, or U  (female / male / unknown, case-insensitive)
    Everything preceding the trailing "_EMO_G.wav" is captured as the free-form
    ``recording_id`` (a speaker/take label), so "01_ang_f.wav" -> id "01" and
    "subjectA_recording12_HAP_M.wav" -> id "subjectA_recording12".

Files that do not match are skipped -- echoing the v1.14 changelog note:
    "Skips loading of non-WAV audio files."

A stimulus may also be a **video** (a talking face), named exactly as its sound
would be: ``01_ang_f.mp4``. This module also says which file extensions are sound
and which are video; everything that lists a stimulus folder asks here.
"""

from __future__ import annotations

import os
import re

from .emotions import Emotion, Sex, Stimulus, TAG_TO_EMOTION, TAG_TO_SEX

# What a stimulus file may be. Sound is read by libsndfile; video (and the sound
# inside it) by the bundled ffmpeg, which reads far more containers than these --
# the list is deliberately the common ones, so a stray file isn't taken for a clip.
AUDIO_EXTENSIONS: tuple[str, ...] = (".wav",)
VIDEO_EXTENSIONS: tuple[str, ...] = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".flv")
MEDIA_EXTENSIONS: tuple[str, ...] = AUDIO_EXTENSIONS + VIDEO_EXTENSIONS

# Match the trailing  _EMO_G.<ext>  ending. Everything before the matched portion
# is the free-form recording id. Example matches: "_ang_f.wav", "_HAP_M.mp4".
_PATTERN = re.compile(
    r"_(?P<emo>%s)_(?P<sex>[fmu])(?:%s)$"
    % ("|".join(sorted(TAG_TO_EMOTION)), "|".join(re.escape(ext) for ext in MEDIA_EXTENSIONS)),
    re.IGNORECASE,
)


def is_audio_name(name: str) -> bool:
    """True if *name* has a sound-file extension (letter case doesn't matter)."""
    return name.lower().endswith(AUDIO_EXTENSIONS)


def is_video_name(name: str) -> bool:
    """True if *name* has a video extension (letter case doesn't matter)."""
    return name.lower().endswith(VIDEO_EXTENSIONS)


def is_media_name(name: str) -> bool:
    """True if *name* could be a stimulus file at all: sound or video."""
    return name.lower().endswith(MEDIA_EXTENSIONS)


def is_hidden(name: str) -> bool:
    """True for a file the operating system hides: its name starts with a dot.

    macOS writes an "AppleDouble" companion (``._01_ang_f.wav``) beside every
    file it copies to a USB stick or a network share. Such a file has a
    stimulus's name but none of its sound, so no folder scan may count it.
    """
    return os.path.basename(name).startswith(".")


def parse_stimulus_filename(path: str) -> Stimulus | None:
    """Parse one filename into a :class:`Stimulus`, or ``None`` if it doesn't match.

    Args:
        path: A filename or full path ending in the ``_EMO_G.wav`` pattern (or
            the same with a video extension: ``_EMO_G.mp4``).

    Returns:
        A :class:`Stimulus` carrying the emotion, speaker sex, and the free-form
        ``recording_id`` (the part before the ``_EMO_G.wav`` ending), or ``None``
        if the name doesn't follow the convention (caller should skip it).
    """
    name = os.path.basename(path)
    match = _PATTERN.search(name)
    if match is None:
        return None

    emotion: Emotion = TAG_TO_EMOTION[match.group("emo").lower()]
    sex: Sex = TAG_TO_SEX[match.group("sex").lower()]
    recording_id = name[: match.start()]  # everything before "_EMO_G.<ext>"
    return Stimulus(path=path, emotion=emotion, sex=sex, recording_id=recording_id)


def scan_audio_dir(directory: str) -> list[Stimulus]:
    """Return every legacy-named ``.wav`` stimulus in *directory*, sorted by filename.

    (The original's scan; sessions use ``naming.scan_stimuli``, which also reads
    BIDS-style names.) Non-matching files (wrong extension, missing EMO_G suffix) and hidden files
    are silently skipped, exactly as the original program tolerated stray files
    in the folder.
    """
    stimuli: list[Stimulus] = []
    for entry in sorted(os.listdir(directory)):
        if is_hidden(entry) or not is_audio_name(entry):
            continue
        stim = parse_stimulus_filename(os.path.join(directory, entry))
        if stim is not None:
            stimuli.append(stim)
    return stimuli
