# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Reading CREMA-D file names (Cao et al., 2014), for the importer.

A CREMA-D file is named ``AAAA_SSS_EEE_LL.ext``::

    AAAA  actor id, 1001-1091
    SSS   sentence:  IEO "It's eleven o'clock", TIE "That is exactly what happened",
                     IOM "I'm on my way to the meeting", IWW "I wonder what this is about",
                     TAI "The airplane is almost full", MTI "Maybe tomorrow it will be cold",
                     IWL "I would like a new alarm clock",
                     ITH "I think I have a doctor's appointment", DFA "Don't forget a jacket",
                     ITS "I think I've seen this before", TSI "The surface is slick",
                     WSI "We'll stop in a couple of minutes"
    EEE   emotion: ANG anger, DIS disgust, FEA fear, HAP happy, NEU neutral, SAD sad
    LL    level: LO low, MD medium, HI high, XX unspecified

The video is ``VideoFlash/<name>.flv`` and the sound ``AudioWAV/<name>.wav``.
The name doesn't say the speaker's sex: ``VideoDemographics.csv`` does (its
``ActorID`` and ``Sex`` columns), so the importer reads that too.
"""

from __future__ import annotations

import csv
import io
import os
import re
from dataclasses import dataclass

from ..core.emotions import Sex

SENTENCES = {
    "IEO": "It's eleven o'clock", "TIE": "That is exactly what happened",
    "IOM": "I'm on my way to the meeting", "IWW": "I wonder what this is about",
    "TAI": "The airplane is almost full", "MTI": "Maybe tomorrow it will be cold",
    "IWL": "I would like a new alarm clock", "ITH": "I think I have a doctor's appointment",
    "DFA": "Don't forget a jacket", "ITS": "I think I've seen this before",
    "TSI": "The surface is slick", "WSI": "We'll stop in a couple of minutes",
}
EMOTION_WORDS = {"ANG": "angry", "DIS": "disgust", "FEA": "fear", "HAP": "happy",
                 "NEU": "neutral", "SAD": "sad"}
LEVEL_WORDS = {"LO": "low", "MD": "medium", "HI": "high", "XX": ""}
DEMOGRAPHICS = "VideoDemographics.csv"

_NAME = re.compile(r"^(\d{4})_([A-Z]{3})_([A-Z]{3})_([A-Z]{2})\.(flv|wav|mp3)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CremadName:
    """What one CREMA-D file name says."""

    actor: str
    sentence_code: str
    emotion_code: str
    level: str

    @property
    def recording(self) -> str:
        return f"{self.actor}_{self.sentence_code}_{self.emotion_code}_{self.level}"

    @property
    def emotion_word(self) -> str:
        return EMOTION_WORDS[self.emotion_code]

    @property
    def sentence(self) -> str:
        return SENTENCES[self.sentence_code]

    def entities(self, sex: Sex) -> dict[str, str]:
        """The parts of the Emognition (BIDS-style) name for this recording."""
        parts = {"speaker": self.actor, "emotion": self.emotion_word, "sex": sex.tag}
        if LEVEL_WORDS[self.level]:
            parts["intensity"] = LEVEL_WORDS[self.level]
        parts["sentence"] = self.sentence_code.lower()
        return parts


def parse_cremad_name(filename: str) -> CremadName | None:
    """What a CREMA-D file name says, or ``None`` if *filename* isn't one."""
    match = _NAME.match(os.path.basename(filename))
    if match is None:
        return None
    actor, sentence, emotion, level = (g.upper() for g in match.groups()[:4])
    if sentence not in SENTENCES or emotion not in EMOTION_WORDS or level not in LEVEL_WORDS:
        return None
    if not 1001 <= int(actor) <= 1091:
        return None
    return CremadName(actor, sentence, emotion, level)


def read_demographics(text: str) -> dict[str, Sex]:
    """Speaker sex by actor id, from ``VideoDemographics.csv``'s text."""
    sexes: dict[str, Sex] = {}
    for row in csv.DictReader(io.StringIO(text)):
        actor = (row.get("ActorID") or "").strip()
        sex = (row.get("Sex") or "").strip().lower()
        if actor:
            sexes[actor] = Sex.FEMALE if sex.startswith("f") else Sex.MALE if sex.startswith("m") else Sex.UNKNOWN
    return sexes
