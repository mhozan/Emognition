# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The experimenter Calibration window (PyQt6): check, document and calibrate a stimulus set.

One stimulus folder, chosen at the top, for five tabs:

* **Stimuli / naming** -- what each file name says (emotion, speaker sex), how
  balanced the set is, the manifest (stimuli.tsv + .json), legacy -> BIDS names.
  (wraps emognition.naming)
* **Clip check** -- a quick check of every file (level, clipping, DC offset,
  noise, speech span, flags) in a sortable table, the selected clip fully
  analysed and playable, and spectrogram cards for all on request: a whole
  database checked at a glance. (ui/clip_check.py)
* **Loudness & trim** -- what calibration would change, clip by clip (a table,
  and charts before vs after), then Apply -> a new ``*_calibrated`` folder; the
  written files are measured again, so the charts show what was written.
  (audio.preprocess, audio.review)
* **SPL tone** -- a 1 kHz tone at the folder's average level for setting the
  presentation level on a sound level meter, played by a separate process at the
  session's Volume (audio never touches this Qt process).
* **Emotions & keys** -- the eight emotions, their codes and file-name words,
  the experimenter's own names for them, and the keys that answer (shortcuts
  for a response pad included). (ui/emotions_tab.py)

Three things decided here go back to the setup window, by signal: a folder to
**use for sessions** (the calibrated copies, an imported database, any folder
browsed to), the emotions' names, and the keys. Run on its own, the window writes them to
the saved settings instead.

Every tab explains its methods in a "How it works" panel (ui/calibration_help.py)
and every control has a tooltip. Anything slow runs on a thread pool, with its
progress shown (ui/jobs.py), and anything audible in a separate process. Nothing
writes to the stimulus folder except the explicit Rename.
"""

from __future__ import annotations

import os
import sys
from PyQt6.QtCore import QProcess, Qt, QThreadPool, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..audio import NormalizationMethod, apply_plan, average_rms, folder_sources, plan_batch
from ..audio.analysis import db
from ..audio.preprocess import DEFAULT_PAD_S
from ..audio.review import before_after, in_sentence, measure_written, not_padded_note, silence_words
from ..config import DEFAULT_VOLUME
from ..core.emotions import EMOTIONS_IN_ORDER, ORIGINAL_EMOTIONS, set_emotion_names
from ..naming import (
    apply_rename_plan,
    build_manifest,
    canonical_rename_plan,
    merge_manifest,
    read_manifest_tsv,
    scan_folder,
    scan_stimuli,
    write_data_dictionary,
    write_manifest,
)
from .assets import audio_dir, resolve_stimulus_dir, self_command
from .calibration_charts import BalanceChart, StripChart, fmt_value
from .calibration_help import (
    HELP_CSS,
    TIPS,
    clips_help,
    emotions_help,
    loudness_help,
    minus,
    stimuli_help,
    tone_help,
    tone_numbers,
)
from .clip_check import ClipCheckTab
from .emotions_tab import EmotionsTab
from .fit import SteadyLabel
from .jobs import Job
from .theme import apply_theme, roomy_drop_downs

# Layout and accents only; colours, fields and popups come from the shared theme.
_STYLE = """
QWidget { font-size: 13px; }
QLabel { background: transparent; }
QLabel#status { color: #5a5a7a; }
QLabel#heading { font-weight: 700; color: #2a2250; }
QLabel#toneLevel { font-size: 14px; }
QPushButton {
    background: #6c5ce7; color: #ffffff; border: none;
    border-radius: 8px; padding: 7px 14px; font-weight: 700;
}
QPushButton:hover { background: #5a4bd0; }
QPushButton:pressed { background: #4d3fb8; }
QPushButton:disabled { background: #b7b1e0; }
QPushButton#secondary { background: #ececf5; color: #3a3a5a; font-weight: 600; }
QPushButton#secondary:hover { background: #dedeee; }
QPushButton#secondary:checked { background: #dcd8fa; color: #2a2250; }
QTextBrowser { background: #fbfbfe; border: 1px solid #e3e3ef; border-radius: 8px; padding: 4px; }
QPushButton#secondary:disabled { background: #f2f2f7; color: #a3a3b8; }
"""

# The loudness table's short headers (the chart panels carry the long titles).
_COLUMNS = {"duration": "Duration (s)", "lead": "Before speech (ms)", "tail": "After speech (ms)",
            "peak": "Peak (dBFS)"}

# A column is as wide as its longest text, up to this: a BIDS-style file name runs to
# sixty characters and would push every other column out of sight.
_COLUMN_MAX = 260


def _table(headers: list[str], tips: list[str] | None = None) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    _set_headers(t, headers, tips)
    t.horizontalHeader().setStretchLastSection(True)
    # One line a row, a long text ending in an ellipsis: a name keeps its start, which
    # says who and which emotion (the whole of it is in the cell's tooltip).
    t.setWordWrap(False)
    t.setTextElideMode(Qt.TextElideMode.ElideRight)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setVisible(False)
    return t


def _set_headers(table: QTableWidget, headers: list[str], tips: list[str] | None = None) -> None:
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    for i, tip in enumerate(tips or ()):
        item = table.horizontalHeaderItem(i)
        if item is not None:
            item.setToolTip(tip)


def _fill(table: QTableWidget, rows: list[list[str]]) -> None:
    """Put *rows* in *table*, leaving it scrolled where it was (a refresh isn't a jump to the top)."""
    across, down = table.horizontalScrollBar().value(), table.verticalScrollBar().value()
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            item = QTableWidgetItem(val)
            item.setToolTip(val)                           # the whole text, where a column cuts it
            table.setItem(r, c, item)
    table.resizeColumnsToContents()
    for c in range(table.columnCount() - 1):               # (the last column takes what is left)
        if table.columnWidth(c) > _COLUMN_MAX:
            table.setColumnWidth(c, _COLUMN_MAX)
    table.horizontalScrollBar().setValue(across)
    table.verticalScrollBar().setValue(down)


def _set_help(browser: QTextBrowser, html: str) -> None:
    """New text for a "How it works" panel, left scrolled where the reader was."""
    at = browser.verticalScrollBar().value()
    browser.setHtml(html)
    browser.verticalScrollBar().setValue(min(at, browser.verticalScrollBar().maximum()))


def _status() -> QLabel:
    """A tab's status line: always two lines tall, so what is under it never moves (ui/fit.py)."""
    label = SteadyLabel("")
    label.setObjectName("status")
    return label


def _row(*items) -> QHBoxLayout:
    """Widgets (or ints, as spacing) in a row, pushed to the left."""
    row = QHBoxLayout()
    for item in items:
        if isinstance(item, int):
            row.addSpacing(item)
        else:
            row.addWidget(item)
    row.addStretch(1)
    return row


def clip_count(groups) -> str:
    """The folder line: ``10 clips``, or ``36 clips, 36 with video``."""
    n, videos = len(groups), sum(1 for g in groups if g.video)
    text = f"{n} clip{'s' if n != 1 else ''}"
    return text + (f", {videos} with video" if videos else "")


def rename_question(plan) -> str:
    """The question asked before a rename: how many files, and what stays safe."""
    n = len(plan)
    return (f"Rename {n} file{'s' if n != 1 else ''} in this folder to BIDS-style names? "
            "No file is overwritten, and a sound file and its video are renamed together.")


def rename_preview(plan, shown: int = 4) -> str:
    """The first few renames, for the confirmation's small print."""
    lines = [f"{old}  \u2192  {new}" for old, new in plan[:shown]]
    if len(plan) > shown:
        lines.append(f"\u2026 and {len(plan) - shown} more")
    return "\n".join(lines)


def database_hint(records) -> str:
    """" These look like RAVDESS files: ..." when names Emognition can't read are a database's."""
    from ..naming.importer import identify

    unread = [r.filename for r in records if r.status == "UNRECOGNIZED"]
    db = identify(unread) if unread else None
    if db is None:
        return ""
    return (f" These look like {db.name} files: Import database... copies them with Emognition's "
            "names (the originals stay as they are).")


def stimuli_summary(records) -> str:
    """One line for the Stimuli tab: how many files a session can use, and why not the rest."""
    usable = sum(1 for r in records if r.recognized)
    unreadable = sum(1 for r in records if r.status == "UNRECOGNIZED")
    other = len(records) - usable - unreadable
    text = f"{usable}/{len(records)} recognized."
    if other:
        text += f" {other} not one of Emognition's emotions (not used)."
    if unreadable:
        text += f" {unreadable} with a name that can't be read."
    return text


def _calibrated_dir(folder: str) -> str:
    return os.path.normpath(folder) + "_calibrated"


def _same_folder(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and (os.path.normcase(os.path.abspath(a))
                                    == os.path.normcase(os.path.abspath(b)))


class CalibrationWindow(QWidget):
    """Tabbed calibration tools for the experimenter.

    *folder* is the stimulus folder to start on (the setup window passes its
    Stimulus folder; default: the bundled clips) and *volume* the session Volume
    the SPL tone must play at (the setup window's; default 0.8).
    *session_folder* is the folder sessions use now (default: *folder*), so the
    window can tell when it is looking at another one; *emotion_names* the
    experimenter's names for emotions (emotion word -> name) and *keys* their
    own keys (action -> chord, core/keys.py).

    Signals: :attr:`use_for_sessions` (a folder path) when the experimenter
    chooses a folder for the sessions, :attr:`emotion_names_changed` (emotion
    word -> name) when an emotion is renamed, and :attr:`keys_changed` (action ->
    chord) when a key is set. The caller keeps the settings.
    """

    use_for_sessions = pyqtSignal(str)
    emotion_names_changed = pyqtSignal(dict)
    keys_changed = pyqtSignal(dict)

    def __init__(self, folder: str | None = None, volume: float | None = None, *,
                 session_folder: str | None = None, emotion_names: dict | None = None,
                 keys: dict | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Emognition - Calibration & settings")
        self.setStyleSheet(_STYLE)
        self.resize(1200, 800)
        self._volume = DEFAULT_VOLUME if volume is None else max(0.0, min(1.0, volume))
        self._session_folder = session_folder or folder or audio_dir()
        try:                                               # names every tab then reads (Emotion.label)
            set_emotion_names(emotion_names)
        except ValueError:
            set_emotion_names(None)
        self._keys = dict(keys or {})                      # shown, and set, in the Emotions & keys tab
        self._tone_proc: QProcess | None = None
        self._tone_stopping = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)                    # these tabs: one step at a time
        self._busy: Job | None = None                      # the step running now
        self._refresh_after_task = False                   # a tab asked while busy
        self._helps: list[QTextBrowser] = []
        # What each tab shows, and for which folder (each refreshes when shown).
        self._stim_for: str | None = None
        self._plan = None
        self._plan_for: tuple | None = None     # what the plan on show was made for (_loudness_key)
        self._written_dir: str | None = None
        self._tone_rms: float | None = None
        self._tone_for: str | None = None
        self._emotions_for: str | None = None

        self.folder = QLineEdit(folder or audio_dir())
        self.folder.setToolTip(TIPS["folder"])
        self.folder.editingFinished.connect(self._on_folder_edited)
        self._last_folder = self.folder.text()
        browse = self._button("Browse...", "Choose the stimulus folder.", secondary=True)
        browse.clicked.connect(self._browse)
        self.folder_info = QLabel("")           # ("16 clips, 16 with video": one line, beside the folder)
        self.folder_info.setObjectName("status")
        self.folder_info.setWordWrap(False)
        self.use_btn = self._button("Use for sessions", TIPS["use_for_sessions"], secondary=True)
        self.use_btn.clicked.connect(self._use_for_sessions)
        self.help_btn = self._button("How it works", TIPS["help"], secondary=True)
        self.help_btn.setCheckable(True)
        self.help_btn.setChecked(True)
        self.help_btn.toggled.connect(self._show_help)
        top = QHBoxLayout()
        label = QLabel("Stimulus folder")
        label.setToolTip(TIPS["folder"])
        top.addWidget(label)
        top.addWidget(self.folder, 1)
        top.addWidget(browse)
        top.addWidget(self.folder_info)
        top.addWidget(self.use_btn)
        top.addSpacing(12)
        top.addWidget(self.help_btn)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._stimuli_tab(), "Stimuli / naming")
        self.tabs.addTab(self._clips_tab(), "Clip check")
        self.tabs.addTab(self._loudness_tab(), "Loudness && trim")
        self.tabs.addTab(self._tone_tab(), "SPL tone")
        self.tabs.addTab(self._emotions_tab(), "Emotions && keys")
        self.tabs.currentChanged.connect(lambda _index: self._refresh_tab())
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.tabs)
        roomy_drop_downs(self)
        self._count_files()

    # -- building blocks --------------------------------------------------

    @staticmethod
    def _button(text: str, tip: str, *, secondary: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        if secondary:
            button.setObjectName("secondary")
        return button

    def _with_help(self, content: QWidget, html: str) -> tuple[QSplitter, QTextBrowser]:
        """*content* with its "How it works" panel beside it (drag the divider to resize)."""
        browser = QTextBrowser()
        browser.document().setDefaultStyleSheet(HELP_CSS)
        browser.document().setIndentWidth(16)               # list indent (Qt's default is 40 px)
        browser.setHtml(html)
        browser.setOpenExternalLinks(True)              # the database guide links to each database
        browser.setMinimumWidth(280)
        browser.setVisible(self.help_btn.isChecked() if hasattr(self, "help_btn") else True)
        self._helps.append(browser)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(content)
        split.addWidget(browser)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([830, 350])
        split.setChildrenCollapsible(False)
        return split, browser

    def _show_help(self, on: bool) -> None:
        for browser in self._helps:
            browser.setVisible(on)

    # -- Stimuli / naming -------------------------------------------------

    def _stimuli_tab(self) -> QWidget:
        self.stim_table = _table(
            ["File", "Video", "Recording ID", "Emotion", "Sex", "Status"],
            [TIPS["col_file"], TIPS["col_video"], TIPS["col_recording"], TIPS["col_emotion"],
             TIPS["col_sex"], TIPS["col_status"]])
        self.stim_status = _status()
        self.balance = BalanceChart()
        inspect = self._button("Inspect", TIPS["inspect"])
        inspect.clicked.connect(self._inspect_stimuli)
        write = self._button("Write stimuli.tsv + .json", TIPS["write_manifest"], secondary=True)
        write.clicked.connect(self._write_manifest)
        rename = self._button("Rename legacy → canonical", TIPS["rename"], secondary=True)
        rename.clicked.connect(self._rename_canonical)
        import_db = self._button("Import database...", TIPS["import_db"], secondary=True)
        import_db.clicked.connect(self._import_database)

        heading = QLabel("Balance")
        heading.setObjectName("heading")
        heading.setToolTip(TIPS["balance"])
        side = QVBoxLayout()
        side.addWidget(heading)
        side.addWidget(self.balance)
        side.addStretch(1)
        body = QHBoxLayout()
        body.addWidget(self.stim_table, 3)
        body.addLayout(side, 2)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(_row(inspect, write, rename, 12, import_db))
        layout.addLayout(body, 1)
        layout.addWidget(self.stim_status)
        split, self.stim_help = self._with_help(content, stimuli_help())
        return split

    def _read_records(self):
        return build_manifest(self.folder.text())

    def _inspect_stimuli(self) -> None:
        folder = self.folder.text()
        try:
            recs = self._read_records()
        except OSError as exc:
            self.stim_status.setText(f"Could not read the folder: {exc}")
            return
        self._stim_for = folder
        _fill(self.stim_table, [
            [r.filename, r.video if r.video != r.filename else "(the same file)",
             r.recording_id, r.emotion or "?", r.sex or "?", r.status]
            for r in recs
        ])
        self._show_balance(recs)
        self.stim_status.setText(stimuli_summary(recs) + database_hint(recs))

    def _show_balance(self, recs) -> None:
        """Clips per emotion (in report-code order) and speaker sex.

        The original five always have a row, as a session's reports do; calm,
        disgusted and surprised get one when the folder has such clips.
        """
        rows = []
        for emotion in EMOTIONS_IN_ORDER:
            counts = [sum(1 for r in recs if r.emotion == emotion.word and r.sex == sex)
                      for sex in ("f", "m", "u")]
            if emotion in ORIGINAL_EMOTIONS or any(counts):
                rows.append((emotion.label, counts))
        self.balance.set_counts(rows, ("Female", "Male", "Unknown"),
                                unrecognized=sum(1 for r in recs if not r.recognized))

    def _write_manifest(self, renamed=()) -> None:
        """(Re)write stimuli.tsv, keeping anything typed into an existing one."""
        folder = self.folder.text()
        path = os.path.join(folder, "stimuli.tsv")
        try:
            recs = self._read_records()
        except OSError as exc:
            self.stim_status.setText(f"Could not read the folder: {exc}")
            return
        if os.path.exists(path):
            try:
                recs = merge_manifest(recs, read_manifest_tsv(path), renamed=renamed)
            except (OSError, ValueError) as exc:
                self.stim_status.setText(f"stimuli.tsv not updated (could not read it: {exc})")
                return
        write_manifest(recs, path)
        write_data_dictionary(os.path.join(folder, "stimuli.json"))
        self.stim_status.setText("Wrote stimuli.tsv + stimuli.json.")

    def _rename_canonical(self) -> None:
        folder = self.folder.text()
        try:
            plan = canonical_rename_plan(self._read_records())
        except OSError as exc:
            self.stim_status.setText(f"Could not read the folder: {exc}")
            return
        if not plan:
            self.stim_status.setText("Nothing to rename (already canonical).")
            return
        if not self._confirm("Rename files?", rename_question(plan), rename_preview(plan)):
            self.stim_status.setText("Nothing renamed.")
            return
        result = apply_rename_plan(folder, plan)
        if result.applied and os.path.exists(os.path.join(folder, "stimuli.tsv")):
            self._write_manifest(renamed=result.applied)   # rows follow their files
        self._inspect_stimuli()
        self.clip_check.forget()                             # the file names changed
        self._plan_for = self._tone_for = None
        self.stim_status.setText(result.summary())

    def _import_database(self, _checked: bool = False, *, use: bool = False) -> None:
        """Copy a downloaded database into a folder of Emognition names, then open that folder.

        With *use* (the setup window's own Import database... button) the new
        folder also becomes the sessions' Stimulus folder.
        """
        from .import_dialog import ImportDialog

        dialog = ImportDialog(self, start=self.folder.text())
        if dialog.exec() == ImportDialog.DialogCode.Accepted and dialog.imported:
            self.folder.setText(dialog.imported)
            self._on_folder_changed()
            self.tabs.setCurrentIndex(0)
            self._inspect_stimuli()
            aside = ""
            if dialog.set_aside:
                n = len(dialog.set_aside)
                aside = (f"{n} separate sound file{'s' if n != 1 else ''} didn't line up with "
                         f"{'their videos' if n != 1 else 'its video'} and {'were' if n != 1 else 'was'} "
                         "moved to set_aside/: those stimuli play the video's own sound (see README.md). ")
            if use:
                self._use_for_sessions()
                used = "Sessions will use it. "
            else:
                used = "Use for sessions (above) makes it the Stimulus folder. "
            self.stim_status.setText(f"Imported {dialog.copied} files into {dialog.imported}. "
                                     + used + aside + self.stim_status.text())

    def import_for_sessions(self) -> None:
        """Import a database and use the copy for sessions (the setup window's Import database...)."""
        self._import_database(use=True)

    def _confirm(self, title: str, text: str, detail: str = "") -> bool:
        """Ask before doing something to the stimulus folder (default: No)."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        if detail:
            box.setInformativeText(detail)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    # -- Clip check ---------------------------------------------------------

    def _clips_tab(self) -> QWidget:
        self.clip_check = ClipCheckTab(self._volume, folder_source=lambda: self.folder.text(),
                                       before_play=self._free_audio_for_clips)
        outer, self.clips_help = self._with_help(self.clip_check, clips_help())
        return outer

    def _free_audio_for_clips(self) -> None:
        """Before a clip plays: the SPL tone lets go of the audio device."""
        self._stop_tone(wait=True)

    # -- Loudness & trim --------------------------------------------------

    def _loudness_tab(self) -> QWidget:
        self.method = QComboBox()
        for method, text, tip in (
            (NormalizationMethod.RMS, "RMS level (dBFS)", TIPS["method_rms"]),     # the default
            (NormalizationMethod.LUFS, "Perceived loudness (LUFS)", TIPS["method_lufs"]),
            (NormalizationMethod.PEAK, "Peak level (dBFS)", TIPS["method_peak"]),
        ):
            self.method.addItem(text, method)
            self.method.setItemData(self.method.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self.method.setToolTip(TIPS["method"])
        self.method.currentIndexChanged.connect(self._on_method_changed)
        # The three adjustments, each with its tick (all on to begin with): the
        # level, the silence before the speech, the silence after it.
        self.equalise = QCheckBox("Equalise")
        self.equalise.setToolTip(TIPS["equalise"])
        # The two silences are set separately: each has its tick and its own margin,
        # which a longer silence is trimmed to and a shorter one padded to (two
        # sides of one coin: see audio/endpoints.silence_bounds).
        silence_label = QLabel("Set silence")
        silence_label.setToolTip(TIPS["silence"])
        self.silence_before = QCheckBox("before the speech to")
        self.silence_before.setToolTip(TIPS["silence_before"])
        self.pad_before = self._pad_box(TIPS["pad_before"])
        self.silence_after = QCheckBox("after it to")
        self.silence_after.setToolTip(TIPS["silence_after"])
        self.pad_after = self._pad_box(TIPS["pad_after"])
        for box in (self.equalise, self.silence_before, self.silence_after):
            box.setChecked(True)
            box.toggled.connect(self._on_adjustments_changed)
        preview = self._button("Preview", TIPS["preview"])
        preview.clicked.connect(lambda: self._preview_loudness())
        self.apply_btn = self._button("Apply", TIPS["apply"])
        self.apply_btn.clicked.connect(self._apply_loudness)
        self.cancel_apply = self._button("Cancel", TIPS["cancel_apply"], secondary=True)
        self.cancel_apply.clicked.connect(self._cancel_apply)
        self.cancel_apply.hide()
        self.use_calibrated = self._button("Check the calibrated folder", TIPS["use_calibrated"], secondary=True)
        self.use_calibrated.clicked.connect(self._use_calibrated)
        self.use_calibrated.hide()
        self.use_calibrated_sessions = self._button("Use for sessions", TIPS["use_calibrated_sessions"])
        self.use_calibrated_sessions.clicked.connect(self._use_calibrated_for_sessions)
        self.use_calibrated_sessions.hide()
        self.loud_status = _status()
        self.strip = StripChart()
        self.loud_table = _table(["File"])
        self._plan = None

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.strip)
        split.addWidget(self.loud_table)
        split.setSizes([400, 220])
        split.setChildrenCollapsible(False)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(_row(self.equalise, self.method))
        layout.addLayout(_row(silence_label, self.silence_before, self.pad_before, 16,
                              self.silence_after, self.pad_after))
        layout.addLayout(_row(preview, self.apply_btn, self.cancel_apply, 12, self.use_calibrated_sessions,
                              self.use_calibrated))
        layout.addWidget(self.loud_status)
        layout.addWidget(split, 1)
        outer, self.loud_help = self._with_help(content, loudness_help())
        return outer

    def _start_task(self, fn, on_done, on_failed, status: QLabel, message: str,
                    queue: bool = False) -> bool:
        """Run *fn(job)* in the background (one step at a time); False if one is running.

        *status* shows *message*, then how far *fn* has got (it calls
        ``job.report(done, total)``). With *queue*, a refused step's tab is
        refreshed once the running one ends (switching tabs during a long
        analysis then catches up by itself).
        """
        if self._busy is not None:
            if queue:
                self._refresh_after_task = True
            status.setText("Still working on the previous step...")
            return False
        job = Job(fn, self)
        job.progress.connect(lambda done, total: status.setText(f"{message} {done} / {total}"))
        job.done.connect(on_done)
        job.failed.connect(on_failed)
        job.done.connect(self._task_finished)            # after on_done/on_failed (connection order)
        job.failed.connect(self._task_finished)
        self._busy = job
        status.setText(message)
        job.start(self._pool)
        return True

    def _task_finished(self, *_args) -> None:
        if self._busy is not None:
            self._busy.deleteLater()
            self._busy = None
        if self._refresh_after_task:
            self._refresh_after_task = False
            QTimer.singleShot(0, self._refresh_tab)

    def _wait_for_task(self, timeout_ms: int = 60000) -> None:
        """Block until a running step ends (before the window closes)."""
        self._pool.waitForDone(timeout_ms)

    def _on_method_changed(self, _index: int) -> None:
        self._plan_for = None                              # the plan was for the old method
        if self.isVisible() and self.tabs.currentIndex() == 2:
            self._preview_loudness(queue=True)

    def _pad_box(self, tip: str) -> QSpinBox:
        """A margin of silence, in ms: one for each side of the speech."""
        box = QSpinBox()
        box.setRange(0, 1000)
        box.setSingleStep(10)
        box.setSuffix(" ms")
        box.setValue(round(DEFAULT_PAD_S * 1000))
        box.setToolTip(tip)
        box.valueChanged.connect(self._on_adjustments_changed)
        return box

    def _on_adjustments_changed(self, *_args) -> None:
        """An adjustment ticked or unticked, or a new margin: the preview is out of date."""
        self.method.setEnabled(self.equalise.isChecked())
        self.pad_before.setEnabled(self.silence_before.isChecked())
        self.pad_after.setEnabled(self.silence_after.isChecked())
        self._on_method_changed(0)

    def _loudness_key(self) -> tuple:
        """Everything a plan depends on: the folder and the adjustments as they are set now."""
        return (self.folder.text(), self.method.currentData(), self.equalise.isChecked(),
                self.silence_before.isChecked(), self.silence_after.isChecked(),
                self.pad_before.value(), self.pad_after.value())

    def _preview_loudness(self, queue: bool = False) -> None:
        key = self._loudness_key()
        folder, method, equalise, before, after, pad_before_ms, pad_after_ms = key
        out = _calibrated_dir(folder)
        self._start_task(lambda job: (key, plan_batch(folder_sources(folder), out, method=method,
                                                      trim_start=before, trim_end=after,
                                                      normalize=equalise, pad_s=pad_before_ms / 1000.0,
                                                      pad_end_s=pad_after_ms / 1000.0,
                                                      progress=job.report)),
                         self._show_plan, self._loudness_failed, self.loud_status,
                         "Analysing recordings...", queue=queue)

    def _show_plan(self, result) -> None:
        key, plan = result
        if key != self._loudness_key():
            # A box was ticked or a margin changed while this was being worked out: it
            # is a plan for settings that are no longer on screen. Showing it -- and
            # letting Apply write it -- would be wrong; work out the one that is asked for.
            self._plan_for = None
            QTimer.singleShot(0, lambda: self._preview_loudness(queue=True))
            return
        self._plan, self._plan_for, self._written_dir = plan, key, None
        self.use_calibrated.hide()
        self.use_calibrated_sessions.hide()
        if not plan.clips:
            self.strip.set_metrics([])
            _fill(self.loud_table, [])
            _set_help(self.loud_help, loudness_help())
            self.loud_status.setText("No sound files or videos in this folder.")
            return
        metrics = before_after(plan)
        self.strip.set_metrics(metrics, measured=False)
        self._fill_loudness_table(plan, metrics)
        _set_help(self.loud_help, loudness_help(plan))
        gains = [plan.gain_applied_db(c) for c in plan.clips]
        loud = next(m for m in metrics if m.key == "loudness")
        unit = "LU" if loud.unit == "LUFS" else "dB"
        silences = silence_words(plan)
        level = (f"gain {minus(f'{min(gains):+.1f}')} to {minus(f'{max(gains):+.1f}')} dB "
                 f"· {in_sentence(loud.title)} spread "
                 f"{fmt_value(loud.spread_before, unit)} → {fmt_value(loud.spread_after, unit)} {unit}"
                 if plan.normalize else
                 f"levels left as they are ({in_sentence(loud.title)} spread "
                 f"{fmt_value(loud.spread_before, unit)} {unit})")
        if not (plan.trim or plan.normalize):
            closing = "  (every adjustment is unticked: there is nothing to apply)"
        elif plan.is_minor() and not plan.problems:
            closing = "  (already calibrated: nothing here is worth changing)"
        else:
            closing = ""
        short = sum(1 for clip in plan.clips if not_padded_note(plan, clip))
        self.loud_status.setText(
            f"{len(plan.clips)} clips · {silences} · {level}"
            + (f" · {short} with a video not padded (see Note)" if short else "")
            + (f" · {len(plan.problems)} can't be calibrated (see Note)" if plan.problems else "")
            + closing
        )

    def _fill_loudness_table(self, plan, metrics) -> None:
        """The chart's twin: every charted value, before -> after, plus the gain."""
        headers = (["File"] + [_COLUMNS.get(m.key, f"{m.title} ({m.unit})") for m in metrics]
                   + ["Gain (dB)", "Note"])
        tips = ([TIPS["col_file"]] + [TIPS[f"col_{m.key}"] for m in metrics]
                + [TIPS["col_gain"], TIPS["col_note"]])
        _set_headers(self.loud_table, headers, tips)
        rows = []
        for i, clip in enumerate(plan.clips):
            gain = plan.gain_applied_db(clip)
            if clip.problem:
                note = clip.problem
            else:
                limited = f"PEAK-LIMITED, {clip.gain_db - gain:.1f} dB under the target" if clip.will_limit else ""
                note = "; ".join(part for part in (limited, not_padded_note(plan, clip)) if part)
            rows.append(
                [clip.filename]
                + [f"{fmt_value(m.before[i], m.unit)} → {fmt_value(m.after[i], m.unit)}" for m in metrics]
                + [minus(f"{gain:+.1f}"), note])
        _fill(self.loud_table, rows)

    def _apply_loudness(self) -> None:
        if self._plan is None:
            self.loud_status.setText("Press Preview first to see what would change.")
            return
        if self._plan_for != self._loudness_key():
            self.loud_status.setText("The folder or settings changed since the preview: press Preview again.")
            return
        plan = self._plan
        if plan.problems:
            self.loud_status.setText(f"Nothing written: {plan.problems[0]}")
            return
        if not (plan.trim or plan.normalize):
            self.loud_status.setText("Nothing to apply: tick Equalise, or one of the two silences.")
            return

        def work(job):
            n = len(plan.clips)                            # writing, then measuring: one bar
            written = apply_plan(plan, progress=lambda done, total: job.report(done, 2 * total),
                                 should_stop=lambda: job.cancelled)
            measured = measure_written(written, plan.method,
                                       progress=lambda done, total: job.report(n + done, 2 * n))
            return written, measured

        if self._start_task(work, self._show_written, self._loudness_failed,
                            self.loud_status, f"Writing calibrated files to {plan.out_dir}..."):
            self.cancel_apply.show()

    def _cancel_apply(self) -> None:
        """Stop Apply after the clip it is writing (the folder is then incomplete)."""
        if self._busy is not None:
            self._busy.cancel()
            self.loud_status.setText("Stopping after the current clip...")

    def _show_written(self, result) -> None:
        written, measured = result
        plan = self._plan
        metrics = before_after(plan, measured)
        self.strip.set_metrics(metrics, measured=True)
        self._fill_loudness_table(plan, metrics)
        self._written_dir = plan.out_dir
        loud = next(m for m in metrics if m.key == "loudness")
        unit = "LU" if loud.unit == "LUFS" else "dB"
        self.cancel_apply.hide()
        videos = (f" and copied {plan.n_videos} video{'s' if plan.n_videos != 1 else ''}"
                  if plan.n_videos else "")
        self.loud_status.setText(
            f"Wrote {len(written)} files{videos} to {plan.out_dir} · measured again: "
            f"{in_sentence(loud.title)} spread {fmt_value(loud.spread_after, unit)} {unit}. "
            "Use for sessions makes it the Stimulus folder.")
        self.use_calibrated_sessions.show()
        self.use_calibrated.show()

    def _use_calibrated(self) -> None:
        if self._written_dir:
            self.folder.setText(self._written_dir)
            self._on_folder_changed()

    def _use_calibrated_for_sessions(self) -> None:
        """The calibrated copies become the sessions' Stimulus folder (and this window's)."""
        if self._written_dir:
            written = self._written_dir
            self._use_calibrated()
            self._use_for_sessions()
            self.loud_status.setText(f"Sessions will use {written}.")

    def _loudness_failed(self, message: str) -> None:
        # e.g. output folder == input folder, the folder can't be read, Apply stopped
        self.cancel_apply.hide()
        if message.startswith(("Nothing written", "Stopped after")):
            self.loud_status.setText(message)
        else:
            self.loud_status.setText(f"Nothing written: {message}")

    # -- SPL tone ---------------------------------------------------------

    def _tone_tab(self) -> QWidget:
        self.tone_seconds = QDoubleSpinBox()
        self.tone_seconds.setRange(2.0, 300.0)
        self.tone_seconds.setDecimals(0)
        self.tone_seconds.setSuffix(" s")
        self.tone_seconds.setValue(60.0)
        self.tone_seconds.setToolTip(TIPS["seconds"])
        length = QLabel("Length")
        length.setToolTip(TIPS["seconds"])
        play = self._button("Play tone", TIPS["play_tone"])
        play.clicked.connect(self._play_tone)
        stop = self._button("Stop", TIPS["stop"], secondary=True)
        stop.clicked.connect(self._stop_tone)
        self.tone_volume = QLabel(self._volume_text())
        self.tone_volume.setToolTip(TIPS["volume"])
        self.tone_level = QLabel("")
        self.tone_level.setObjectName("toneLevel")
        self.tone_level.setWordWrap(True)
        self.tone_status = _status()

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(_row(length, self.tone_seconds, 12, play, stop))
        layout.addWidget(self.tone_volume)
        layout.addWidget(self.tone_level)
        layout.addWidget(self.tone_status)
        layout.addStretch(1)
        outer, self.tone_help = self._with_help(content, tone_help(None, self._volume))
        outer.setSizes([560, 620])                          # little to show; much to explain
        return outer

    def _volume_text(self) -> str:
        if self._volume <= 0:
            return "Volume 0 (silent): set the Volume in the setup window first."
        return (f"Plays at Volume {self._volume:.2f} ({minus(f'{db(self._volume):+.1f}')} dB), "
                "the session's: set it in the setup window, not here.")

    def _tone_argv(self, rms: float) -> list[str]:
        """The command line that plays the tone: at the session's Volume, as the clips play."""
        return ["--play-tone", "--tone-rms", f"{rms:.5f}",
                "--tone-seconds", f"{self.tone_seconds.value():.0f}",
                "--volume", f"{self._volume:.2f}"]

    def _measure_tone(self, queue: bool = False, then_play: bool = False) -> None:
        folder = self.folder.text()
        done = self._measured_then_play if then_play else self._show_tone_level
        self._start_task(lambda job: (folder, average_rms([s.sound for s in folder_sources(folder)])), done,
                         self._tone_failed, self.tone_status, "Measuring the recordings' level...",
                         queue=queue)

    def _show_tone_level(self, result) -> None:
        folder, rms = result
        self._tone_rms, self._tone_for = rms, folder
        if rms <= 0:
            self.tone_level.setText("No recordings found to match.")
            _set_help(self.tone_help, tone_help(None, self._volume))
            return
        self.tone_level.setText(tone_numbers(rms, self._volume))
        _set_help(self.tone_help, tone_help(rms, self._volume))
        self.tone_status.setText("")

    def _measured_then_play(self, result) -> None:
        self._show_tone_level(result)
        self._start_tone(result[1])

    def _play_tone(self) -> None:
        self._stop_tone()
        if self._tone_for == self.folder.text() and self._tone_rms:
            self._start_tone(self._tone_rms)
        else:
            self._measure_tone(then_play=True)

    def _start_tone(self, rms: float) -> None:
        if rms <= 0:
            self.tone_status.setText("No recordings found to match.")
            return
        self.clip_check.stop_audio()                      # the clip player lets go of the device
        cmd = self_command(self._tone_argv(rms))
        self._tone_proc = QProcess(self)
        self._tone_proc.finished.connect(self._tone_finished)
        self._tone_proc.setProgram(cmd[0])
        self._tone_proc.setArguments(cmd[1:])
        self._tone_proc.start()
        self.tone_status.setText(f"Playing the tone ({minus(f'{db(rms):.1f}')} dBFS RMS at Volume "
                                 f"{self._volume:.2f})... press Stop to end.")

    def _tone_finished(self, code: int, status) -> None:
        """Say how the tone ended (it used to say "stopped" even when it failed)."""
        if status == QProcess.ExitStatus.CrashExit or self._tone_stopping:
            self.tone_status.setText("Tone stopped.")
        elif code == 0:
            self.tone_status.setText("Tone finished.")
        else:
            reason = bytes(self._tone_proc.readAllStandardError()).decode("utf-8", "replace").strip()
            self.tone_status.setText(f"Tone failed (exit {code}). {reason[-200:]}")
        self._tone_stopping = False

    def _tone_failed(self, message: str) -> None:
        self.tone_status.setText(f"Could not measure the recordings: {message}")

    def _stop_tone(self, wait: bool = False) -> None:
        """Stop the tone; with *wait*, until its process has let go of the audio device."""
        if self._tone_proc is not None and self._tone_proc.state() != QProcess.ProcessState.NotRunning:
            self._tone_stopping = True
            self._tone_proc.kill()
            if wait:
                self._tone_proc.waitForFinished(2000)

    # -- Emotions ---------------------------------------------------------

    def _emotions_tab(self) -> QWidget:
        self.emotions = EmotionsTab(keys=self._keys)
        self.emotions.names_changed.connect(self._on_emotion_names_changed)
        self.emotions.keys_changed.connect(self.keys_changed)
        outer, self.emotions_help = self._with_help(self.emotions, emotions_help())
        return outer

    def _count_emotions(self) -> None:
        """How many stimuli of each emotion the folder has, for the Emotions tab."""
        folder = self.folder.text()
        self._emotions_for = folder
        try:
            stimuli = scan_stimuli(folder)
        except OSError:
            self.emotions.set_counts(None)
            return
        counts: dict = {}
        for stim in stimuli:
            counts[stim.emotion] = counts.get(stim.emotion, 0) + 1
        self.emotions.set_counts(counts)

    def _on_emotion_names_changed(self, names: dict) -> None:
        """An emotion was renamed: the Balance chart's rows follow; tell whoever keeps the settings."""
        self._stim_for = None                              # re-inspected (new row names) when next shown
        self.emotion_names_changed.emit(names)

    # -- the shared folder -----------------------------------------------

    def _use_for_sessions(self) -> None:
        """Make this window's folder the one sessions play (the setup window's Stimulus folder)."""
        folder = self.folder.text().strip()
        if not folder or not os.path.isdir(folder):
            return
        self._session_folder = folder
        self._update_use_button()
        self.use_for_sessions.emit(folder)

    def _update_use_button(self) -> None:
        """"Use for sessions" can be clicked when this folder isn't the sessions' already."""
        folder = self.folder.text().strip()
        used = _same_folder(folder, self._session_folder)
        self.use_btn.setText("Used for sessions" if used else "Use for sessions")
        self.use_btn.setEnabled(not used and os.path.isdir(folder))

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose the stimulus folder",
                                                self.folder.text() or os.getcwd())
        if path:
            self.folder.setText(path)
            self._on_folder_changed()

    def _on_folder_edited(self) -> None:
        if self.folder.text() != self._last_folder:
            self._on_folder_changed()

    def _on_folder_changed(self) -> None:
        self._last_folder = self.folder.text()
        self._count_files()
        self._refresh_tab()

    def _count_files(self) -> None:
        folder = self.folder.text()
        try:
            self.folder_info.setText(clip_count(scan_folder(folder)))
        except OSError:
            self.folder_info.setText("folder not found")
        self.apply_btn.setText(f"Apply → {os.path.basename(_calibrated_dir(folder))}")
        self._update_use_button()

    def _refresh_tab(self) -> None:
        """Bring the visible tab up to date with the folder (each tab measures when shown)."""
        if not self.isVisible():
            return
        folder = self.folder.text()
        tab = self.tabs.currentIndex()
        if tab == 0 and self._stim_for != folder:
            self._inspect_stimuli()
        elif tab == 1 and self.clip_check.folder != folder:
            self.clip_check.refresh(folder)
        elif tab == 2 and self._plan_for != self._loudness_key():
            self._preview_loudness(queue=True)
        elif tab == 3 and self._tone_for != folder:
            self._measure_tone(queue=True)
        elif tab == 4 and self._emotions_for != folder:
            self._count_emotions()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._refresh_tab)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop_tone()
        self.clip_check.shutdown()
        self._wait_for_task()
        super().closeEvent(event)


def _saved_settings():
    """The settings last saved by the setup window (the defaults if none can be read)."""
    from ..config import ExperimentSettings
    from .config_window import default_settings_path

    path = default_settings_path()
    if os.path.exists(path):
        try:
            return ExperimentSettings.load(path)
        except (OSError, ValueError, TypeError):
            pass
    return ExperimentSettings()


def _saved_folder_and_volume() -> tuple[str | None, float | None]:
    """The Stimulus folder and Volume last saved by the setup window, if any."""
    from .config_window import default_settings_path

    if not os.path.exists(default_settings_path()):
        return None, None
    settings = _saved_settings()
    folder = resolve_stimulus_dir(settings.audio_dir) if settings.audio_dir else None
    return (folder if folder and os.path.isdir(folder) else None), settings.volume


def _save_setting(**changes) -> None:
    """Change the saved settings (the window run on its own keeps them itself)."""
    from dataclasses import replace

    from .config_window import default_settings_path

    try:
        replace(_saved_settings(), **changes).save(default_settings_path())
    except OSError as exc:
        print(f"Settings not saved: {exc}", file=sys.stderr)


def run_calibration_ui() -> int:
    """Open the Calibration window standalone; returns the Qt exit code."""
    from .config_window import _stimulus_setting

    app = apply_theme(QApplication.instance() or QApplication(sys.argv[:1]))
    folder, volume = _saved_folder_and_volume()
    saved = _saved_settings()
    window = CalibrationWindow(folder=folder, volume=volume, session_folder=folder,
                               emotion_names=saved.emotion_names, keys=saved.keys)
    # No setup window to tell: what is decided here goes straight to the saved settings.
    window.use_for_sessions.connect(lambda chosen: _save_setting(audio_dir=_stimulus_setting(chosen)))
    window.emotion_names_changed.connect(lambda names: _save_setting(emotion_names=dict(names)))
    window.keys_changed.connect(lambda keys: _save_setting(keys=dict(keys)))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run_calibration_ui())
