# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Which key does what in a session, and the experimenter's own choices.

The participant answers by clicking a face or pressing its key; **Replay** and
**Begin / Next** have keys too. Out of the box the keys are the original's:

    an emotion     its number among the faces shown: 1, 2, ... N
    Replay         R
    Begin / Next   Space or Enter

A lab with a response pad wants others: a pad's buttons send whatever keys or
shortcuts it was programmed with. So each of these *actions* can be given a
**chord** of the experimenter's own -- one key, with any of Ctrl, Alt and Shift
held -- written ``ctrl+5``, ``f9``, ``num_3``. The key's name is the one the
session's window reports (PsychoPy's: ``5``, ``a``, ``num_5``, ``f1``,
``space``, ``return``...).

One rule for every action: **a chord the experimenter sets replaces the usual
key**. (An emotion given ``ctrl+5`` no longer answers to its plain number; the
other emotions keep theirs.) A chord matches exactly -- the key *and* which of
Ctrl, Alt and Shift are down -- so ``5`` and ``ctrl+5`` are different keys.
Num Lock and Caps Lock don't count.

``P`` (pause), ``Esc`` (quit) and ``Y`` / ``N`` (the answers to "Quit this
session?") are the experimenter's and can't be given away, whatever is held with
them: the session looks for them by name.

**Only keys that arrive the same on every system.** The session's window names
a key after what the keyboard layout makes of it, and that differs between
Linux, macOS and Windows in ways that would make a chord work on one computer
and not the next (read from pyglet's and PsychoPy's sources):

* Shift changes a digit's or a punctuation key's name on Linux and macOS
  (Shift+5 is ``percent``) but not on Windows: Shift is only taken with
  letters, function keys, arrows and the like.
* Ctrl+Alt is AltGr on Windows, and most desktops keep Ctrl+Alt shortcuts for
  themselves; Alt with a function key belongs to the window manager (Alt+F4
  would close the session's window). Neither is taken.
* F13 and above don't arrive as function keys on Linux, and Windows drops F17
  and above: F1-F12 only.
* Numeric-keypad digits are ``num_0``...``num_9`` only while Num Lock is on.

So :data:`KEY_NAMES` is a list of its own (it also keeps this module from
importing pyglet, which would open a hidden window in the experimenter's
process). Nothing here touches a keyboard: :func:`session_keys` only decides,
before the window opens, and says in the experimenter's words why a choice
can't work.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .emotions import Emotion, emotion_from_word

# The modifiers a chord may hold, in the order they are written.
MODIFIERS: tuple[str, ...] = ("ctrl", "alt", "shift")

# The actions that aren't emotions.
REPLAY, NEXT = "replay", "next"
ACTION_LABELS: dict[str, str] = {REPLAY: "Replay", NEXT: "Begin / Next"}

# The experimenter's own keys: looked for by name, whatever is held with them.
RESERVED_KEYS: dict[str, str] = {
    "p": "P pauses the session",
    "escape": "Esc asks to quit it",
    "y": "Y answers \"Quit this session?\"",
    "n": "N answers \"Quit this session?\"",
}

# The keys a chord may name: those the session's window reports under the same
# name on Linux, macOS and Windows (see the module docstring).
_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz")
_DIGITS = frozenset("0123456789")
_FUNCTION_KEYS = frozenset(f"f{n}" for n in range(1, 13))
_MOVEMENT_KEYS = frozenset({"left", "right", "up", "down", "insert", "delete", "home", "end",
                            "pageup", "pagedown", "backspace"})
_KEYPAD_KEYS = frozenset({*(f"num_{n}" for n in range(10)), "num_enter", "num_add", "num_subtract",
                          "num_multiply", "num_divide", "num_decimal"})
_PUNCTUATION_KEYS = frozenset({"comma", "period", "slash", "semicolon", "apostrophe", "bracketleft",
                               "bracketright", "backslash", "minus", "equal", "quoteleft"})
_PLAIN_KEYS = frozenset({"space", "return"})
KEY_NAMES: frozenset[str] = (_LETTERS | _DIGITS | _FUNCTION_KEYS | _MOVEMENT_KEYS | _KEYPAD_KEYS
                             | _PUNCTUATION_KEYS | _PLAIN_KEYS | frozenset(RESERVED_KEYS))
# Shift keeps a key's name only on these (it renames a digit or a punctuation key).
_SHIFTABLE = _LETTERS | _FUNCTION_KEYS | _MOVEMENT_KEYS | _PLAIN_KEYS

_KEY_NAME = re.compile(r"[a-z0-9_]+")
# How a few key names read to people (the rest: capitalised, e.g. "F9", "A").
_KEY_LABELS = {"return": "Enter", "num_enter": "Num Enter", "space": "Space", "escape": "Esc",
               "pageup": "Page Up", "pagedown": "Page Down",
               "num_add": "Num +", "num_subtract": "Num -", "num_multiply": "Num *", "num_divide": "Num /",
               "num_decimal": "Num .",
               "comma": ",", "period": ".", "slash": "/", "semicolon": ";", "apostrophe": "'",
               "bracketleft": "[", "bracketright": "]", "backslash": "\\", "minus": "-", "equal": "=",
               "quoteleft": "`"}


@dataclass(frozen=True, slots=True, order=True)
class Chord:
    """One key, with the modifiers held."""

    key: str
    modifiers: frozenset[str] = field(default_factory=frozenset)

    @property
    def text(self) -> str:
        """How settings and the command line write it: ``ctrl+alt+5``."""
        return "+".join([m for m in MODIFIERS if m in self.modifiers] + [self.key])

    @property
    def label(self) -> str:
        """How people read it: ``Ctrl+Alt+5``, ``Num 5``, ``F9``."""
        key = _KEY_LABELS.get(self.key)
        if key is None:
            key = ("Num " + self.key[4:].capitalize()) if self.key.startswith("num_") else self.key.capitalize()
        return "+".join([m.capitalize() for m in MODIFIERS if m in self.modifiers] + [key])


def held(modifiers: Mapping[str, bool]) -> frozenset[str]:
    """The modifiers of a key press that count for a chord (from PsychoPy's modifier flags).

    Num Lock, Caps Lock and Scroll Lock don't count. The Windows or Command key
    does, as something no chord has: a press with it held matches nothing (it
    is the desktop's).
    """
    down = {m for m in MODIFIERS if modifiers.get(m)}
    if modifiers.get("windows") or modifiers.get("command"):
        down.add("system")
    return frozenset(down)


def parse_chord(text: str) -> Chord:
    """Read ``ctrl+5`` (any letter case, spaces allowed) into a :class:`Chord`.

    Raises:
        ValueError: naming what is wrong, for the experimenter.
    """
    parts = [part.strip().lower() for part in str(text).split("+")]
    key, modifiers = parts[-1], parts[:-1]
    if not key or not _KEY_NAME.fullmatch(key) or key in MODIFIERS:
        raise ValueError(f"\"{text}\" isn't a key: write one key, optionally after ctrl+, alt+ or "
                         "shift+ (ctrl+5, f9, num_3).")
    unknown = [m for m in modifiers if m not in MODIFIERS]
    if unknown:
        raise ValueError(f"\"{text}\": {unknown[0] or 'nothing'} isn't a modifier (ctrl, alt, shift).")
    chord = Chord(key, frozenset(modifiers))
    if key not in KEY_NAMES:
        raise ValueError(f"\"{key}\" isn't a key Emognition can take: letters, digits, f1-f12, the "
                         "arrows, space, return, and the numeric keypad's num_0-num_9.")
    if key in RESERVED_KEYS:
        raise ValueError(f"{chord.label} can't be used: {RESERVED_KEYS[key]}.")
    problem = _unreliable(chord)
    if problem:
        raise ValueError(f"{chord.label} can't be used: {problem}")
    return chord


def _unreliable(chord: Chord) -> str:
    """Why *chord* wouldn't arrive the same on every computer ("" if it would)."""
    key, down = chord.key, chord.modifiers
    if "shift" in down and key not in _SHIFTABLE:
        return ("Shift changes what this key is called on some systems. Use Ctrl or Alt with it, "
                "or Shift with a letter or a function key.")
    if {"ctrl", "alt"} <= down:
        return ("desktops keep Ctrl+Alt shortcuts for themselves (and on Windows it is the AltGr "
                "key). Use Ctrl or Alt alone.")
    if "alt" in down and (key in _FUNCTION_KEYS or key in _PLAIN_KEYS):
        return ("the desktop keeps it (Alt+F4 would close the session's window). Use Ctrl with "
                "this key, or the key alone.")
    return ""


def action_name(action: object) -> str | None:
    """*action* as settings write it -- an emotion's word, ``replay`` or ``next`` -- or None."""
    if isinstance(action, Emotion):
        return action.word
    name = str(action).strip().lower()
    if name in ACTION_LABELS:
        return name
    emotion = emotion_from_word(name)
    return emotion.word if emotion is not None else None


def action_label(action: str) -> str:
    """What the experimenter calls *action*: the emotion's name in force, "Replay", "Begin / Next"."""
    if action in ACTION_LABELS:
        return ACTION_LABELS[action]
    emotion = emotion_from_word(action)
    return emotion.label if emotion is not None else action


def clean_keys(keys: Mapping[object, str] | None) -> dict[str, str]:
    """*keys* -- action -> chord text -- checked and tidied: only the chords that are set.

    A blank chord is dropped (the usual key applies).

    Raises:
        ValueError: for an unknown action, a chord that can't be read or is
            reserved, or two actions given the same chord.
    """
    cleaned: dict[str, str] = {}
    owners: dict[Chord, str] = {}
    for action, text in (keys or {}).items():
        name = action_name(action)
        if name is None:
            raise ValueError(f"Unknown action: {action} (an emotion, replay or next).")
        if not str(text).strip():
            continue
        chord = parse_chord(text)
        other = owners.setdefault(chord, name)
        if other != name:
            raise ValueError(f"{action_label(other)} and {action_label(name)} can't both have the key "
                             f"{chord.label}.")
        cleaned[name] = chord.text
    return cleaned


@dataclass(frozen=True, slots=True)
class SessionKeys:
    """Every key a session listens for (see the module docstring)."""

    answers: dict[Emotion, Chord]                 # each face shown: its key
    remapped: frozenset[Emotion] = frozenset()    # the faces whose key is the experimenter's own
    replay: tuple[Chord, ...] = (Chord("r"),)
    next: tuple[Chord, ...] = (Chord("space"), Chord("return"), Chord("num_enter"))

    def record(self) -> dict:
        """For the session's JSON: what Replay and Begin / Next answered to."""
        return {REPLAY: [c.text for c in self.replay], NEXT: [c.text for c in self.next]}


def session_keys(shown: Sequence[Emotion], keys: Mapping[object, str] | None = None) -> SessionKeys:
    """The keys of a session that shows the faces *shown*, with the experimenter's *keys*.

    Raises:
        ValueError: as :func:`clean_keys`, and when two actions of *this*
            session would share a chord -- an emotion's own key against
            another face's number, say -- naming both.
    """
    custom = {action: parse_chord(text) for action, text in clean_keys(keys).items()}
    faces = sorted(set(shown), key=int)
    answers = {emotion: custom.get(emotion.word, Chord(str(position)))
               for position, emotion in enumerate(faces, start=1)}
    defaults = SessionKeys(answers={})
    replay = (custom[REPLAY],) if REPLAY in custom else defaults.replay
    next_ = (custom[NEXT],) if NEXT in custom else defaults.next
    owners: dict[Chord, str] = {}
    in_force = [(emotion.label, chord) for emotion, chord in answers.items()]
    in_force += [(ACTION_LABELS[REPLAY], chord) for chord in replay]
    in_force += [(ACTION_LABELS[NEXT], chord) for chord in next_]
    for label, chord in in_force:
        other = owners.setdefault(chord, label)
        if other != label:
            raise ValueError(f"{other} and {label} would both have the key {chord.label}: change one "
                             "in Calibration & settings > Emotions & keys.")
    return SessionKeys(answers=answers,
                       remapped=frozenset(e for e in faces if e.word in custom),
                       replay=replay, next=next_)
