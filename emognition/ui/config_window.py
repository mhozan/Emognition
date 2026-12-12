# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The experimenter setup screen (PyQt6) -- the app's front door.

It edits an :class:`~emognition.config.ExperimentSettings` and, on "Proceed",
launches the experiment **in a separate process** (``emognition --participant
...``). Running the pyglet/OpenGL experiment window in its own process is what
avoids the Qt-vs-pyglet GL-context crash -- they never share an interpreter.

The window stays open so the experimenter can run participants back-to-back;
settings persist to JSON ("keep previous settings"): saved when a session
starts, when Calibration opens and when the window closes, so the latest choices
are always the ones that come back. Reset to defaults puts the session options
back, keeping the folders, the experimenter and the Volume.
"""

from __future__ import annotations

import io
import json
import math
import os
import sys
from dataclasses import replace

from PyQt6.QtCore import QProcess, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    ALL_EMOTION_TAGS,
    BUNDLED_AUDIOVISUAL,
    CLEARED_DIR,
    DEFAULT_EMOTION_TAGS,
    DEFAULT_LAYOUT,
    ExperimentSettings,
    amend_participant_id,
    has_reports,
    next_participant_id,
    resume_argv,
)
from ..core.backgrounds import (
    CALM_GRADIENT,
    DEFAULT_EVERY_N,
    MAX_EVERY_N,
    MIN_EVERY_N,
    SPEC_DEFAULT,
    SPEC_NONE,
    SPEC_SLIDESHOW,
    friendly_name,
    list_pictures,
    resolve_background,
)
from ..core.emotions import TAG_TO_EMOTION, Emotion, clean_emotion_names, set_emotion_names
from ..core.keys import clean_keys, session_keys
from ..core.modes import SessionMode
from ..io.autosave import clear_session, find_interrupted, read_session_log
from ..io.lines import LineBuffer
from .fit import FitsText, SteadyLabel
from .theme import apply_theme, roomy_drop_downs
from .assets import audio_dir as _bundled_audio_dir
from .assets import (
    audiovisual_dir,
    background_folders,
    background_path,
    default_save_dir as _default_save_dir,
    resolve_stimulus_dir,
    self_command,
    user_backgrounds_dir,
    user_data_dir,
)

# The word under each face: what the drop-down says, and the setting's value.
_CAPTION_ITEMS = [("English (default)", "english"), ("Spanish", "spanish"),
                  ("Chinese (Traditional)", "mandarin"), ("None", "none")]
# The modes in the order a protocol runs them. The values are what the settings,
# the command line and every session record store; the names are SessionMode's.
_MODES = ["passive", "active", "test"]
_MODE_NAMES = {m.value: m.label for m in SessionMode}
_MODE_ITEMS = {"passive": "Familiarization (answer shown)", "active": "Practice (with feedback)",
               "test": "Test (no feedback)"}
_PROCEED_LABELS = {"passive": "Start Familiarization", "active": "Start Practice",
                   "test": "Proceed to Test"}
# Calm, disgusted and surprised: ticked for a folder that has such clips (the
# original five are the experimenter's to tick, as always).
_EXTRA_EMOTION_TAGS = tuple(t for t in ALL_EMOTION_TAGS if t not in DEFAULT_EMOTION_TAGS)
# Where the answer faces go (core/layout.py).
_LAYOUT_ITEMS = [("In a circle (equal mouse travel)", "ring"), ("In a column (the original)", "column")]
# How a folder with videos is presented, in the terms of audiovisual research
# ("auto" = audiovisual, falling back to audio only for a folder without videos).
# See core/playback.py.
_PRESENT_ITEMS = [("Audio only", "audio"), ("Video only", "video"), ("Audiovisual (default)", "auto")]

# Background preview size (16:9) and the participant window's plain colour
# (PsychoPy rgb -0.3 -> 89/255), shown for "None (plain)".
_THUMB_SIZE = (160, 90)
_ICON_SIZE = (48, 27)        # the small previews in the Background list
_PLAIN_RGB = (89, 89, 89)
# What "Add picture..." offers (patterns repeated in upper case for case-sensitive
# file dialogs on Linux).
_PICTURE_FILTER = "Pictures ({})".format(" ".join(
    f"*.{ext} *.{ext.upper()}" for ext in ("png", "jpg", "jpeg", "bmp", "gif", "webp")
))

# Layout and accents only: the colours, fields, checkboxes and arrows come from
# the shared theme (ui/theme.py), so every window and dialog looks the same.
_STYLE = """
QWidget { font-size: 14px; }
QLabel { background: transparent; }
QLabel#title { font-size: 22px; font-weight: 700; color: #2a2250; }
QLabel#subtitle { color: #5a5a7a; }
QFrame#card { background: #ffffff; border-radius: 14px; }
QLabel#preview { border: 1px solid #c4c4d6; border-radius: 6px; }
QCheckBox { background: transparent; }
QGroupBox { background: #fbfbfe; border: 1px solid #e3e3ef; border-radius: 10px;
            margin-top: 12px; padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px;
                   color: #5a4bd0; font-weight: 700; }
QPushButton {
    background: #6c5ce7; color: #ffffff; border: none;
    border-radius: 9px; padding: 9px 18px; font-weight: 700;
}
QPushButton:hover { background: #5a4bd0; }
QPushButton:pressed { background: #4d3fb8; }
QPushButton:disabled { background: #b7b1e0; }
QPushButton#browse {
    background: #ececf5; color: #3a3a5a; font-weight: 600; padding: 7px 12px;
}
QPushButton#browse:hover { background: #dedeee; }
QPushButton#browse:disabled { background: #f2f2f7; color: #a3a3b8; }
QPushButton#small {
    background: #ececf5; color: #3a3a5a; font-weight: 600; font-size: 12px; padding: 4px 10px;
}
QPushButton#small:hover { background: #dedeee; }
QPushButton#small:disabled { background: #f2f2f7; color: #a3a3b8; }
"""


def default_settings_path() -> str:
    """Where the last-used settings are remembered (~/.emognition/settings.json)."""
    base = user_data_dir()
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "settings.json")


def _thumbnail_image(value: str, size: tuple[int, int] = _THUMB_SIZE, first: str = ""):
    """A small PIL preview of a background setting (Pillow only; no PsychoPy).

    For the slideshow, side-by-side strips of its first pictures (from *first*).
    """
    from PIL import Image

    from ..imaging import render_background

    if value == SPEC_NONE:
        return Image.new("RGB", size, _PLAIN_RGB)
    if value == SPEC_SLIDESHOW:
        # Side-by-side strips of the first few pictures say "these take turns".
        pictures = list_pictures(*background_folders())
        if first in pictures:                    # the slideshow starts with the chosen one
            pictures.remove(first)
            pictures.insert(0, first)
        sources = pictures[:3] or [CALM_GRADIENT]
        canvas = Image.new("RGB", size)
        strip = size[0] // len(sources)
        for i, source in enumerate(sources):
            image, _problem = render_background(source, size)
            left = i * strip
            right = size[0] if i == len(sources) - 1 else left + strip
            canvas.paste(image.crop((left, 0, right, size[1])), (left, 0))
        return canvas
    source = CALM_GRADIENT if value == SPEC_DEFAULT else value
    image, _problem = render_background(source, size)
    return image


def _pixmap(image) -> QPixmap:
    """Convert a PIL image to a QPixmap (via PNG bytes: no ImageQt version coupling)."""
    buf = io.BytesIO()
    image.save(buf, "PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(buf.getvalue(), "PNG")
    return pixmap


def _same_folder(a: str, b: str) -> bool:
    return bool(a) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _unless_default(path: str, default: str) -> str:
    """"" if *path* is the default location (so the default is resolved at run time)."""
    return "" if _same_folder(path, default) else path


def _stimulus_setting(path: str) -> str:
    """The stimulus folder as a setting: a bundled set by its token, never this install's path."""
    if _same_folder(path, audiovisual_dir()):
        return BUNDLED_AUDIOVISUAL
    return _unless_default(path, _bundled_audio_dir())


def folder_summary(folder: str) -> tuple[str, int, int, dict[Emotion, int]]:
    """(one line for the setup window, stimuli, stimuli with video, stimuli per emotion) for *folder*.

    Names only -- no file is opened -- so it is instant even for a large
    folder: "36 stimuli, all with video · RAVDESS (renamed for Emognition)".
    """
    from ..core.databases import read_dataset_description
    from ..naming import scan_stimuli

    if not os.path.isdir(folder):
        return "Folder not found.", 0, 0, {}
    try:
        stimuli = scan_stimuli(folder)
    except OSError as exc:
        return f"Can't read this folder: {exc.strerror or exc}", 0, 0, {}
    if not stimuli:
        return ("No stimuli here. Names like 01_ang_f.wav or speaker-01_emotion-angry_sex-f.mp4 "
                "are read (Calibration & settings... can rename and import).", 0, 0, {})
    n, n_video = len(stimuli), sum(1 for s in stimuli if s.has_video)
    videos = "sound only" if not n_video else "all with video" if n_video == n else f"{n_video} with video"
    line = f"{n} stimul{'us' if n == 1 else 'i'}, {videos}"
    name = str(read_dataset_description(folder).get("Name", "")).strip()
    by_emotion: dict[Emotion, int] = {}
    for stim in stimuli:
        by_emotion[stim.emotion] = by_emotion.get(stim.emotion, 0) + 1
    return (line + (f" · {name}" if name else "")), n, n_video, by_emotion


def stimulus_summary(folder: str) -> tuple[str, int, int]:
    """(one line for the setup window, stimuli, stimuli with video) for *folder*."""
    return folder_summary(folder)[:3]


# Tooltips, written for the experimenter -- a technician, an SLP or an audiologist:
# what each setting does, what it changes in the data, and its default.
_TIPS = {
    "participant": (
        "Pseudonymous participant label, BIDS style (sub-001, sub-002, ...). Pre-filled with the "
        "next free number in the save folder; type your own if your study uses another scheme. "
        "It names every report file (letters, digits, '-' and '_' are kept)."),
    "new_id": (
        "Fill in the next free BIDS-style ID (sub-NNN) for the save folder. Greyed out when the "
        "field already holds it."),
    "experimenter": "Who runs the session. Recorded in every report and in the session's .json.",
    "mode": (
        "Familiarization: each clip plays, then its face lights up; nothing to answer. It "
        "introduces the faces (the original's passive training).\n"
        "Practice: the participant answers, then sees the correct face (green) and, if wrong, "
        "their choice (orange); answers are recorded (the original's active training).\n"
        "Test: no feedback; scored (confusion matrix, % correct, Wagner's Hu, Cohen's kappa)."),
    "retry": (
        "Practice only: a wrong answer greys out that face and asks again until the right one "
        "is chosen (the original's behaviour). Only the first answer is scored and timed; every "
        "answer is kept in the per-trial CSV ('attempts', 'choices')."),
    "emotions": (
        "The emotions tested: only their clips are presented and their faces shown, renumbered "
        "1..N. The confusion matrix, chance level (1/N) and kappa depend on this set. Calm, "
        "Disgusted and Surprised are ticked for you when you choose a folder that has such clips "
        "(RAVDESS has all eight); the original five stay as you set them. Calibration & settings... > "
        "Emotions & keys renames them and sets their keys."),
    "shuffle": (
        "Random presentation order, reproducible from the seed recorded in every report. "
        "Unticked: folder order."),
    "max_run": (
        "Constrained shuffle: never more than N clips of the same emotion in a row (long runs "
        "invite response strategies). 'off' = a plain shuffle."),
    "allow_replays": (
        "Show a replay button (and the R key) once each clip has ended (on by default). A replay "
        "restarts the RT clock, so the RT counts from the last playback; the number of replays is "
        "saved per trial ('replays')."),
    "max_replays": (
        "Replays allowed per trial: 5 unless you change it; 'no limit' allows any number. The "
        "button disappears once a trial's replays are used up."),
    "caption": (
        "The word under each face: English (the default), Spanish, Traditional Chinese, or none "
        "(as in the original). English shows the emotions' names: your own words, if you renamed them "
        "(Calibration & settings... > Emotions & keys)."),
    "layout": (
        "Where the answer faces go. In a circle: round buttons on a circle at the right of the "
        "screen, each the same distance from its centre, where the pointer is put when the answer "
        "opens (it is hidden while a clip plays), so no face is quicker to reach with the mouse. "
        "In a column: the original's column of square faces, the pointer left where it is -- for "
        "sessions that must look as earlier ones did, or answered with the number keys. Recorded "
        "in every report, with how many mouse answers began at the circle's centre."),
    "background": (
        "What the participant sees behind the faces. Pictures change only between trials and are "
        "decoded in advance, so they never affect audio timing or RTs. Bright pictures are dimmed "
        "so the white text stays readable."),
    "add_picture": (
        "Copy your own pictures into {folder}: turned upright, resized, converted to sRGB, and "
        "stripped of metadata such as phone GPS."),
    "slideshow": (
        "Let the pictures take turns -- the bundled ones and those you added -- starting with "
        "the one chosen above. They change only between trials and are decoded in advance, so "
        "audio timing and RTs are untouched."),
    "bg_every": "Each picture stays for this many trials (1-20).",
    "bg_shuffle": (
        "Random picture order after the first (from the session's seed, so it is reproducible). "
        "Unticked: the list's order."),
    "fullscreen": (
        "Run the participant window full screen (the default). With a second display "
        "connected, the session opens full screen there automatically, and this window "
        "stays on yours."),
    "amp_visualizer": "A small light that follows each clip's RMS envelope while it plays: a visual cue that sound is on.",
    "next_button": (
        "After each answer the participant clicks 'Ready for the next one?' (or you press Space) "
        "to hear the next clip: the original's Extra button. Untimed."),
    "stars_every": "A star every N trials, filling a row under the progress bar. Never tied to correctness. 'off' = no stars.",
    "break_every": "A 'Time for a short break!' screen every N trials; it waits for Continue. 'off' = no breaks.",
    "audio_dir": (
        "Folder of stimuli: sound files (.wav), videos (.mp4, .mov, ...) or both -- a video and a "
        ".wav of the same name are one stimulus, the .wav its sound. Named 01_ang_f.wav (legacy) "
        "or speaker-01_emotion-angry_sex-f.wav (BIDS-style). Use Calibration & settings... first to check the "
        "names, equalise loudness and trim silence; its Import database... brings in RAVDESS or "
        "CREMA-D."),
    "key_numbers": (
        "Show each face's answer key on it: a number beside a square face, a small badge on a "
        "round one. Off by default (faces without numbers); the keys work either way. A face whose "
        "key you changed (Calibration & settings... > Emotions & keys) shows no number."),
    "import_db": (
        "Bring in a downloaded database (RAVDESS, CREMA-D): opens Calibration & settings and its Import "
        "database... dialog. The download is copied under Emognition's names (it is never "
        "changed), and the copy becomes the Stimulus folder."),
    "bundled": (
        "The stimuli that come with Emognition, to try it out: ten sound clips (the original "
        "five emotions), or sixteen audiovisual clips from RAVDESS (two actors, eight emotions; "
        "CC BY-NC-SA 4.0, see the folder's README). A click makes one the Stimulus folder."),
    "present": (
        "How each stimulus is presented, for a folder with videos. Audiovisual: the face and its "
        "voice together, in sync. Audio only: the voice alone, as with sound files. Video only: "
        "the face, silent (the audio device isn't opened). With video, stimuli that have none "
        "are left out and counted in the reports."),
    "present_no_video": (
        "This folder has no videos, so its stimuli are presented as sound: there is nothing to "
        "choose. With a folder that has videos, choose here between Audiovisual, Audio only and "
        "Video only."),
    "volume": (
        "Digital gain applied to every clip, 0-1 (0.80 = -1.9 dB). Set the presentation level "
        "with the SPL tone (Calibration & settings...) at this same value, then leave it -- and the system "
        "volume -- unchanged."),
    "save_dir": "Where the reports (CSV, Excel, HTML, PDF, JSON) and the autosave of unfinished sessions go.",
    "calibration": (
        "What is set up once rather than for each session: import, inspect and rename the stimuli, "
        "equalise loudness and trim silence, play the SPL calibration tone, and give the emotions "
        "your own names and keys."),
    "resume": (
        "Finish a session that stopped early (a crash, a power cut, the window closed, or Esc then "
        "Y): it continues at the next trial with the same settings and order, and its reports "
        "cover the whole session."),
    "clear": (
        "Put away unfinished sessions you won't resume: they move to the save folder's "
        f"'{CLEARED_DIR}' folder, so nothing is deleted, and stop being offered here. Their "
        "IDs still count as used."),
    "reset": (
        "Put every session option back to its default: Test with the folder's emotions (the "
        "original five, plus calm, disgusted and surprised if it has them), shuffled, up to 5 "
        "replays, full screen, faces in a circle without key numbers, English captions, the calm "
        "gradient, no pacing, audiovisual. The folders, the experimenter, the Volume and your "
        "names and keys for the emotions stay."),
    "proceed": "Save these settings and start the session in its own window.",
}


class _ReplayLimitBox(QSpinBox):
    """Replays per trial: 1 to 10, then "no limit" (stored as 0)."""

    NO_LIMIT = 11

    def __init__(self) -> None:
        super().__init__()
        self.setRange(1, self.NO_LIMIT)
        self.lineEdit().setReadOnly(True)       # arrows and the wheel only: no stray typing

    def textFromValue(self, value: int) -> str:  # noqa: N802 (Qt signature)
        return "no limit" if value == self.NO_LIMIT else str(value)

    @property
    def limit(self) -> int:
        return 0 if self.value() == self.NO_LIMIT else self.value()

    def set_limit(self, limit: int) -> None:
        self.setValue(self.NO_LIMIT if limit <= 0 else min(limit, self.NO_LIMIT - 1))


def _keeps_its_place(widget: QWidget) -> QWidget:
    """*widget* takes its room in the layout even while hidden.

    The options that only apply to some choices are hidden otherwise; without
    this, each one coming or going changed its row's height, and with it the
    window's -- the whole window jumped at a tick.
    """
    policy = widget.sizePolicy()
    policy.setRetainSizeWhenHidden(True)
    widget.setSizePolicy(policy)
    return widget


def _row(*items, stretch: bool = True) -> QWidget:
    """Widgets (and str labels) side by side, as one widget a layout can hide."""
    box = QHBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    for item in items:
        if isinstance(item, int):
            box.addSpacing(item)
        else:
            box.addWidget(QLabel(item) if isinstance(item, str) else item)
    if stretch:
        box.addStretch(1)
    widget = QWidget()
    widget.setLayout(box)
    return widget


class ConfigWindow(FitsText, QWidget):
    """Setup form over the BTNRH background; launches sessions as subprocesses.

    The lines under the Stimulus folder and at the bottom wrap, so the window
    grows when one of them needs another line (:class:`.fit.FitsText`).
    """

    def __init__(self, settings_path: str | None = None) -> None:
        super().__init__()
        self.settings_path = settings_path or default_settings_path()
        self._bg = QPixmap(background_path())
        self._proc: QProcess | None = None
        self._monitor: "MonitorWindow | None" = None
        self._calib: "CalibrationWindow | None" = None
        self._log_fh = None   # open file handle for the session log
        self._thumbs: dict[str, QPixmap] = {}   # background previews, by setting value
        self._icon_queue: list[int] = []        # background items still waiting for an icon
        self._auto_id = ""                      # the ID this window filled in itself
        self._next_id = ""                      # the save folder's next free ID
        self._notice_unfinished = False         # the status line is the "unfinished" notice
        self._n_stimuli = 0                     # in the stimulus folder (names only)
        self._count_line = ""                   # what the folder holds, in words
        self._by_emotion: dict[Emotion, int] = {}    # ...and how many of each emotion
        self._emotions_folder: str | None = None     # the folder the extra emotions were last ticked for
        self._emotion_names: dict[str, str] = {}     # the experimenter's names (Calibration > Emotions & keys)
        self._present_choice = "auto"                # Present, as chosen for a folder with videos
        self._has_video = False                      # ...which the present folder is, or isn't
        self._keys: dict[str, str] = {}              # ...and their own keys (action -> chord, core/keys.py)
        self._av_offset_ms = 0.0                # set on the command line only; kept as saved
        self.setWindowTitle("Emognition - Setup")
        self.setStyleSheet(_STYLE)
        self.resize(1080, 780)
        self._build()
        roomy_drop_downs(self)
        self.apply_settings(ExperimentSettings())    # the defaults have one home: config.py
        notice = ""
        if os.path.exists(self.settings_path):
            try:
                self.apply_settings(ExperimentSettings.load(self.settings_path))
            except Exception:
                notice = "Saved settings could not be read; starting from defaults."
        if self.audio_dir.text() and not os.path.isdir(self.audio_dir.text()):
            notice = f"Saved stimulus folder not found ({self.audio_dir.text()}); using the bundled clips."
            self.audio_dir.clear()
        # First-run defaults: pre-fill any folder that is still blank so the
        # experimenter can click Proceed without hunting for paths first.
        if not self.audio_dir.text():
            self.audio_dir.setText(_bundled_audio_dir())
            self._on_stimulus_dir_changed()
        if not self.save_dir.text():
            self.save_dir.setText(_default_save_dir())
        # A new session is usually a new participant: start from the next free ID.
        self._fill_next_id()
        if notice:
            self._say(notice, "#c62828")
        self._refresh_resume(announce=not notice)
        QTimer.singleShot(0, self._start_background_icons)    # after the window is up

    # -- layout ----------------------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt signature)
        if not self._bg.isNull():
            QPainter(self).drawPixmap(self.rect(), self._bg)

    def _panel(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")               # styled white card (see _STYLE)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 90))
        frame.setGraphicsEffect(shadow)
        return frame

    @staticmethod
    def _group(title: str) -> tuple[QGroupBox, QGridLayout]:
        box = QGroupBox(title)
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setContentsMargins(12, 18, 12, 12)
        return box, grid

    @staticmethod
    def _tip(tip: str, *widgets: QWidget) -> None:
        for widget in widgets:
            widget.setToolTip(tip)

    def _labelled(self, grid: QGridLayout, row: int, text: str, widget: QWidget, tip: str,
                  extra: QWidget | None = None) -> None:
        """'Label  [widget] [extra]' on one grid row, the tooltip on both."""
        label = QLabel(text)
        self._tip(tip, label, widget)
        grid.addWidget(label, row, 0)
        grid.addWidget(widget, row, 1, 1, 1 if extra is not None else 2)
        if extra is not None:
            grid.addWidget(extra, row, 2)

    def _build(self) -> None:
        self._make_widgets()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(12)
        right.setSpacing(12)

        box, g = self._group("Participant")
        self._labelled(g, 0, "Participant ID", self.participant, _TIPS["participant"], self.new_id_btn)
        self._labelled(g, 1, "Experimenter", self.experimenter, _TIPS["experimenter"])
        left.addWidget(box)

        box, g = self._group("Session")
        self._labelled(g, 0, "Mode", self.mode, _TIPS["mode"])
        g.addWidget(self.retry, 2, 0, 1, 3)
        emotions = QLabel("Emotions")
        self._tip(_TIPS["emotions"], emotions, *self.emotion_boxes.values())
        g.addWidget(emotions, 3, 0, Qt.AlignmentFlag.AlignTop)
        faces = QGridLayout()
        faces.setContentsMargins(0, 0, 0, 0)
        for i, box_ in enumerate(self.emotion_boxes.values()):
            faces.addWidget(box_, i // 3, i % 3)
        holder = QWidget(); holder.setLayout(faces)
        g.addWidget(holder, 3, 1, 1, 2)
        left.addWidget(box)

        box, g = self._group("Order and replays")
        g.addWidget(_row(self.shuffle, 16, self.max_run_label, self.max_run,
                         "of one emotion in a row"), 0, 0, 1, 3)
        g.addWidget(_row(self.allow_replays, 16, self.replay_limit_row), 1, 0, 1, 3)
        left.addWidget(box)

        box, g = self._group("Engagement and pacing")
        g.addWidget(self.next_button, 0, 0, 1, 3)
        g.addWidget(_row(self.stars_label, self.stars_every, "trials", 16,
                         self.break_label, self.break_every, "trials"), 1, 0, 1, 3)
        left.addWidget(box)
        left.addStretch(1)

        box, g = self._group("Participant screen")
        self._labelled(g, 0, "Faces", self.faces, _TIPS["layout"], self.key_numbers)
        self._labelled(g, 1, "Caption", self.caption, _TIPS["caption"])
        self._labelled(g, 2, "Background", self.background, _TIPS["background"])
        g.addWidget(_row(self.bg_preview, 12, self.add_picture), 3, 1, 1, 2)
        g.addWidget(_row(self.slideshow, 10, self.slideshow_options), 4, 0, 1, 3)
        g.addWidget(_row(self.fullscreen, 16, self.amp_visualizer), 5, 0, 1, 3)
        right.addWidget(box)

        box, g = self._group("Stimuli and files")
        # The folder's path gets the whole width; the two ways to choose one sit
        # under it: browse, or bring in a downloaded database. Then what the
        # folder holds, and -- out of their way -- the sets that come with the app.
        self._labelled(g, 0, "Stimulus folder", self.audio_dir, _TIPS["audio_dir"])
        g.addWidget(_row(self._browse_button(self.audio_dir, on_change=self._on_stimulus_dir_changed),
                         self.import_btn), 1, 1, 1, 2)
        g.addWidget(self.stimulus_count, 2, 1, 1, 2)
        g.addWidget(self.bundled, 3, 1, 1, 2)
        self.present_label = QLabel("Present")
        self._tip(_TIPS["present"], self.present_label)
        g.addWidget(self.present_label, 4, 0)
        g.addWidget(self.present, 4, 1, 1, 2)
        self._labelled(g, 5, "Volume", _row(self.volume, 8, self.volume_db), _TIPS["volume"])
        self._labelled(g, 6, "Save folder", self.save_dir, _TIPS["save_dir"],
                       self._browse_button(self.save_dir, on_change=self._on_save_dir_changed))
        right.addWidget(box)
        right.addStretch(1)

        title = QLabel("Speech Emotion Recognition")
        title.setObjectName("title")
        subtitle = QLabel("Experimenter setup -- hover over any setting for details. "
                          "Your settings are remembered.")
        subtitle.setObjectName("subtitle")
        heading = QHBoxLayout()
        heading.addWidget(title)
        heading.addStretch(1)
        heading.addWidget(self.reset_btn, 0, Qt.AlignmentFlag.AlignTop)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(self.calib_btn)
        sessions = QVBoxLayout()                  # Resume..., and Clear... under it
        sessions.setSpacing(4)
        sessions.addWidget(self.resume_btn)
        sessions.addWidget(self.clear_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        footer.addLayout(sessions)
        footer.addWidget(self.proceed_btn)

        card = QVBoxLayout()
        card.setContentsMargins(22, 20, 22, 18)
        card.setSpacing(10)
        card.addLayout(heading)
        card.addWidget(subtitle)
        card.addLayout(columns)
        card.addLayout(footer)
        panel = self._panel(); panel.setLayout(card)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(panel); row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

        self.mode.currentIndexChanged.connect(self._on_mode_changed)
        self._on_mode_changed()
        self.participant.textChanged.connect(self._update_new_id_button)
        self.allow_replays.toggled.connect(self._on_replays_toggled)
        for box_ in self.emotion_boxes.values():
            box_.toggled.connect(self._on_emotions_changed)
        self._on_replays_toggled(self.allow_replays.isChecked())
        # Proceed is as wide as its longest label ("Start Familiarization"): the buttons
        # beside it don't shift when the mode changes what it says.
        self.proceed_btn.ensurePolished()
        said = self.proceed_btn.text()
        widths = []
        for label in _PROCEED_LABELS.values():
            self.proceed_btn.setText(label)
            widths.append(self.proceed_btn.sizeHint().width())
        self.proceed_btn.setText(said)
        self.proceed_btn.setMinimumWidth(max(widths))
        self.save_dir.editingFinished.connect(self._on_save_dir_changed)
        self.audio_dir.editingFinished.connect(self._on_stimulus_dir_changed)

    def _make_widgets(self) -> None:
        """Every control, with its tooltip; :meth:`_build` lays them out."""
        tips = _TIPS
        self.participant = QLineEdit()
        self.new_id_btn = QPushButton("New ID")
        self.new_id_btn.setObjectName("browse")
        self.new_id_btn.clicked.connect(self._on_new_id)
        self._tip(tips["new_id"], self.new_id_btn)
        self.experimenter = QLineEdit()
        self.audio_dir = QLineEdit()            # the stimulus folder (the setting's old name)
        # Room for two lines, always ("16 stimuli, all with video" and where they
        # are from): the window doesn't change size between a short line and that.
        self.stimulus_count = SteadyLabel()
        # The sets that come with the app, as links: "Bundled examples: sound clips · audiovisual clips".
        self._bundled_sets = {"sound": ("sound clips", _bundled_audio_dir()),
                              "audiovisual": ("audiovisual clips", audiovisual_dir())}
        links = [f'<a href="{key}" style="color:#6c5ce7;">{label}</a>'
                 for key, (label, folder) in self._bundled_sets.items() if os.path.isdir(folder)]
        self.bundled = QLabel("Bundled examples: " + " · ".join(links))
        self.bundled.setTextFormat(Qt.TextFormat.RichText)
        self.bundled.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse
                                             | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.bundled.setStyleSheet("color:#5a5a7a;")
        self.bundled.linkActivated.connect(self._use_bundled)
        self.bundled.setVisible(bool(links))
        self._tip(tips["bundled"], self.bundled)
        self.import_btn = QPushButton("Import database...")
        self.import_btn.setObjectName("browse")
        self.import_btn.clicked.connect(self._import_database)
        self._tip(tips["import_db"], self.import_btn)
        self.present = QComboBox()
        for label, value in _PRESENT_ITEMS:
            self.present.addItem(label, value)
        self.present.setCurrentIndex(self.present.findData("auto"))
        self.present.currentIndexChanged.connect(self._on_present_chosen)
        self._tip(tips["present"], self.present)
        self.save_dir = QLineEdit()
        self.caption = QComboBox()
        for label, value in _CAPTION_ITEMS:
            self.caption.addItem(label, value)
        self.faces = QComboBox()                # the answer faces' arrangement (core/layout.py)
        for label, value in _LAYOUT_ITEMS:
            self.faces.addItem(label, value)
        self._tip(tips["layout"], self.faces)
        self.key_numbers = QCheckBox("Key numbers")
        self._tip(tips["key_numbers"], self.key_numbers)
        self.mode = QComboBox()
        for value in _MODES:
            self.mode.addItem(_MODE_ITEMS[value], value)
        self.retry = QCheckBox("Retry until correct")
        self._tip(tips["retry"], self.retry)

        self.emotion_boxes = {tag: QCheckBox(TAG_TO_EMOTION[tag].label) for tag in ALL_EMOTION_TAGS}
        for tag, box in self.emotion_boxes.items():
            box.setChecked(tag in DEFAULT_EMOTION_TAGS)
        self.shuffle = QCheckBox("Shuffle order"); self.shuffle.setChecked(True)
        self._tip(tips["shuffle"], self.shuffle)
        self.max_run = self._every_spinbox(tips["max_run"], maximum=10)
        self.max_run_label = QLabel("At most")
        self._tip(tips["max_run"], self.max_run_label)
        self.allow_replays = QCheckBox("Allow replays")
        self._tip(tips["allow_replays"], self.allow_replays)
        self.max_replays = _ReplayLimitBox()
        self._tip(tips["max_replays"], self.max_replays)
        self.replay_limit_row = _keeps_its_place(_row(self.max_replays, "per trial", stretch=False))
        self._tip(tips["max_replays"], self.replay_limit_row)

        self._tip(tips["caption"], self.caption)
        # Participant-window background (MATLAB: "Pictures Directory", "Pics
        # Interval [1-20]", "Shuffle images randomly").
        self.background = QComboBox()
        self.background.setIconSize(QSize(*_ICON_SIZE))
        self.add_picture = QPushButton("Add picture...")
        self.add_picture.setObjectName("browse")
        self._tip(tips["add_picture"].format(folder=user_backgrounds_dir()), self.add_picture)
        self.add_picture.clicked.connect(self._add_pictures)
        self.bg_preview = QLabel()
        self.bg_preview.setObjectName("preview")
        self.bg_preview.setFixedSize(*_THUMB_SIZE)
        self.bg_every = QSpinBox()
        self.bg_every.setRange(MIN_EVERY_N, MAX_EVERY_N)
        self.bg_every.setValue(DEFAULT_EVERY_N)
        self.bg_shuffle = QCheckBox("Shuffle")
        self.bg_shuffle.setChecked(True)
        every_label = QLabel("a new picture every")
        trials_label = QLabel("trials")
        self._tip(tips["bg_every"], every_label, self.bg_every, trials_label)
        self._tip(tips["bg_shuffle"], self.bg_shuffle)
        self.slideshow = QCheckBox("Slideshow")
        self._tip(tips["slideshow"], self.slideshow)
        # Its options show once it's ticked (like every option that only sometimes applies).
        self.slideshow_options = _keeps_its_place(
            _row(every_label, self.bg_every, trials_label, 16, self.bg_shuffle))
        self.slideshow.toggled.connect(self._on_slideshow_toggled)
        self._populate_backgrounds(SPEC_DEFAULT)
        self.background.currentIndexChanged.connect(self._on_background_changed)
        self.fullscreen = QCheckBox("Full screen")
        self._tip(tips["fullscreen"], self.fullscreen)
        self.amp_visualizer = QCheckBox("Amplitude visualizer")
        self._tip(tips["amp_visualizer"], self.amp_visualizer)

        self.next_button = QCheckBox("Next button between trials")
        self._tip(tips["next_button"], self.next_button)
        self.stars_every = self._every_spinbox(tips["stars_every"])
        self.stars_label = QLabel("Star every")
        self._tip(tips["stars_every"], self.stars_label)
        self.break_every = self._every_spinbox(tips["break_every"])
        self.break_label = QLabel("Break every")
        self._tip(tips["break_every"], self.break_label)

        self.volume = QDoubleSpinBox()
        self.volume.setRange(0.0, 1.0); self.volume.setSingleStep(0.05); self.volume.setValue(0.8)
        self.volume.setMinimumWidth(110)
        self.volume_db = QLabel()                 # the same gain in dB, for the calibration notes
        self.volume.valueChanged.connect(self._show_volume_db)
        self._show_volume_db(self.volume.value())

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.calib_btn = QPushButton("Calibration && settings...")      # (&& = a literal & on a button)
        self.calib_btn.setObjectName("browse")
        self.calib_btn.clicked.connect(self._open_calibration)
        self._tip(tips["calibration"], self.calib_btn)
        self.resume_btn = QPushButton("Resume...")
        self.resume_btn.setObjectName("browse")
        self.resume_btn.clicked.connect(self._resume_dialog)
        self._tip(tips["resume"], self.resume_btn)
        self.clear_btn = QPushButton("Clear...")
        self.clear_btn.setObjectName("small")
        self.clear_btn.clicked.connect(self._clear_dialog)
        self._tip(tips["clear"], self.clear_btn)
        self.reset_btn = QPushButton("Reset to defaults")
        self.reset_btn.setObjectName("small")
        self.reset_btn.clicked.connect(self._reset_settings)
        self._tip(tips["reset"], self.reset_btn)
        self.proceed_btn = QPushButton("Proceed")
        self.proceed_btn.clicked.connect(self._on_proceed)
        self._tip(tips["proceed"], self.proceed_btn)

    @staticmethod
    def _every_spinbox(tooltip: str, maximum: int = 50) -> QSpinBox:
        """A 0-*maximum* count box where 0 reads "off"."""
        box = QSpinBox()
        box.setRange(0, maximum)
        box.setSpecialValueText("off")
        box.setToolTip(tooltip)
        return box

    def _say(self, text: str, color: str = "#2e7d32") -> None:
        self.status.setStyleSheet(f"color:{color};")
        self.status.setText(text)
        self._notice_unfinished = False

    def _show_volume_db(self, value: float) -> None:
        db = 20.0 * math.log10(value) if value > 0 else float("-inf")
        self.volume_db.setText("silent" if value <= 0 else f"{db:+.1f} dB")

    # -- what applies when -----------------------------------------------------

    def _mode_value(self) -> str:
        value = self.mode.currentData()
        return value if value in _MODES else "test"

    def _select_mode(self, value: str) -> None:
        index = self.mode.findData(value)
        if index >= 0:
            self.mode.setCurrentIndex(index)

    def _on_mode_changed(self, *_args) -> None:
        """Proceed's label, and Practice's own option (greyed out in the other modes).

        Nothing comes, goes or changes width with the mode: Retry until correct
        stays in its row, and Proceed is as wide as its longest label, so the
        boxes under Session and the buttons beside Proceed stay where they are.
        """
        mode = self._mode_value()
        self.proceed_btn.setText(_PROCEED_LABELS[mode])
        self.retry.setEnabled(mode == "active")

    def _on_replays_toggled(self, on: bool) -> None:
        """The limit shows only while replays are allowed (it keeps its number meanwhile)."""
        self.replay_limit_row.setVisible(on)

    def _on_emotions_changed(self, *_args) -> None:
        self._show_stimulus_count()                 # what the ticked set leaves out

    # -- the stimuli ---------------------------------------------------------------

    def _stimulus_folder(self) -> str:
        return self.audio_dir.text().strip() or _bundled_audio_dir()

    def _use_folder(self, folder: str) -> None:
        """Put *folder* in the field (a bundled set, an import, or Calibration's "Use for sessions")."""
        self.audio_dir.setText(folder)
        self._on_stimulus_dir_changed()

    def _use_bundled(self, which: str) -> None:
        """A click on one of the "Bundled examples" links: that set becomes the Stimulus folder."""
        if which in self._bundled_sets:
            self._use_folder(self._bundled_sets[which][1])

    def _on_stimulus_dir_changed(self) -> None:
        """Count the folder's stimuli; Present is the experimenter's only when some have a video.

        A folder newly chosen also sets the three extra emotions: ticked if it
        has such clips, unticked if not (the original five stay as they are).
        """
        folder = self._stimulus_folder()
        self._count_line, self._n_stimuli, n_video, self._by_emotion = folder_summary(folder)
        self._has_video = n_video > 0
        self._show_present()
        key = os.path.normcase(os.path.abspath(folder))
        if key != self._emotions_folder:
            self._emotions_folder = key
            for tag in _EXTRA_EMOTION_TAGS:
                self.emotion_boxes[tag].setChecked(self._by_emotion.get(TAG_TO_EMOTION[tag], 0) > 0)
        self._show_stimulus_count()

    def _show_stimulus_count(self) -> None:
        """The line under the folder: what it holds, and what the ticked emotions leave out."""
        line = self._count_line
        unticked = sum(n for emotion, n in self._by_emotion.items()
                       if not self.emotion_boxes[emotion.tag].isChecked())
        if unticked:
            line += f" · {unticked} won't be played (emotion unticked)"
        self.stimulus_count.setText(line)
        self.stimulus_count.setStyleSheet("color:#5a5a7a;" if self._n_stimuli else "color:#c62828;")

    def _import_database(self) -> None:
        """Open Calibration straight on its Import database... dialog."""
        self._open_calibration(import_database=True)

    def _on_session_folder_chosen(self, folder: str) -> None:
        """Calibration's "Use for sessions" (or an import started here): that folder is the Stimulus folder."""
        self._use_folder(folder)
        problem = self._save_settings()
        self._say(f"Stimulus folder: {folder}" + (f" (Not saved: {problem})" if problem else ""))

    def _apply_emotion_names(self, names: dict) -> None:
        """Use the experimenter's names for emotions here too: on the boxes, and for the next session."""
        try:
            cleaned = set_emotion_names(names)
        except ValueError:
            cleaned = set_emotion_names(None)        # an unreadable saved name: the built-in ones
        self._emotion_names = {emotion.word: name for emotion, name in cleaned.items()}
        for tag, box in self.emotion_boxes.items():
            box.setText(TAG_TO_EMOTION[tag].label)

    def _on_emotion_names_changed(self, names: dict) -> None:
        """Calibration > Emotions & keys renamed something."""
        self._apply_emotion_names(names)
        self._save_settings()

    def _apply_keys(self, keys: dict) -> None:
        """Keep the experimenter's keys for the next session (unreadable saved ones: the usual keys)."""
        try:
            self._keys = clean_keys(keys)
        except ValueError:
            self._keys = {}

    def _on_keys_changed(self, keys: dict) -> None:
        """Calibration > Emotions & keys set a key."""
        self._apply_keys(keys)
        self._save_settings()

    def _modality_value(self) -> str:
        """The Present choice; "auto" when the folder has no videos (there is nothing to choose)."""
        return self._present_choice if self._has_video else "auto"

    def _select_modality(self, value: str) -> None:
        value = "auto" if value == "av" else value
        self._present_choice = value if self.present.findData(value) >= 0 else "auto"
        self._show_present()

    def _show_present(self) -> None:
        """Present is always there, so the window never changes size under it.

        For a folder with videos it shows the experimenter's choice. For one
        without, nothing can be chosen: it is greyed out at "Audio only" --
        what such a folder is presented as -- and the choice is kept for the
        next folder that has videos.
        """
        self.present.blockSignals(True)
        self.present.setCurrentIndex(self.present.findData(self._present_choice if self._has_video else "audio"))
        self.present.blockSignals(False)
        for widget in (self.present, self.present_label):
            widget.setEnabled(self._has_video)
            self._tip(_TIPS["present"] if self._has_video else _TIPS["present_no_video"], widget)

    def _on_present_chosen(self, *_args) -> None:
        value = self.present.currentData()
        if self._has_video and isinstance(value, str):
            self._present_choice = value

    # -- participant IDs and unfinished sessions -------------------------------

    def _save_folder(self) -> str:
        return self.save_dir.text().strip() or _default_save_dir()

    def _refresh_next_id(self) -> None:
        """Look up the save folder's next free ID (New ID then knows whether it would help)."""
        self._next_id = next_participant_id(self._save_folder())
        self._update_new_id_button()

    def _update_new_id_button(self, *_args) -> None:
        """New ID can be clicked only when it would change the field."""
        already = bool(self._next_id) and self.participant.text().strip() == self._next_id
        self.new_id_btn.setEnabled(not already)
        self.new_id_btn.setToolTip(
            f"{self._next_id} is already the next free ID in the save folder." if already
            else _TIPS["new_id"])

    def _fill_next_id(self) -> None:
        """Put the save folder's next free BIDS-style ID in the field."""
        self._refresh_next_id()
        self._auto_id = self._next_id
        self.participant.setText(self._auto_id)

    def _on_new_id(self) -> None:
        self._fill_next_id()
        self._say(f"New ID: {self._auto_id}, the next free one in the save folder.")

    def _on_save_dir_changed(self) -> None:
        """A new save folder has its own IDs and unfinished sessions."""
        if self.participant.text().strip() in ("", self._auto_id):
            self._fill_next_id()                # only replace an ID the window chose
        else:
            self._refresh_next_id()
        self._refresh_resume()

    def _interrupted_sessions(self) -> list[tuple[str, str, dict]]:
        """(label, log path, header) for each unfinished session in the save folder."""
        sessions = []
        for path in find_interrupted(self._save_folder()):
            try:
                header, done = read_session_log(path)
            except (OSError, ValueError):
                continue
            total = len(header.get("trial_order") or [])
            started = str(header.get("started_at", ""))[:16].replace("T", " ")
            mode = _MODE_NAMES.get((header.get("settings") or {}).get("mode", "test"), "Test")
            label = f"{header.get('participant', '?')}  -  {mode}, started {started}  -  {len(done)} of {total} trials done"
            sessions.append((label, path, header))
        return sessions

    def _refresh_resume(self, announce: bool = False) -> int:
        """Show how many unfinished sessions the save folder has (button, and status line).

        The status line says so when *announce* is set, or when it already showed
        this notice (it then follows a change of save folder).
        """
        n = len(find_interrupted(self._save_folder()))
        self.resume_btn.setEnabled(n > 0)
        self.resume_btn.setText(f"Resume... ({n})" if n else "Resume...")
        self.clear_btn.setEnabled(n > 0)
        if announce or self._notice_unfinished:
            if n:
                self._say(f"{n} unfinished session{'s' if n > 1 else ''} in the save folder: "
                          "click Resume... to finish it.", "#8a5300")
                self._notice_unfinished = True
            else:
                self._say("")
        return n

    def _resume_dialog(self) -> None:
        """Pick an unfinished session and carry it on where it stopped."""
        sessions = self._interrupted_sessions()
        if not sessions:
            self._say("No unfinished sessions in the save folder.")
            self._refresh_resume()
            return
        labels = [label for label, _path, _header in sessions]
        label, ok = QInputDialog.getItem(
            self, "Resume a session",
            "Unfinished sessions in the save folder (newest first). The session carries on at\n"
            "the next trial, with the settings and trial order it started with:",
            labels, 0, False)
        if not ok:
            return
        _label, path, header = sessions[labels.index(label)]
        settings = self.settings_from_form()          # only its display choice is used
        mode = (header.get("settings") or {}).get("mode", "test")
        self._launch(replace(settings, participant=str(header.get("participant", "")), mode=mode),
                     resume=path)

    def _clear_dialog(self) -> None:
        """Put away unfinished sessions that won't be resumed (moved aside, never deleted)."""
        sessions = self._interrupted_sessions()
        if not sessions:
            self._say("No unfinished sessions in the save folder.")
            self._refresh_resume()
            return
        every = f"All {len(sessions)} unfinished sessions"
        labels = [label for label, _path, _header in sessions] + ([every] if len(sessions) > 1 else [])
        label, ok = QInputDialog.getItem(
            self, "Clear an unfinished session",
            "Which session should stop being offered for Resume? (newest first)", labels, 0, False)
        if not ok:
            return
        chosen = sessions if label == every else [sessions[labels.index(label)]]
        where = os.path.join(self._save_folder(), CLEARED_DIR)
        many = len(chosen) > 1
        choice = self._choose(
            "Clear unfinished sessions?" if many else "Clear this unfinished session?",
            f"{len(chosen)} unfinished session{'s' if many else ''} will no longer be offered "
            "for Resume.",
            f"Nothing is deleted: {'the files move' if many else 'its file moves'} to {where}, "
            "trials and all. Move one back into the save folder to resume it after all.",
            ["Clear", "Cancel"],
        )
        if choice != "Clear":
            return
        moved, failed = 0, []
        for _label, path, _header in chosen:
            try:
                clear_session(path)
                moved += 1
            except OSError as exc:
                failed.append(f"{os.path.basename(path)} ({exc})")
        self._refresh_resume()
        if failed:
            self._say(f"Cleared {moved}; could not move " + ", ".join(failed), "#c62828")
        else:
            self._say(f"Cleared {moved} unfinished session{'s' if moved != 1 else ''} "
                      f"(moved to {where}).")

    def _resolve_existing_id(self, settings: ExperimentSettings) -> ExperimentSettings | None:
        """When the ID already has reports: use the next free one, reuse it, or edit it.

        Returns the settings to run with (possibly a new ID), or None to go back to
        the form. Reusing never touches the earlier reports: every file name has
        its own date and time.
        """
        folder = settings.save_dir or _default_save_dir()
        pid = settings.participant
        if not has_reports(pid, folder):
            return settings
        amended = amend_participant_id(pid, folder)
        use, reuse = f"Use {amended}", f"Reuse {pid}"
        choice = self._choose(
            "Participant ID already used",
            f"'{pid}' already has reports in {folder}.",
            f"{use}: a new participant gets the next free ID.\n"
            f"{reuse}: another session for the same participant; the earlier reports "
            "stay (every file name has its own date and time).\n"
            "Edit ID: go back and type a different one.",
            [use, reuse, "Edit ID"],
        )
        if choice == use:
            self.participant.setText(amended)
            self._auto_id = amended
            return replace(settings, participant=amended)
        if choice == reuse:
            return settings
        self.participant.setFocus()
        self.participant.selectAll()
        return None

    def _browse_button(self, target: QLineEdit, on_change=None) -> QPushButton:
        button = QPushButton("Browse...")
        button.setObjectName("browse")
        button.setToolTip("Choose a folder.")
        button.clicked.connect(lambda: self._browse_into(target, on_change))
        return button

    def _browse_into(self, target: QLineEdit, on_change=None) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose folder", target.text() or os.getcwd())
        if path:
            target.setText(path)
            if on_change is not None:
                on_change()

    # -- background picker -------------------------------------------------

    def _populate_backgrounds(self, select: str) -> None:
        """(Re)fill the Background list -- bundled pictures, then the user's -- and select *select*."""
        bundled, user = background_folders()
        self.background.blockSignals(True)
        self.background.clear()
        self.background.addItem("Calm gradient (default)", SPEC_DEFAULT)
        for path in list_pictures(bundled):
            self.background.addItem(friendly_name(path), path)
        for path in list_pictures(user):
            self.background.addItem(f"{friendly_name(path)} (added)", path)
        self.background.addItem("None (plain)", SPEC_NONE)
        self.background.blockSignals(False)
        self._select_background(select)
        self._start_background_icons()

    def _start_background_icons(self) -> None:
        """Give each Background item a small preview, one per event-loop turn."""
        self._icon_queue = list(range(self.background.count()))
        QTimer.singleShot(0, self._next_background_icon)

    def _next_background_icon(self) -> None:
        while self._icon_queue:
            index = self._icon_queue.pop(0)
            value = self.background.itemData(index)
            if not isinstance(value, str):
                continue
            try:
                icon = QIcon(_pixmap(_thumbnail_image(value, _ICON_SIZE)))
            except Exception:  # noqa: BLE001 -- a preview is a nicety
                continue
            self.background.setItemIcon(index, icon)
            QTimer.singleShot(0, self._next_background_icon)
            return

    def _background_value(self) -> str:
        value = self.background.currentData()
        return value if isinstance(value, str) else SPEC_DEFAULT

    def _select_background(self, value: str) -> None:
        index = self.background.findData(value)
        if index < 0 and value and os.path.isfile(value):
            # A picture set elsewhere (e.g. on the command line): list it too.
            self.background.insertItem(self.background.count() - 1,
                                       f"{friendly_name(value)} (custom)", value)
            index = self.background.findData(value)
        self.background.setCurrentIndex(max(0, index))
        self._on_background_changed()

    def _on_background_changed(self, *_args) -> None:
        """Preview the choice: the picture, or the slideshow's first pictures from it."""
        value = self._background_value()
        slideshow = self.slideshow.isChecked()
        key = f"{SPEC_SLIDESHOW} from {value}" if slideshow else value
        if key not in self._thumbs:
            self._thumbs[key] = _pixmap(_thumbnail_image(SPEC_SLIDESHOW if slideshow else value,
                                                         first=value))
        self.bg_preview.setPixmap(self._thumbs[key])

    def _on_slideshow_toggled(self, on: bool) -> None:
        self.slideshow_options.setVisible(on)
        self._on_background_changed()

    def _add_pictures(self) -> None:
        """"Add picture...": import into ~/.emognition/backgrounds, then select the last one."""
        from ..imaging import PictureError, import_picture

        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Add background pictures", os.path.expanduser("~"), _PICTURE_FILTER)
        if not paths:
            return
        added, problems = [], []
        for path in paths:
            try:
                added.append(import_picture(path, user_backgrounds_dir()))
            except PictureError as exc:
                problems.append(str(exc))
            except OSError as exc:      # e.g. the personal folder isn't writable
                problems.append(f"{os.path.basename(path)}: {exc}")
        if added:
            self._populate_backgrounds(added[-1])
            self._say(f"Added {len(added)} picture(s).")
        if problems:
            QMessageBox.warning(self, "Some pictures were not added", "\n".join(problems))

    # -- settings <-> form ----------------------------------------------

    def settings_from_form(self) -> ExperimentSettings:
        return ExperimentSettings(
            participant=self.participant.text().strip() or next_participant_id(self._save_folder()),
            experimenter=self.experimenter.text().strip() or "APPstaff",
            # The bundled clips / default save folder are stored as "" ("use the
            # default"), never as this install's absolute path: after an upgrade
            # or a move, that path would point at a stale or missing copy.
            audio_dir=_stimulus_setting(self.audio_dir.text().strip()),
            save_dir=_unless_default(self.save_dir.text().strip(), _default_save_dir()),
            caption=self.caption.currentData(),
            fullscreen=self.fullscreen.isChecked(),
            shuffle=self.shuffle.isChecked(),
            allow_replays=self.allow_replays.isChecked(),
            max_replays=self.max_replays.limit,
            amp_visualizer=self.amp_visualizer.isChecked(),
            volume=self.volume.value(),
            emotions=[t for t, b in self.emotion_boxes.items() if b.isChecked()],
            emotion_names=dict(self._emotion_names),
            layout=self.faces.currentData() or DEFAULT_LAYOUT,
            key_numbers=self.key_numbers.isChecked(),
            keys=dict(self._keys),
            mode=self._mode_value(),
            background=self._background_value(),
            slideshow=self.slideshow.isChecked(),
            background_every=self.bg_every.value(),
            background_shuffle=self.bg_shuffle.isChecked(),
            retry_until_correct=self.retry.isChecked(),
            next_button=self.next_button.isChecked(),
            stars_every=self.stars_every.value(),
            break_every=self.break_every.value(),
            max_run=self.max_run.value(),
            modality=self._modality_value(),
            av_offset_ms=self._av_offset_ms,
        )

    def apply_settings(self, s: ExperimentSettings) -> None:
        self.participant.setText(s.participant)
        self.experimenter.setText(s.experimenter)
        self.audio_dir.setText(resolve_stimulus_dir(s.audio_dir) if s.audio_dir else "")
        self.save_dir.setText(s.save_dir)
        if self.caption.findData(s.caption) >= 0:
            self.caption.setCurrentIndex(self.caption.findData(s.caption))
        self.fullscreen.setChecked(s.fullscreen)
        self.shuffle.setChecked(s.shuffle)
        self.amp_visualizer.setChecked(s.amp_visualizer)
        self.volume.setValue(s.volume)
        self._apply_emotion_names(s.emotion_names)
        self._apply_keys(s.keys)
        for tag, box in self.emotion_boxes.items():
            box.setChecked(tag in s.emotions)
        self.faces.setCurrentIndex(max(0, self.faces.findData(s.layout)))
        self.key_numbers.setChecked(s.key_numbers)
        self.allow_replays.setChecked(s.allow_replays)
        self.max_replays.set_limit(s.max_replays)
        self._select_mode(s.mode)
        self.bg_every.setValue(s.background_every)
        self.bg_shuffle.setChecked(s.background_shuffle)
        self.retry.setChecked(s.retry_until_correct)
        self.next_button.setChecked(s.next_button)
        self.stars_every.setValue(s.stars_every)
        self.break_every.setValue(s.break_every)
        self.max_run.setValue(s.max_run)
        background, slideshow = s.background or SPEC_DEFAULT, s.slideshow
        if background == SPEC_SLIDESHOW:                 # the old way to say it
            background, slideshow = SPEC_DEFAULT, True
        self.slideshow.setChecked(slideshow)
        self._on_slideshow_toggled(slideshow)            # (toggled doesn't fire if unchanged)
        self._select_background(background)
        self._select_modality(s.modality)
        self._av_offset_ms = s.av_offset_ms
        if self.audio_dir.text():
            # The emotions are as saved: this folder is not "newly chosen".
            self._emotions_folder = os.path.normcase(os.path.abspath(self.audio_dir.text()))
            self._on_stimulus_dir_changed()

    def _save_settings(self) -> str:
        """Remember the form for next time; returns why that failed ("" when saved)."""
        try:
            self.settings_from_form().save(self.settings_path)
        except OSError as exc:
            return str(exc)
        return ""

    def _reset_settings(self) -> None:
        """Every session option back to its default; the folders, experimenter and Volume stay."""
        choice = self._choose(
            "Reset to defaults?",
            "Every session option goes back to its default: Test with the folder's emotions, "
            "shuffled, up to 5 replays, full screen, faces in a circle without key numbers, "
            "English captions, the calm gradient, no pacing, audiovisual.",
            "Kept: the stimulus and save folders, the experimenter, the Volume (your SPL "
            "calibration depends on it) and your names and keys for the emotions.",
            ["Reset", "Cancel"],
        )
        if choice != "Reset":
            return
        self.apply_settings(replace(
            ExperimentSettings(), experimenter=self.experimenter.text(),
            audio_dir=self.audio_dir.text(), save_dir=self.save_dir.text(),
            volume=self.volume.value(), emotion_names=dict(self._emotion_names),
            keys=dict(self._keys)))
        self._emotions_folder = None            # the defaults include the folder's extra emotions
        self._on_stimulus_dir_changed()
        self._fill_next_id()
        problem = self._save_settings()
        self._say("Settings reset to their defaults." + (f" (Not saved: {problem})" if problem else ""))

    # -- actions ---------------------------------------------------------

    def _on_proceed(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            return  # a session is already running; ignore (also: window is hidden)
        settings = self.settings_from_form()
        if not settings.emotions:
            self._say("Select at least one emotion.", "#c62828")
            return
        try:   # the keys of this session: two faces can't share one (the session checks it too)
            session_keys([TAG_TO_EMOTION[tag] for tag in settings.emotions], settings.keys)
        except ValueError as exc:
            self._say(str(exc), "#c62828")
            return
        self._on_stimulus_dir_changed()         # the folder may have changed since it was counted
        if not self._n_stimuli:
            self._say(f"{self._stimulus_folder()}: {self.stimulus_count.text()}", "#c62828")
            return
        try:   # same check the session makes, but before anything launches
            resolve_background(settings.background_spec, picture_folders=background_folders(),
                               first=settings.slideshow_first or None)
        except ValueError as exc:
            self._say(str(exc), "#c62828")
            return
        resume = self._ask_resume(settings)
        if resume is None:
            return
        if not resume:
            settings = self._resolve_existing_id(settings)
            if settings is None:
                return
        self._launch(settings, resume=resume)

    def _launch(self, settings: ExperimentSettings, resume: str = "") -> None:
        """Start a session (or, with *resume*, carry an unfinished one on) in its own process."""
        self._settings_warning = ""
        if not resume:
            try:
                settings.save(self.settings_path)   # persist what the experimenter set
            except OSError as exc:
                self._settings_warning = f" (Settings could not be saved: {exc})"

        # Decide where the experiment runs: on an extended display (not the
        # experimenter's), fullscreen; otherwise honour the Full-screen checkbox.
        self._participant = settings.participant
        launch = replace(settings)
        launch.screen, launch.fullscreen = self._choose_display(settings.fullscreen)
        if resume:     # the log holds the settings; only the display is chosen now
            cmd = self_command(resume_argv(resume, launch.screen, launch.fullscreen))
        else:
            cmd = self_command(launch.to_argv())
        self._proc = QProcess(self)
        self._out = LineBuffer()            # reassembles lines split across pipe reads
        self._launch_error: str | None = None
        self._proc.finished.connect(self._on_experiment_finished)
        self._proc.errorOccurred.connect(self._on_process_error)
        self._proc.setProgram(cmd[0])
        self._proc.setArguments(cmd[1:])
        # Merge stdout + stderr so both land in our read slot and the log.
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # We read output ourselves (not setStandardOutputFile) so we can parse
        # JSON status lines for the monitor AND write everything to the log.
        self._log_path = os.path.join(os.path.dirname(self.settings_path),
                                      "last_session.log")
        self._log_fh = open(self._log_path, "w", encoding="utf-8")
        self._proc.readyReadStandardOutput.connect(self._on_proc_output)

        # Open the monitor window on the experimenter's screen.
        # On a single-display setup the monitor would overlay the experiment,
        # so ask the experimenter whether they want it.
        if self._should_open_monitor():
            self._open_monitor(settings.participant, settings.mode)

        self.hide()
        self._proc.start()

    def _ask_resume(self, settings: ExperimentSettings) -> str | None:
        """Offer to finish this participant's interrupted session, if one is saved.

        Returns the log to resume, "" for a new session, or None to cancel. The
        unfinished log is never deleted from here: its trials are real data.
        """
        folder = settings.save_dir or _default_save_dir()
        logs = find_interrupted(folder, settings.participant)
        if not logs:
            return ""
        try:
            header, done = read_session_log(logs[0])
        except (OSError, ValueError):
            return ""                         # unreadable: don't block a new session over it
        total = len(header.get("trial_order") or [])
        started = str(header.get("started_at", ""))[:16].replace("T", " ")
        choice = self._choose(
            "Unfinished session found",
            f"'{settings.participant}' has an unfinished session from {started}: "
            f"{len(done)} of {total} trials done.",
            "Resume carries on where it stopped, with the same settings and trial "
            "order. Either way, the trials already done stay saved.",
            ["Resume", "Start new", "Cancel"],
        )
        return {"Resume": logs[0], "Start new": ""}.get(choice)

    def _choose(self, title: str, text: str, detail: str, buttons: list[str]) -> str | None:
        """Ask a question with named buttons; return the one clicked (the first is the default)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText(detail)
        made = [box.addButton(label, QMessageBox.ButtonRole.ActionRole) for label in buttons]
        box.setDefaultButton(made[0])
        box.exec()
        clicked = box.clickedButton()
        return next((label for label, b in zip(buttons, made) if b is clicked), None)

    def _choose_display(self, user_fullscreen: bool) -> tuple[int, bool]:
        """Pick (screen_index, fullscreen) for the experiment window.

        With an extended display, run fullscreen on a screen OTHER than the one
        the setup window is on. With a single display, honour the checkbox.
        """
        screens = QApplication.screens()
        if len(screens) > 1:
            try:
                here = screens.index(self.screen())
            except ValueError:
                here = 0
            other = next((i for i in range(len(screens)) if i != here), 0)
            return other, True
        return 0, user_fullscreen

    def _should_open_monitor(self) -> bool:
        """Return True if the monitor window should be opened.

        With multiple screens the monitor always opens (it lives on the
        experimenter's screen while the experiment runs on another).  With a
        single screen, opening the monitor would overlay the experiment window,
        so we ask first.
        """
        if len(QApplication.screens()) > 1:
            return True
        dlg = QMessageBox(self)
        dlg.setWindowTitle("Single monitor detected")
        dlg.setText(
            "Only one monitor is connected.\n\n"
            "The monitoring window will appear on the same screen as the "
            "experiment.\n\nOpen the monitoring window anyway?"
        )
        dlg.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        dlg.setDefaultButton(QMessageBox.StandardButton.No)
        return dlg.exec() == QMessageBox.StandardButton.Yes

    def _open_monitor(self, participant: str, mode: str) -> None:
        """Open the experimenter monitor on the same screen as this window."""
        from .monitor_window import MonitorWindow

        if self._monitor is not None:
            self._monitor.close()
        self._monitor = MonitorWindow()
        # Seed it with the start event so the header is populated immediately.
        self._monitor.handle_event({"status": "start", "total": 0,
                                    "mode": mode, "participant": participant})
        # Position the monitor near the config window (top-right corner).
        my_geo = self.frameGeometry()
        self._monitor.move(my_geo.right() + 12, my_geo.top())
        self._monitor.show()

    def _on_proc_output(self) -> None:
        """Read stdout lines from the experiment process.

        Every complete line goes to the session log; lines that look like JSON
        status events are also forwarded to the monitor window. Bytes are
        buffered until a line is complete (a pipe read can end mid-line, or in
        the middle of a multi-byte character).
        """
        if self._proc is None:
            return
        self._handle_lines(self._out.feed(bytes(self._proc.readAllStandardOutput())))

    def _handle_lines(self, lines: list[str]) -> None:
        for line in lines:
            if self._log_fh is not None:
                try:
                    self._log_fh.write(line + "\n")
                    self._log_fh.flush()
                except Exception:
                    pass
            stripped = line.strip()
            if stripped.startswith("{") and self._monitor is not None:
                try:
                    self._monitor.handle_event(json.loads(stripped))
                except Exception:
                    pass

    def _on_process_error(self, error) -> None:
        """QProcess error: a launch that never started must not look like success."""
        if error == QProcess.ProcessError.FailedToStart:
            detail = self._proc.errorString() if self._proc is not None else ""
            self._launch_error = f"Could not start the session: {detail}"
            self._on_experiment_finished()

    def _open_calibration(self, _checked: bool = False, *, import_database: bool = False) -> None:
        from .calibration_window import CalibrationWindow

        self._save_settings()                   # the latest choices survive whatever happens next
        # The folder being set up, the Volume the SPL tone must play at (the
        # session's), and the experimenter's names for the emotions. What
        # Calibration decides for sessions -- a folder to use, new names --
        # comes back by its signals.
        folder = self.audio_dir.text().strip() or None
        self._calib = CalibrationWindow(folder=folder, volume=self.volume.value(),
                                        session_folder=folder or _bundled_audio_dir(),
                                        emotion_names=dict(self._emotion_names), keys=dict(self._keys))
        self._calib.use_for_sessions.connect(self._on_session_folder_chosen)
        self._calib.emotion_names_changed.connect(self._on_emotion_names_changed)
        self._calib.keys_changed.connect(self._on_keys_changed)
        # Delete on close so 'destroyed' fires and the setup window comes back.
        self._calib.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._calib.destroyed.connect(self._on_calibration_closed)
        self.hide()
        self._calib.show()
        if import_database:                     # "Import database..." here: straight to its dialog
            QTimer.singleShot(0, self._calib.import_for_sessions)

    def _on_calibration_closed(self) -> None:
        self._calib = None
        self._on_stimulus_dir_changed()         # Calibration may have renamed or imported files
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_settings()                   # next time starts from these choices
        if self._calib is not None:
            self._calib.close()
            self._calib = None
        if self._monitor is not None:
            self._monitor.close()
            self._monitor = None
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.terminate()             # WM_CLOSE on Windows, SIGTERM elsewhere
            if not self._proc.waitForFinished(3000):
                self._proc.kill()
        super().closeEvent(event)
        # The app quits only when this window closes (see run_config_ui).
        QApplication.instance().quit()

    def _on_experiment_finished(self, *args) -> None:
        """Bring the setup window back once the experiment process has ended."""
        # Pass on a last line that had no newline, then close the log file.
        if getattr(self, "_out", None) is not None:
            self._handle_lines(self._out.flush())
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None
        # Close the monitor window.
        if self._monitor is not None:
            self._monitor.close()
            self._monitor = None
        if self.isVisible():
            return
        self.show()
        self.raise_()
        self.activateWindow()
        self._show_outcome()
        self._refresh_resume()            # a session may have finished one, or left one

    def _show_outcome(self) -> None:
        """Tell the experimenter honestly how the session ended."""
        log = getattr(self, "_log_path", "last_session.log")
        who = getattr(self, "_participant", "")
        launch_error = getattr(self, "_launch_error", None)
        proc = self._proc
        crashed = proc is not None and proc.exitStatus() == QProcess.ExitStatus.CrashExit
        code = proc.exitCode() if proc is not None else 0
        if launch_error:
            message, ok = launch_error, False
        elif crashed:
            message, ok = f"Session for '{who}' CRASHED. See {log}", False
        elif code == 3:     # app.py: the session ran but a report format failed
            message, ok = f"Session for '{who}' finished, but some reports failed. See {log}", False
        elif code != 0:
            message, ok = f"Session FAILED (exit {code}). See {log}", False
        else:
            message, ok = f"Session for '{who}' finished.", True
        message += getattr(self, "_settings_warning", "")
        self._say(message, "#2e7d32" if ok else "#c62828")
        if ok or code == 3:
            # A session was recorded: move on to the next free ID, so the next
            # participant isn't saved under this one by accident.
            self._fill_next_id()


def configure_app(app: QApplication) -> QApplication:
    """The shared light theme (ui/theme.py), and quit only when the setup window closes.

    Qt's default -- quit when the last *visible* window closes -- fired when the
    experimenter closed the monitor mid-session (the setup window is hidden
    then), and quitting destroys the QProcess, which kills the experiment.
    """
    apply_theme(app)
    app.setQuitOnLastWindowClosed(False)
    return app


def run_config_ui(settings_path: str | None = None) -> int:
    """Open the setup screen; returns the Qt exit code when the window closes."""
    app = configure_app(QApplication.instance() or QApplication(sys.argv[:1]))
    window = ConfigWindow(settings_path=settings_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run_config_ui())
