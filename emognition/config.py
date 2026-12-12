# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Experiment settings: the data the config screen collects, UI-free + testable.

The experimenter config window (PyQt6) edits an :class:`ExperimentSettings`, then
launches the experiment in a *separate process* via ``to_argv()`` -- which keeps
Qt and the pyglet experiment window out of each other's process (they crash if
they share one). Settings also persist to JSON ("keep previous settings").

The ``mode`` field maps to :class:`~emognition.core.SessionMode` string values
(``"test"`` / ``"passive"`` / ``"active"``, shown as Test / Familiarization /
Practice).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field

from .core.backgrounds import DEFAULT_EVERY_N, SPEC_DEFAULT, SPEC_SLIDESHOW
from .core.emotions import EMOTIONS_IN_ORDER, ORIGINAL_EMOTIONS

# Every emotion's tag, in report-code order (hap, sca, neu, sad, ang, cal, dis, sur).
ALL_EMOTION_TAGS: tuple[str, ...] = tuple(e.tag for e in EMOTIONS_IN_ORDER)
# A session tests the original five unless told otherwise. (The setup window
# ticks calm, disgusted and surprised for a folder that has such clips.)
DEFAULT_EMOTION_TAGS: tuple[str, ...] = tuple(e.tag for e in ORIGINAL_EMOTIONS)
# Where the answer faces go (core/layout.py): "ring" or "column" (the original).
DEFAULT_LAYOUT = "ring"

# The command line's default playback volume (the experimenter sets it; it is not
# a participant control). The setup window starts at full scale, 1.0: see
# ExperimentSettings.
DEFAULT_VOLUME = 0.8
# The experimenter a new installation starts with: MH, an homage to Emognition's
# creator. It is only ever the first run's value -- Reset to defaults leaves the
# experimenter alone, and an emptied field is the original's "APPstaff".
DEFAULT_EXPERIMENTER = "MH"

# Participant IDs are pre-filled BIDS style: sub-001, sub-002, ...
ID_PREFIX = "sub-"
ID_DIGITS = 3
DEFAULT_PARTICIPANT = f"{ID_PREFIX}{1:0{ID_DIGITS}d}"
# The parts of a session file name: "<participant>_<YYYYmmdd>_<HHMMSS>".
_STAMP = r"_\d{8}_\d{6}"


# The bundled audiovisual samples, as a stimulus-folder setting ("" is the bundled
# sound clips). Resolved to a folder by ui.assets.resolve_stimulus_dir.
BUNDLED_AUDIOVISUAL = "bundled:audiovisual"


def participant_file_stem(participant: str) -> str:
    """The participant label as used in report file names: letters, digits, - and _.

    Keeps report paths inside the save folder (no ``../`` or separators) and is
    shared by the session runner (naming files) and the setup window (spotting
    an ID that already has reports).
    """
    return "".join(c for c in participant if c.isalnum() or c in "-_") or "session"


def session_file_pattern(participant: str, suffix: str) -> re.Pattern[str]:
    """Matches this participant's session files: ``<stem>_<YYYYmmdd>_<HHMMSS><suffix>``.

    An exact match, not a prefix test: "P1_" is also how "P1_retest"'s files
    begin, and those belong to someone else.
    """
    return re.compile(re.escape(participant_file_stem(participant)) + r"_\d{8}_\d{6}"
                      + re.escape(suffix))


# Unfinished sessions put away from the setup window (Clear...) are moved here,
# inside the save folder. Their IDs still count as used, so none is handed out twice.
CLEARED_DIR = "cleared"


def _session_files(folder: str) -> list[str]:
    """Report CSVs and autosave logs in *folder* and its cleared/ (none if unlisted)."""
    names: list[str] = []
    for where in (folder, os.path.join(folder, CLEARED_DIR)):
        try:
            names += [n for n in os.listdir(where) if n.endswith((".csv", ".partial.jsonl"))]
        except OSError:
            pass
    return names


def participants_in(folder: str) -> set[str]:
    """File stems of every participant with a session (finished or not) in *folder*."""
    found = set()
    for name in _session_files(folder):
        m = re.match(r"(.+?)" + _STAMP + r"(?:\.csv|\.partial\.jsonl)$", name)
        if m:
            found.add(m.group(1))
    return found


def has_reports(participant: str, folder: str) -> bool:
    """True if *participant* already has a finished session's report in *folder*."""
    mine = session_file_pattern(participant, ".csv")
    return any(mine.fullmatch(n) for n in _session_files(folder))


def next_participant_id(folder: str) -> str:
    """The next free BIDS-style ID (``sub-001``, ``sub-002``, ...) for *folder*.

    One more than the highest ``sub-NNN`` with a report or an autosave log there,
    so a gap left by a deleted file isn't refilled with someone else.
    """
    numbers = [int(m.group(1)) for stem in participants_in(folder)
               if (m := re.fullmatch(re.escape(ID_PREFIX) + r"(\d+)", stem))]
    return f"{ID_PREFIX}{max(numbers, default=0) + 1:0{ID_DIGITS}d}"


def amend_participant_id(participant: str, folder: str) -> str:
    """*participant*, changed just enough to be unused in *folder*.

    A trailing number moves to the next free one (``sub-003`` -> ``sub-005`` if
    004 is taken too); any other ID gets a number appended (``jane`` -> ``jane2``).
    Both keep a BIDS label's letters and digits, with no extra separators.
    """
    taken = participants_in(folder)
    m = re.fullmatch(r"(.*?)(\d+)", participant)
    base, start, width = (m.group(1), int(m.group(2)) + 1, len(m.group(2))) if m else (participant, 2, 0)
    n = start
    while participant_file_stem(candidate := f"{base}{n:0{width}d}") in taken:
        n += 1
    return candidate


def resume_argv(log_path: str, screen: int = 0, fullscreen: bool = False) -> list[str]:
    """CLI arguments to resume an interrupted session.

    Only the display is chosen afresh; everything else (participant, mode, the
    trial order, ...) comes from the log, so it can't drift between the halves.
    """
    argv = [f"--resume={log_path}"]
    if fullscreen:
        argv.append("--fullscreen")
    if screen:
        argv += ["--screen", str(screen)]
    return argv


@dataclass(slots=True)
class ExperimentSettings:
    """Everything the experimenter sets before a Test session.

    The values here are what the setup window starts with, and what its *Reset
    to defaults* goes back to. They are not the command line's defaults, which
    stay as they always were so that existing command lines mean what they
    meant (no caption, no replays, the key numbers shown): :meth:`to_argv`
    says everything that differs from those.
    """

    participant: str = DEFAULT_PARTICIPANT
    experimenter: str = DEFAULT_EXPERIMENTER
    # The stimulus folder ("" -> the bundled clips, BUNDLED_AUDIOVISUAL -> the
    # bundled audiovisual samples). Still called audio_dir in saved settings, so
    # older settings files keep working.
    audio_dir: str = ""
    save_dir: str = ""           # "" -> default (./save_location)
    caption: str = "english"     # none | english | mandarin | spanish
    fullscreen: bool = True      # the participant window covers the screen
    screen: int = 0              # display index for the experiment window
    shuffle: bool = True
    allow_replays: bool = True
    # Replays allowed per trial when allow_replays is on (0 = no limit).
    max_replays: int = 5
    amp_visualizer: bool = False
    volume: float = 1.0          # full scale (the command line's own default stays DEFAULT_VOLUME)
    emotions: list[str] = field(default_factory=lambda: list(DEFAULT_EMOTION_TAGS))
    # The experimenter's own names for emotions, by emotion word ({"scared":
    # "Fearful"}); only those that differ from the built-in names (Calibration >
    # Emotions). Shown under the faces, in prompts and in every report.
    emotion_names: dict[str, str] = field(default_factory=dict)
    # The answer faces: "ring" (a circle, equal mouse travel) | "column" (the original).
    layout: str = DEFAULT_LAYOUT
    # Show each face's answer key on it (a number beside a square face, a badge
    # on a round one). The keys work either way.
    key_numbers: bool = False
    # The experimenter's own keys, by action -- an emotion's word, "replay" or
    # "next" -- as chords ({"angry": "ctrl+5"}); only the ones set (Calibration >
    # Emotions & keys; see core/keys.py). The rest keep the usual keys.
    keys: dict[str, str] = field(default_factory=dict)
    mode: str = "test"           # "test" | "passive" | "active"
    # Participant-window background (MATLAB: "Pictures Directory", "Pics Interval",
    # "Shuffle images randomly"): "default" (the calm gradient) | "none" | a picture
    # file or folder. With *slideshow* on, every picture takes turns instead, every
    # *background_every* trials, starting with *background* when that is a picture.
    background: str = SPEC_DEFAULT
    slideshow: bool = False
    background_every: int = DEFAULT_EVERY_N
    background_shuffle: bool = True
    # Practice (active) only: a wrong answer greys out that face and asks again
    # until the right one is chosen (the original's "Try until you get it right!").
    retry_until_correct: bool = False
    # Optional pacing between trials (core/pacing.py), all off by default:
    # the original's "Extra button", a star every N trials, a break every N trials.
    next_button: bool = False
    stars_every: int = 0
    break_every: int = 0
    # Ordering: at most N clips of one emotion in a row (0 = no limit).
    max_run: int = 0
    # How stimuli are presented: "auto" (sound and picture when the folder has
    # videos, else sound only) | "audio" | "av" | "video" (see core/playback.py).
    modality: str = "auto"
    # A measured display lag, ms: the sound starts this much after the first
    # frame is sent (0 = together; see --av-offset-ms).
    av_offset_ms: float = 0.0

    @property
    def background_spec(self) -> str:
        """What ``--background`` gets: "slideshow" when the slideshow is on, else the picture."""
        return SPEC_SLIDESHOW if self.slideshow else (self.background or SPEC_DEFAULT)

    @property
    def slideshow_first(self) -> str:
        """The picture a slideshow starts with ("" = the first in its order)."""
        return self.background if self.slideshow and os.path.isfile(self.background) else ""

    def to_argv(self) -> list[str]:
        """Build the ``emognition`` CLI arguments to run a session with these.

        Free-text values use the ``--flag=value`` form, so a participant ID or a
        path that starts with ``-`` can't be mistaken for another option.
        """
        argv = [
            f"--participant={self.participant}",
            f"--experimenter={self.experimenter}",
            "--caption", self.caption,
        ]
        if self.audio_dir:
            argv.append(f"--stimulus-dir={self.audio_dir}")
        if self.save_dir:
            argv.append(f"--save-dir={self.save_dir}")
        if self.fullscreen:
            argv.append("--fullscreen")
        if self.screen:
            argv += ["--screen", str(self.screen)]
        if not self.shuffle:
            argv.append("--no-shuffle")
        if self.allow_replays:
            argv.append("--allow-replays")
            if self.max_replays > 0:
                argv += ["--max-replays", str(self.max_replays)]
        if self.amp_visualizer:
            argv.append("--amp-visualizer")
        if self.volume != DEFAULT_VOLUME:
            argv += ["--volume", f"{self.volume:.2f}"]
        # Only pass the emotions if they aren't the default set (order-insensitive).
        if set(self.emotions) != set(DEFAULT_EMOTION_TAGS):
            argv += ["--emotions", ",".join(self.emotions)]
        for word, name in sorted(self.emotion_names.items()):
            argv.append(f"--emotion-name={word}={name}")
        if self.layout != DEFAULT_LAYOUT:
            argv += ["--layout", self.layout]
        if not self.key_numbers:
            argv.append("--no-key-numbers")
        for action, chord in sorted(self.keys.items()):
            argv.append(f"--key={action}={chord}")
        if self.mode != "test":
            argv += ["--mode", self.mode]
        if self.background_spec != SPEC_DEFAULT:
            argv.append(f"--background={self.background_spec}")
        if self.slideshow_first:
            argv.append(f"--background-first={self.slideshow_first}")
        if self.background_every != DEFAULT_EVERY_N:
            argv += ["--background-every", str(self.background_every)]
        if not self.background_shuffle:
            argv.append("--no-background-shuffle")
        if self.retry_until_correct:
            argv.append("--retry-until-correct")
        if self.next_button:
            argv.append("--next-button")
        if self.stars_every > 0:
            argv += ["--stars-every", str(self.stars_every)]
        if self.break_every > 0:
            argv += ["--break-every", str(self.break_every)]
        if self.max_run > 0:
            argv += ["--max-run", str(self.max_run)]
        if self.modality != "auto":
            argv += ["--modality", self.modality]
        if self.av_offset_ms:
            argv.append(f"--av-offset-ms={self.av_offset_ms:g}")
        return argv

    def save(self, path: str) -> str:
        """Persist to a JSON file; return the path.

        Written to a temporary file and then renamed over the old one, so a crash
        mid-write can't leave a truncated settings file behind.
        """
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=2)
        os.replace(tmp, path)
        return path

    @classmethod
    def load(cls, path: str) -> "ExperimentSettings":
        """Load from JSON, ignoring unknown/missing keys (forward-compatible)."""
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("background") == SPEC_SLIDESHOW and "slideshow" not in data:
            # Saved before the slideshow became its own switch.
            data.update(background=SPEC_DEFAULT, slideshow=True)
        fields = {f for f in cls.__slots__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in fields})
