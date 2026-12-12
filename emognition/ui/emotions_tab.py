# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Calibration > Emotions & keys: the eight emotions, the experimenter's names and keys for them.

One row per emotion: its face as the participant sees it (with its name under
it), its report code, the name -- a field to type another word into -- its key
-- a field that takes a key press -- how file names say it, and how many
stimuli of it the folder has. Two more rows give Replay and Begin / Next a key.

A name is applied when its field is left (or Enter is pressed), after the same
checks a session makes: not too long, not shared by two emotions, and drawable
under a face. An accepted set is put in force for this process
(:func:`~emognition.core.emotions.set_emotion_names`) and announced with
:attr:`EmotionsTab.names_changed`; the Calibration window passes it on to
whoever keeps the settings. A name that fails a check changes nothing, and the
line under the table says why.

Keys go the same way (``core/keys.py`` has the rules): a press in a key field is
taken, checked against the other keys, and announced with
:attr:`EmotionsTab.keys_changed`; a press that can't be used changes nothing and
the line says why. An emotion without a key of its own answers to its number
among the faces shown, as always.
"""

from __future__ import annotations

import io

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core.emotions import (
    EMOTION_WORDS,
    EMOTIONS_IN_ORDER,
    MAX_NAME_LENGTH,
    Emotion,
    clean_emotion_names,
    emotion_names,
    set_emotion_names,
)
from ..core.keys import NEXT, REPLAY, action_label, clean_keys
from ..imaging import faces
from ..imaging.faces import render_face
from .calibration_help import TIPS
from .fit import SteadyLabel
from .key_field import KeyField

# The faces are shown this large (and drawn twice that, for sharp HiDPI screens).
_FACE_PX = 58
_OK, _PROBLEM = "color:#2e7d32;", "color:#c62828;"


def caption_problem(name: str) -> str:
    """Why *name* can't be written under a face ("" if it can): the session's own check."""
    return faces.caption_problem(name.lower())


def file_words(emotion: Emotion) -> str:
    """How file names say *emotion*: its word, its tag, and the other words read as it."""
    others = sorted(w for w, e in EMOTION_WORDS.items() if e is emotion and w not in (emotion.word, emotion.tag))
    return f"{emotion.word}, {emotion.tag.upper()}" + (f" (also {', '.join(others)})" if others else "")


def _face_pixmap(emotion: Emotion) -> QPixmap:
    """The face with its name in force under it, as English captions show it (the round button)."""
    image = render_face(emotion.word, emotion.label.lower(), 2 * _FACE_PX, shape=faces.ROUND)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(buf.getvalue(), "PNG")
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


class EmotionsTab(QWidget):
    """The emotions' table (see the module docstring)."""

    names_changed = pyqtSignal(dict)       # emotion word -> name, only names that differ from the built-in ones
    keys_changed = pyqtSignal(dict)        # action -> chord (core/keys.py), only the keys that are set

    def __init__(self, parent: QWidget | None = None, keys: dict | None = None) -> None:
        super().__init__(parent)
        self.fields: dict[Emotion, QLineEdit] = {}
        self.faces: dict[Emotion, QLabel] = {}
        self.counts: dict[Emotion, QLabel] = {}
        self.key_fields: dict[str, KeyField] = {}       # by action: an emotion's word, "replay", "next"
        try:
            self._keys = clean_keys(keys)               # the keys in force
        except ValueError:
            self._keys = {}                             # an unreadable saved key: the usual ones
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        for col, (text, tip) in enumerate((("Face", TIPS["emotion_face"]), ("Code", TIPS["emotion_code"]),
                                           ("Name", TIPS["emotion_name"]), ("Key", TIPS["emotion_key"]),
                                           ("In file names", TIPS["emotion_words"]),
                                           ("Stimuli here", TIPS["emotion_clips"]))):
            heading = QLabel(text)
            heading.setObjectName("heading")
            heading.setToolTip(tip)
            grid.addWidget(heading, 0, col)
        for row, emotion in enumerate(EMOTIONS_IN_ORDER, start=1):
            face = self.faces[emotion] = QLabel()
            face.setFixedSize(_FACE_PX, _FACE_PX)
            face.setToolTip(TIPS["emotion_face"])
            code = QLabel(str(int(emotion)))
            code.setToolTip(TIPS["emotion_code"])
            field = self.fields[emotion] = QLineEdit()
            field.setMaxLength(MAX_NAME_LENGTH)
            field.setPlaceholderText(emotion.default_label)
            field.setToolTip(TIPS["emotion_name"])
            field.setMinimumWidth(170)
            field.editingFinished.connect(self._on_edited)
            key = self._key_cell(emotion.word, "its number", TIPS["emotion_key"])
            words = QLabel(file_words(emotion))
            words.setToolTip(TIPS["emotion_words"])
            count = self.counts[emotion] = QLabel("")
            count.setToolTip(TIPS["emotion_clips"])
            for col, widget in enumerate((face, code, field, key, words, count)):
                grid.addWidget(widget, row, col, Qt.AlignmentFlag.AlignVCenter)
        # The participant's two other actions, under the emotions.
        for row, (action, usual, tip) in enumerate(((REPLAY, "R", TIPS["replay_key"]),
                                                    (NEXT, "Space or Enter", TIPS["next_key"])),
                                                   start=len(EMOTIONS_IN_ORDER) + 1):
            label = QLabel(action_label(action))
            label.setToolTip(tip)
            grid.addWidget(label, row, 2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(self._key_cell(action, usual, tip), row, 3, Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(4, 1)

        self.reset_btn = QPushButton("Reset names")
        self.reset_btn.setObjectName("secondary")
        self.reset_btn.setToolTip(TIPS["reset_names"])
        self.reset_btn.clicked.connect(self.reset_names)
        self.reset_keys_btn = QPushButton("Reset keys")
        self.reset_keys_btn.setObjectName("secondary")
        self.reset_keys_btn.setToolTip(TIPS["reset_keys"])
        self.reset_keys_btn.clicked.connect(self.reset_keys)
        self.status = SteadyLabel("")           # beside the buttons, with room for a two-line answer
        self.status.setObjectName("status")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        buttons = QHBoxLayout()
        buttons.addWidget(self.reset_btn)
        buttons.addWidget(self.reset_keys_btn)
        buttons.addWidget(self.status, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addLayout(grid)
        layout.addSpacing(8)
        layout.addLayout(buttons)
        layout.addStretch(1)
        self._faces_shown: dict[Emotion, str] = {}      # the name each face was last drawn with
        self.show_names()
        self.show_keys()

    # -- what is shown ----------------------------------------------------------------

    def show_names(self) -> None:
        """Fill the fields from the names in force (and redraw the faces, if the tab is showing)."""
        for emotion in EMOTIONS_IN_ORDER:
            self.fields[emotion].setText(emotion.label)
        self.reset_btn.setEnabled(bool(emotion_names()))
        if self.isVisible():
            self.draw_faces()

    def draw_faces(self) -> None:
        """Draw each face with its name in force (only those whose name changed since last time).

        Left until the tab is first shown: eight drawings take a fifth of a
        second, which the Calibration window shouldn't spend opening on its
        first tab.
        """
        for emotion in EMOTIONS_IN_ORDER:
            if self._faces_shown.get(emotion) != emotion.label:
                self.faces[emotion].setPixmap(_face_pixmap(emotion))
                self._faces_shown[emotion] = emotion.label

    def showEvent(self, event) -> None:  # noqa: N802 (Qt signature)
        super().showEvent(event)
        self.draw_faces()

    def set_counts(self, by_emotion: dict[Emotion, int] | None) -> None:
        """How many stimuli of each emotion the folder has (``None``: it can't be read)."""
        for emotion, label in self.counts.items():
            label.setText("" if by_emotion is None else str(by_emotion.get(emotion, 0) or "—"))

    def names(self) -> dict[str, str]:
        """The names in force, as settings keep them: emotion word -> name."""
        return {emotion.word: name for emotion, name in emotion_names().items()}

    # -- renaming ---------------------------------------------------------------------

    def _say(self, text: str, ok: bool = True) -> None:
        self.status.setStyleSheet(_OK if ok else _PROBLEM)
        self.status.setText(text)

    def _typed(self) -> dict[Emotion, str]:
        return {emotion: field.text() for emotion, field in self.fields.items()}

    def _on_edited(self) -> None:
        self.apply_names(self._typed())

    def apply_names(self, names: dict) -> bool:
        """Check *names* (emotion or word -> name) and, if they pass, put them in force.

        Returns whether they were accepted; if not, nothing changes and the
        status line says why.
        """
        before = emotion_names()
        try:
            cleaned = clean_emotion_names(names)
        except ValueError as exc:
            self._say(str(exc), ok=False)
            return False
        for name in cleaned.values():
            problem = caption_problem(name)
            if problem:
                self._say(problem, ok=False)
                return False
        set_emotion_names(cleaned)
        self.show_names()
        if cleaned != before:
            changed = [e for e in EMOTIONS_IN_ORDER if cleaned.get(e) != before.get(e)]
            self._say("Saved: " + "; ".join(
                f"{e.default_label} is shown as \"{e.label}\"" if e in cleaned
                else f"{e.default_label} has its built-in name again" for e in changed) + ".")
            self.names_changed.emit(self.names())
        return True

    def reset_names(self) -> None:
        """Every emotion back to its built-in name."""
        self.apply_names({})

    # -- keys -------------------------------------------------------------------------

    def _key_cell(self, action: str, usual: str, tip: str) -> QWidget:
        """A key field for *action* with a small button that puts its usual key back."""
        field = self.key_fields[action] = KeyField(usual)
        field.setFixedWidth(118)
        field.setToolTip(tip)
        field.chord_changed.connect(lambda chord, a=action: self._on_key_pressed(a, chord))
        field.refused.connect(lambda why: self._say(why, ok=False))
        clear = QToolButton()
        clear.setText("\u00d7")
        clear.setToolTip(f"Back to the usual key ({usual}).")
        clear.setAutoRaise(True)
        clear.clicked.connect(field.clear_chord)
        cell = QWidget()
        row = QHBoxLayout(cell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(field)
        row.addWidget(clear)
        return cell

    def keys(self) -> dict[str, str]:
        """The keys in force, as settings keep them: action -> chord, only the ones set."""
        return dict(self._keys)

    def show_keys(self) -> None:
        """Fill the key fields from the keys in force."""
        for action, field in self.key_fields.items():
            field.set_chord(self._keys.get(action, ""))
        self.reset_keys_btn.setEnabled(bool(self._keys))

    def _on_key_pressed(self, action: str, chord: str) -> None:
        self.apply_keys({**self._keys, action: chord})

    def apply_keys(self, keys: dict) -> bool:
        """Check *keys* (action -> chord) and, if they pass, put them in force.

        Returns whether they were accepted; if not, nothing changes (the fields
        go back to the keys in force) and the status line says why.
        """
        before = dict(self._keys)
        try:
            cleaned = clean_keys(keys)
        except ValueError as exc:
            self._say(str(exc), ok=False)
            self.show_keys()
            return False
        self._keys = cleaned
        self.show_keys()
        if cleaned != before:
            changed = sorted(a for a in {*cleaned, *before} if cleaned.get(a) != before.get(a))
            self._say("Saved: " + "; ".join(
                f"{action_label(a)} answers to {self.key_fields[a].text()}" if a in cleaned
                else f"{action_label(a)} has its usual key again" for a in changed) + ".")
            self.keys_changed.emit(self.keys())
        return True

    def reset_keys(self) -> None:
        """Every action back to its usual key."""
        self.apply_keys({})
