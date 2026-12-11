# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Reading RAVDESS file names (Livingstone & Russo, 2018), for the importer.

Every RAVDESS file is named by seven two-digit fields, ``MM-VC-EM-IN-ST-RE-AC``::

    MM  modality         01 audio-video, 02 video only, 03 audio only
    VC  vocal channel    01 speech, 02 song
    EM  emotion          01 neutral, 02 calm, 03 happy, 04 sad,
                         05 angry, 06 fearful, 07 disgust, 08 surprised
    IN  intensity        01 normal, 02 strong (neutral has no strong)
    ST  statement        01 "Kids are talking by the door",
                         02 "Dogs are sitting by the door"
    RE  repetition       01, 02
    AC  actor            01-24: odd numbers male, even female

so ``01-01-05-01-01-01-01.mp4`` is actor 1 saying "Kids are talking by the
door" angrily, at normal intensity, the first time, as audio-video. Every
recording exists in up to three files that differ only in their modality:
the same six other fields make one recording.

Only the importer knows these names; the rest of Emognition sees the BIDS-style
names it gives the copies.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from ..core.emotions import Sex

AUDIO_VIDEO, VIDEO_ONLY, AUDIO_ONLY = 1, 2, 3
SPEECH, SONG = 1, 2
EMOTION_WORDS = {1: "neutral", 2: "calm", 3: "happy", 4: "sad", 5: "angry", 6: "fearful",
                 7: "disgust", 8: "surprised"}
INTENSITY_WORDS = {1: "normal", 2: "strong"}
STATEMENTS = {1: "Kids are talking by the door", 2: "Dogs are sitting by the door"}

_NAME = re.compile(r"^(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)\.(mp4|wav)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class RavdessName:
    """What one RAVDESS file name says."""

    modality: int
    channel: int
    emotion_code: int
    intensity: int
    statement: int
    repetition: int
    actor: int

    @property
    def recording(self) -> str:
        """The recording this file is a version of: the name without its modality."""
        return (f"{self.channel:02d}-{self.emotion_code:02d}-{self.intensity:02d}-"
                f"{self.statement:02d}-{self.repetition:02d}-{self.actor:02d}")

    @property
    def emotion_word(self) -> str:
        return EMOTION_WORDS[self.emotion_code]

    @property
    def sex(self) -> Sex:
        return Sex.MALE if self.actor % 2 else Sex.FEMALE

    @property
    def sung(self) -> bool:
        return self.channel == SONG

    @property
    def sentence(self) -> str:
        return STATEMENTS[self.statement]

    def entities(self) -> dict[str, str]:
        """The parts of the Emognition (BIDS-style) name for this recording."""
        parts = {
            "speaker": f"{self.actor:02d}",
            "emotion": self.emotion_word,
            "sex": self.sex.tag,
            "intensity": INTENSITY_WORDS[self.intensity],
            "sentence": str(self.statement),
            "take": str(self.repetition),
        }
        if self.sung:
            parts["voice"] = "song"
        return parts


def parse_ravdess_name(filename: str) -> RavdessName | None:
    """What a RAVDESS file name says, or ``None`` if *filename* isn't one.

    Strict: each field must be in its range, so other numeric names (say a
    camera's ``01-02-03-...``) aren't taken for RAVDESS.
    """
    match = _NAME.match(os.path.basename(filename))
    if match is None:
        return None
    mm, vc, em, intensity, st, re_, ac = (int(g) for g in match.groups()[:7])
    if not (mm in (1, 2, 3) and vc in (1, 2) and em in EMOTION_WORDS and intensity in (1, 2)
            and st in (1, 2) and re_ in (1, 2) and 1 <= ac <= 24):
        return None
    if em == 1 and intensity == 2:          # neutral has no strong intensity
        return None
    return RavdessName(mm, vc, em, intensity, st, re_, ac)
