# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Emotion definitions for Emognition.

This module is the single source of truth for the emotions the task tests, and
-- importantly -- for their *numeric ordering*. That ordering is not arbitrary:
it must match the original MATLAB program so that exported reports line up with a
decade of previously collected data.

    Homage to the original (savestate.m):
        writecell({'1: Happy';'2: Scared'; '3: Neutral'; '4: Sad'; '5: Angry'}, ...)

So the canonical index map, preserved here for backward compatibility, is:

    1 = Happy   2 = Scared   3 = Neutral   4 = Sad   5 = Angry

Three more follow, the ones RAVDESS adds (and CREMA-D, SAVEE and the rest of the
"basic emotion" databases use). They take the next codes, so every number a past
session wrote still means what it meant:

    6 = Calm    7 = Disgusted   8 = Surprised

The 3-letter tags (ang/hap/sad/neu/sca) come from the audio-file naming convention
documented in Emognition2.m:

    "...the filename of the .wav audio inputs must ALWAYS end with ..._EMO_G.wav
     where EMO is a 3-letter tag for one of the 5 different emotions ...
     EMO tag can only be any of these five: 'ANG','HAP','SAD','NEU','SCA'."

(and ``cal``/``dis``/``sur`` for the new three).

**Names.** A lab may call an emotion by another word -- *fearful* for scared,
*mad* for angry. :func:`set_emotion_names` sets those words for this process;
:attr:`Emotion.label` then gives them, so the participant's screen and every
report say the lab's word. Codes, tags and file names never change with a name:
they are what makes two labs' data comparable.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum


class Emotion(IntEnum):
    """The emotions, numbered to match the legacy MATLAB report layout.

    Using IntEnum (rather than a plain Enum) means ``int(Emotion.HAPPY) == 1``,
    which keeps the confusion-matrix / pressed-keys exports identical to the
    original program's column ordering.
    """

    HAPPY = 1
    SCARED = 2
    NEUTRAL = 3
    SAD = 4
    ANGRY = 5
    CALM = 6
    DISGUSTED = 7
    SURPRISED = 8

    @property
    def tag(self) -> str:
        """The lowercase 3-letter tag used in audio filenames (e.g. 'hap')."""
        return _TAGS[self]

    @property
    def word(self) -> str:
        """The emotion's own word, as file names and settings write it (e.g. 'happy')."""
        return self.name.lower()

    @property
    def default_label(self) -> str:
        """The built-in title-cased name (e.g. 'Happy')."""
        return self.name.title()

    @property
    def label(self) -> str:
        """What people read: the experimenter's name for it, else the built-in one."""
        return _NAMES.get(self, self.name.title())


# Three-letter filename tags. These are matched case-insensitively when parsing
# audio filenames (the original accepted 'ang', 'HaP', etc. all the same).
_TAGS: dict[Emotion, str] = {
    Emotion.ANGRY: "ang",
    Emotion.HAPPY: "hap",
    Emotion.SAD: "sad",
    Emotion.NEUTRAL: "neu",
    Emotion.SCARED: "sca",
    Emotion.CALM: "cal",
    Emotion.DISGUSTED: "dis",
    Emotion.SURPRISED: "sur",
}

# Reverse lookup: tag -> Emotion. Keys are lowercase; callers should .lower() first.
TAG_TO_EMOTION: dict[str, Emotion] = {tag: emo for emo, tag in _TAGS.items()}

# Convenience: every emotion in its canonical 1..8 order.
EMOTIONS_IN_ORDER: tuple[Emotion, ...] = tuple(sorted(Emotion, key=int))

# The original program's five. A session tests these unless told otherwise, and
# every report shows them (as the original's always did), so nothing a past
# session relied on moves.
ORIGINAL_EMOTIONS: tuple[Emotion, ...] = EMOTIONS_IN_ORDER[:5]

# Every word that names an emotion: its own word, its tag, and what the
# databases call it (RAVDESS says fearful, disgust, surprised; CREMA-D fear).
EMOTION_WORDS: dict[str, Emotion] = {e.name.lower(): e for e in Emotion}
EMOTION_WORDS.update(TAG_TO_EMOTION)
EMOTION_WORDS.update({
    "fearful": Emotion.SCARED, "fear": Emotion.SCARED,
    "disgust": Emotion.DISGUSTED,
    "surprise": Emotion.SURPRISED,
})


def emotion_from_word(word: str) -> Emotion | None:
    """The emotion *word* names (any letter case), or ``None``."""
    return EMOTION_WORDS.get(word.strip().lower())


# -- the experimenter's names -----------------------------------------------------

# The longest name a face's caption and a report column can hold comfortably.
MAX_NAME_LENGTH = 24

_NAMES: dict[Emotion, str] = {}


def clean_emotion_names(names: Mapping[object, str] | None) -> dict[Emotion, str]:
    """*names* -- emotion (or its word) -> the experimenter's name -- checked and tidied.

    A blank name, or one that is just the built-in name, is dropped (the
    built-in name applies). Returns only what differs from the built-in names.

    Raises:
        ValueError: with a sentence for the experimenter -- an unknown emotion,
            a name that is too long or has a line break, or two emotions that
            would read the same (the participant couldn't tell their faces'
            words apart, nor a reader the report's columns).
    """
    cleaned: dict[Emotion, str] = {}
    for key, name in (names or {}).items():
        emotion = key if isinstance(key, Emotion) else emotion_from_word(str(key))
        if emotion is None:
            raise ValueError(f"Unknown emotion: {key}.")
        # No line breaks, no stray spaces; and a letter typed with a separate accent
        # becomes the one character it reads as (the caption is drawn letter by letter).
        name = unicodedata.normalize("NFC", " ".join(str(name).split()))
        if not name or name == emotion.default_label:
            continue
        if len(name) > MAX_NAME_LENGTH:
            raise ValueError(f"\"{name}\" is too long: a name can have {MAX_NAME_LENGTH} characters.")
        cleaned[emotion] = name
    shown: dict[str, Emotion] = {}
    for emotion in EMOTIONS_IN_ORDER:
        name = cleaned.get(emotion, emotion.default_label)
        other = shown.setdefault(name.casefold(), emotion)
        if other is not emotion:
            raise ValueError(f"Two emotions can't both be called \"{name}\" "
                             f"({other.default_label} and {emotion.default_label}).")
    return cleaned


def set_emotion_names(names: Mapping[object, str] | None) -> dict[Emotion, str]:
    """Use the experimenter's *names* from now on, in this process (``None``: the built-in ones).

    Returns what is now in force (only the names that differ from the built-in
    ones). Raises ValueError as :func:`clean_emotion_names` does, changing nothing.
    """
    cleaned = clean_emotion_names(names)
    _NAMES.clear()
    _NAMES.update(cleaned)
    return dict(_NAMES)


def emotion_names() -> dict[Emotion, str]:
    """The experimenter's names in force (only those that differ from the built-in ones)."""
    return dict(_NAMES)


class Sex(IntEnum):
    """Speaker sex, encoded by the trailing letter in the filename.

    'f' -> Female, 'm' -> Male, 'u' -> Unknown (for recordings whose speaker sex
    isn't recorded as female/male). Reports break accuracy down by speaker sex.
    """

    FEMALE = 0
    MALE = 1
    UNKNOWN = 2

    @property
    def tag(self) -> str:
        return {Sex.FEMALE: "f", Sex.MALE: "m", Sex.UNKNOWN: "u"}[self]

    @property
    def label(self) -> str:
        return self.name.title()  # "Female" / "Male" / "Unknown"


# Reverse lookup: filename tag -> Sex (lowercase keys).
TAG_TO_SEX: dict[str, Sex] = {s.tag: s for s in Sex}

# The sexes in enum order, for stable report rows.
SEXES_IN_ORDER: tuple[Sex, ...] = tuple(Sex)


@dataclass(frozen=True, slots=True)
class Stimulus:
    """One stimulus: its file path(s) plus the truth it encodes.

    ``emotion`` is the correct answer for this clip; ``sex`` is the speaker's sex;
    ``recording_id`` is the free-form prefix of the filename (everything before
    the ``_EMO_SEX.wav`` ending) -- e.g. a speaker/take label, kept so individual
    recordings can be identified and filtered in the reports.

    ``path`` is the file that names the stimulus and carries its sound. ``video``
    is its picture, when it has one ("" for the audio-only stimulus Emognition
    always had). An audiovisual stimulus is therefore either a sound file plus a
    video of the same name, or one video whose sound is its own track -- in which
    case ``path`` and ``video`` are the same file (see naming/pairing.py).
    """

    path: str
    emotion: Emotion
    sex: Sex
    recording_id: str = ""
    video: str = ""

    @property
    def filename(self) -> str:
        import os

        return os.path.basename(self.path)

    @property
    def video_filename(self) -> str:
        """The video's file name; "" for an audio-only stimulus."""
        import os

        return os.path.basename(self.video)

    @property
    def has_video(self) -> bool:
        return bool(self.video)
