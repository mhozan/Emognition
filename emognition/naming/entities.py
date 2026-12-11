# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Parsing and formatting BIDS-inspired stimulus filenames (legacy-compatible).

A **canonical** name is a chain of ``key-value`` entities joined by ``_``::

    speaker-01_emotion-happy_sex-f_lang-en_intensity-high.wav

Required entities: ``emotion`` and ``sex``. Recommended: ``speaker``. Optional:
``lang``, ``intensity``, ``sentence``, ``take``, ``voice`` (and any others,
preserved verbatim). The last three keep apart the recordings of a database that
has several per speaker and emotion: which sentence, which repetition, spoken or
sung.

Emotion values are full words (happy/angry/neutral/sad/scared); the legacy
3-letter tags (hap/ang/...) are also accepted on input, and so is "fearful" (or
"fear"), the word most databases use for scared. Sex is ``f``/``m``/``u`` (or
female/male/unknown). Anything that isn't a valid canonical name falls back to
the legacy ``..._EMO_G.wav`` parser, so old corpora keep working.

A well-formed name whose emotion is some other word (``emotion-calm``) is not a
mistake: the clip is simply **not one of Emognition's five emotions**.
:func:`describe_name` tells the two apart; :func:`parse_any` returns only what a
session can use.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ..core.emotions import Emotion, Sex, Stimulus, TAG_TO_EMOTION, TAG_TO_SEX
from ..core.stimuli import is_hidden, parse_stimulus_filename as _parse_legacy

# Entity keys we understand, in canonical filename order. Unknown keys are kept
# (appended after these, in their original order, when a file is renamed).
ENTITY_ORDER: tuple[str, ...] = (
    "speaker", "emotion", "sex", "lang", "intensity", "sentence", "take", "voice")
REQUIRED_ENTITIES: tuple[str, ...] = ("emotion", "sex")

# emotion value -> Emotion: full words (canonical) plus the legacy 3-letter tags.
_EMOTION_VALUES: dict[str, Emotion] = {e.name.lower(): e for e in Emotion}
_EMOTION_VALUES.update(TAG_TO_EMOTION)  # "hap" etc. also accepted
# What Emognition calls scared, RAVDESS calls fearful and CREMA-D fear.
_EMOTION_VALUES.update({"fearful": Emotion.SCARED, "fear": Emotion.SCARED})

# sex value -> Sex: 'f'/'m'/'u' plus full words.
_SEX_VALUES: dict[str, Sex] = dict(TAG_TO_SEX)
_SEX_VALUES.update({s.name.lower(): s for s in Sex})  # female/male/unknown


def parse_entities(filename: str) -> dict[str, str]:
    """Extract ``key-value`` entities from a filename's stem.

    Returns a dict of every ``key-value`` token found (e.g. ``{"emotion": "happy",
    "sex": "f"}``); empty if the name has no such tokens (e.g. a legacy name).
    """
    stem = os.path.splitext(os.path.basename(filename))[0]
    entities: dict[str, str] = {}
    for token in stem.split("_"):
        if "-" in token:
            key, value = token.split("-", 1)
            if key and value:
                entities[key.lower()] = value
    return entities


@dataclass(frozen=True, slots=True)
class NameInfo:
    """What a file name says, whether or not a session can use the clip.

    ``emotion`` is ``None`` when the name is well formed but its emotion is not
    one of Emognition's five: the word is still in ``emotion_word`` ("calm"), so
    the Calibration window can say *why* the clip isn't used instead of calling
    a correct name "unrecognized".
    """

    scheme: str                      # "bids" or "legacy"
    emotion: Emotion | None
    emotion_word: str                # as written, lower case
    sex: Sex
    recording_id: str
    entities: dict[str, str] = field(default_factory=dict)   # empty for a legacy name

    @property
    def usable(self) -> bool:
        """True if a session can present the clip (one of the five emotions)."""
        return self.emotion is not None


def _describe_canonical(filename: str) -> NameInfo | None:
    """A BIDS-style name's contents, or ``None`` if *filename* isn't one.

    It is one when it carries an ``emotion`` entity and a valid ``sex`` entity.
    """
    entities = parse_entities(filename)
    emo_raw, sex_raw = entities.get("emotion"), entities.get("sex")
    if not emo_raw or not sex_raw:
        return None
    sex = _SEX_VALUES.get(sex_raw.lower())
    if sex is None:
        return None
    stem = os.path.splitext(os.path.basename(filename))[0]
    return NameInfo(
        scheme="bids",
        emotion=_EMOTION_VALUES.get(emo_raw.lower()),
        emotion_word=emo_raw.lower(),
        sex=sex,
        recording_id=entities.get("speaker", stem),
        entities=entities,
    )


def describe_name(filename: str) -> NameInfo | None:
    """What *filename* says (BIDS-style first, then legacy), or ``None`` if neither."""
    info = _describe_canonical(filename)
    if info is not None:
        return info
    legacy = _parse_legacy(filename)
    if legacy is None:
        return None
    return NameInfo(scheme="legacy", emotion=legacy.emotion, emotion_word=legacy.emotion.name.lower(),
                    sex=legacy.sex, recording_id=legacy.recording_id)


def parse_canonical(filename: str) -> Stimulus | None:
    """Parse a canonical BIDS-style name, or ``None`` if it isn't one a session can use.

    Requires valid ``emotion`` and ``sex`` entities. The ``recording_id`` is set
    to the ``speaker`` value if present, else the full filename stem.
    """
    info = _describe_canonical(filename)
    if info is None or info.emotion is None:
        return None
    return Stimulus(path=filename, emotion=info.emotion, sex=info.sex, recording_id=info.recording_id)


def parse_any(filename: str) -> Stimulus | None:
    """Parse a canonical name, falling back to the legacy ``_EMO_G`` parser."""
    return parse_canonical(filename) or _parse_legacy(filename)


def scan_stimuli(directory: str, *, extensions: tuple[str, ...] = (".wav",)) -> list[Stimulus]:
    """Every parseable stimulus in *directory* (canonical OR legacy), sorted.

    Use this for the experiment instead of the legacy-only core.scan_audio_dir,
    so a calibrated/renamed corpus (BIDS names) is found too. Hidden files (see
    :func:`~emognition.core.stimuli.is_hidden`) are never stimuli.
    """
    exts = tuple(e.lower() for e in extensions)
    stimuli: list[Stimulus] = []
    for name in sorted(os.listdir(directory)):
        if name.lower().endswith(exts) and not is_hidden(name):
            stim = parse_any(os.path.join(directory, name))
            if stim is not None:
                stimuli.append(stim)
    return stimuli


def entity_value(value: str) -> str:
    """Make *value* safe inside a ``key-value`` entity.

    ``_`` separates entities, so a legacy prefix such as ``subjectA_recording12``
    used as a speaker label would be cut to ``subjectA`` when the new name is
    parsed back -- and two recordings would then collide. Underscores, spaces
    and path separators become ``-`` (the parser splits on the *first* dash, so
    ``speaker-subjectA-recording12`` round-trips intact).
    """
    return re.sub(r"[_\s/\\]+", "-", value.strip()).strip("-")


def to_canonical_filename(
    emotion: Emotion,
    sex: Sex,
    *,
    speaker: str | None = None,
    language: str | None = None,
    intensity: str | None = None,
    sentence: str | None = None,
    take: str | None = None,
    voice: str | None = None,
    extra: dict[str, str] | None = None,
    extension: str = ".wav",
) -> str:
    """Build a canonical filename from fields (full-word emotion, f/m/u sex).

    The known entities come in :data:`ENTITY_ORDER`. *extra* holds any other
    entities to keep (e.g. ``{"session": "b"}``); they follow the known ones in
    the order given.
    """
    parts: list[str] = []
    if speaker:
        parts.append(f"speaker-{entity_value(speaker)}")
    parts.append(f"emotion-{emotion.name.lower()}")
    parts.append(f"sex-{sex.tag}")
    if language:
        parts.append(f"lang-{entity_value(language)}")
    if intensity:
        parts.append(f"intensity-{entity_value(intensity)}")
    if sentence:
        parts.append(f"sentence-{entity_value(sentence)}")
    if take:
        parts.append(f"take-{entity_value(take)}")
    if voice:
        parts.append(f"voice-{entity_value(voice)}")
    for key, value in (extra or {}).items():
        parts.append(f"{entity_value(key)}-{entity_value(value)}")
    return "_".join(parts) + extension
