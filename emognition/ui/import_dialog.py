# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The Import database dialog: a downloaded database, copied with Emognition names.

Pick the download (a folder, or the zip files as they came), choose what to
copy, see what it will be, Import. Everything that decides is in
:mod:`emognition.naming.importer`; this window only asks and shows. Reading the
download and copying run in the background (:mod:`.jobs`), so the window never
freezes; Cancel stops a copy after the file being written.

What the dialog says about a download -- the plan, the licence, the citation --
wraps over several lines, and arrives after the dialog is on screen: it grows to
hold it (:mod:`.fit`).
"""

from __future__ import annotations

import html
import os

from PyQt6.QtCore import QThreadPool
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..naming.importer import (
    Download,
    ImportChoices,
    ImportPlan,
    default_destination,
    identify,
    plan_import,
    run_import,
    scan_download,
    set_aside_in,
)
from .fit import FitsText
from .theme import roomy_drop_downs
from .jobs import Job

_STYLE = """
QWidget { font-size: 13px; }
QLabel#status { color: #5a5a7a; }
QLabel#problem { color: #b3261e; }
QPushButton {
    background: #6c5ce7; color: #ffffff; border: none;
    border-radius: 8px; padding: 7px 14px; font-weight: 700;
}
QPushButton:hover { background: #5a4bd0; }
QPushButton:disabled { background: #b7b1e0; }
QPushButton#secondary { background: #ececf5; color: #3a3a5a; font-weight: 600; }
QPushButton#secondary:hover { background: #dedeee; }
"""

_VOICES = (("speech", "Spoken"), ("song", "Sung"), ("both", "Spoken and sung"))

TIPS = {
    "folder": "The downloaded database, unpacked: its folder (subfolders such as Actor_01 are read too).",
    "zips": "The downloaded zip files, as they came: they are read in place, never unpacked.",
    "voice": "RAVDESS has spoken and sung clips. Emognition's original task used speech.",
    "five": "Leave out calm, disgusted and surprised clips: a set of the original five emotions "
            "(happy, scared, neutral, sad, angry). Unticked: every emotion is copied, and the setup "
            "window ticks the extra ones for you.",
    "video": "Leave out recordings that have no video (e.g. actors whose video zip you didn't "
             "download). Off: they are copied as sound only.",
    "destination": "A new folder for the copies. The download itself is never changed.",
}


def _secondary(text: str, tip: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("secondary")
    button.setToolTip(tip)
    return button


class ImportDialog(FitsText, QDialog):
    """Ask what to import; copy it; :attr:`imported` is the new folder once accepted."""

    def __init__(self, parent: QWidget | None = None, start: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Import a database")
        self.setStyleSheet(_STYLE)
        # (No minimum width of our own: the layout's is the one that keeps the
        # row of choices whole, and Qt only applies it when none is set.)
        self.imported = ""              # the destination, once the copy succeeded
        self.copied = 0                 # how many files were copied
        self.set_aside: list[str] = []  # sound files moved aside: they didn't line up with their videos
        self._start = start
        self._sources: list[str] = []
        self._download: Download | None = None
        self._db = None
        self._plan: ImportPlan | None = None
        self._job: Job | None = None
        self._importing = False         # a copy is running: the choices stay as they are
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._build()
        roomy_drop_downs(self)

    # -- layout ---------------------------------------------------------------------------

    def _build(self) -> None:
        self.source = QLineEdit()
        self.source.setReadOnly(True)
        self.source.setPlaceholderText("Choose the downloaded folder or zip files")
        folder_btn = _secondary("Folder...", TIPS["folder"])
        folder_btn.clicked.connect(self._choose_folder)
        zips_btn = _secondary("Zip files...", TIPS["zips"])
        zips_btn.clicked.connect(self._choose_zips)
        self.found = QLabel("")
        self.found.setObjectName("status")
        self.found.setWordWrap(True)

        self.voice = QComboBox()
        for value, label in _VOICES:
            self.voice.addItem(label, value)
        self.voice.setToolTip(TIPS["voice"])
        self.five = QCheckBox("Only the original five emotions")
        self.five.setChecked(False)
        self.five.setToolTip(TIPS["five"])
        self.with_video = QCheckBox("Only recordings that have video")
        self.with_video.setChecked(True)
        self.with_video.setToolTip(TIPS["video"])
        for signal in (self.voice.currentIndexChanged, self.five.toggled, self.with_video.toggled):
            signal.connect(self._replan)

        self.destination = QLineEdit()
        self.destination.setToolTip(TIPS["destination"])
        self.destination.editingFinished.connect(self._replan)
        dest_btn = _secondary("Browse...", TIPS["destination"])
        dest_btn.clicked.connect(self._choose_destination)

        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.licence = QLabel("")
        self.licence.setWordWrap(True)
        self.licence.setOpenExternalLinks(True)
        self.licence.setObjectName("status")
        self.progress = QProgressBar()
        self.progress.hide()
        self.import_btn = QPushButton("Import")
        self.import_btn.setEnabled(False)
        self.import_btn.clicked.connect(self._start_import)
        self.close_btn = _secondary("Close", "Close without importing (or stop the copy).")
        self.close_btn.clicked.connect(self.reject)

        grid = QGridLayout()
        grid.addWidget(QLabel("Download"), 0, 0)
        grid.addWidget(self.source, 0, 1)
        grid.addLayout(_hbox(folder_btn, zips_btn), 0, 2)
        grid.addWidget(self.found, 1, 1, 1, 2)
        grid.addWidget(QLabel("Copy"), 2, 0)
        grid.addLayout(_hbox(self.voice, self.five, self.with_video, stretch=True), 2, 1, 1, 2)
        grid.addWidget(QLabel("Into"), 3, 0)
        grid.addWidget(self.destination, 3, 1)
        grid.addWidget(dest_btn, 3, 2)
        layout = QVBoxLayout(self)
        layout.addLayout(grid)
        layout.addWidget(self.summary)
        layout.addWidget(self.licence)
        layout.addWidget(self.progress)
        layout.addStretch(1)            # room to spare goes here, not between the rows
        layout.addLayout(_hbox(self.close_btn, self.import_btn, stretch_first=True))

    # -- choosing the download ------------------------------------------------------------

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "The downloaded database", self._start or os.getcwd())
        if folder:
            self.set_sources([folder])

    def _choose_zips(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "The downloaded zip files", self._start or os.getcwd(),
                                                "Zip files (*.zip)")
        if paths:
            self.set_sources(paths)

    def _choose_destination(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Copy into", os.path.dirname(self.destination.text()))
        if folder:
            self.destination.setText(folder)
            self._replan()

    def set_sources(self, sources: list[str]) -> None:
        """Read *sources* (folders and/or zips) in the background, then show what they hold."""
        if self._job is not None:
            return
        self._sources = list(sources)
        self.source.setText("; ".join(sources))
        self.found.setText("Reading the download...")
        self._download, self._db, self._plan = None, None, None
        self.import_btn.setEnabled(False)
        self._run(lambda job: scan_download(sources), self._on_scanned, self._on_scan_failed)

    def _on_scanned(self, download: Download) -> None:
        self._download = download
        self._db = identify(f.name for f in download.files)
        if self._db is None:
            self.found.setText(f"{len(download.files)} sound or video files, but their names aren't from a "
                               "database Emognition can import (RAVDESS, CREMA-D).")
            return
        self.voice.setEnabled(self._db.key == "ravdess")       # only RAVDESS has songs
        if not self.destination.text():
            self.destination.setText(default_destination(self._sources, self._db))
        self._replan()

    def _on_scan_failed(self, message: str) -> None:
        self.found.setText(f"Cannot read the download: {message}")

    # -- what will be copied ---------------------------------------------------------------

    def choices(self) -> ImportChoices:
        return ImportChoices(voice=self.voice.currentData(), original_five_only=self.five.isChecked(),
                             with_video_only=self.with_video.isChecked())

    def _replan(self, *_args) -> None:
        if self._download is None or self._db is None or self._importing:
            return
        self._plan = plan_import(self._download, self._db, self.choices(), self.destination.text().strip())
        self.found.setText(f"{self._db.name}: {self._plan.found} recordings, "
                           f"{len(self._download.files)} files.")
        self.summary.setText(self._plan.summary())
        self.summary.setStyleSheet("")
        db = self._db
        self.licence.setText(
            f"<b>Licence:</b> {html.escape(db.licence)} "
            f"<a href=\"{html.escape(db.url)}\">{html.escape(db.url)}</a><br>"
            f"<b>Cite:</b> {html.escape(db.citation)}")
        self.import_btn.setEnabled(bool(self._plan.recordings) and bool(self._plan.destination))

    # -- copying ----------------------------------------------------------------------------

    def _start_import(self) -> None:
        if self._plan is None or not self._plan.recordings or self._job is not None:
            return
        plan = self._plan
        self._importing = True
        self.import_btn.setEnabled(False)
        self.close_btn.setText("Cancel")
        self.progress.setRange(0, len(plan.copies))
        self.progress.setValue(0)
        self.progress.show()
        self._run(lambda job: run_import(plan, progress=job.report, should_stop=lambda: job.cancelled),
                  self._on_imported, self._on_import_failed, progress=self._on_progress)

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)

    def _on_imported(self, written: list[str]) -> None:
        self.imported, self.copied = self._plan.destination, len(written)
        self.set_aside = set_aside_in(self.imported)
        self.accept()

    def _on_import_failed(self, message: str) -> None:
        self._importing = False
        self.progress.hide()
        self.close_btn.setText("Close")
        self.summary.setText(message)
        self.summary.setStyleSheet("color: #b3261e;")
        self.import_btn.setEnabled(True)

    # -- the background job ------------------------------------------------------------------

    def _run(self, fn, on_done, on_failed, progress=None) -> None:
        job = Job(fn, self)
        job.done.connect(on_done)
        job.failed.connect(on_failed)
        if progress is not None:
            job.progress.connect(progress)
        job.done.connect(self._job_finished)
        job.failed.connect(self._job_finished)
        self._job = job
        job.start(self._pool)

    def _job_finished(self, *_args) -> None:
        if self._job is not None:
            self._job.deleteLater()
            self._job = None

    @property
    def busy(self) -> bool:
        return self._job is not None

    def reject(self) -> None:
        """Close -- or, during a copy, stop it first (the files copied so far stay)."""
        if self._job is not None:
            self._job.cancel()
            self.close_btn.setEnabled(False)
            self._pool.waitForDone(60000)
        super().reject()


def _hbox(*widgets, stretch: bool = False, stretch_first: bool = False) -> QHBoxLayout:
    row = QHBoxLayout()
    if stretch_first:
        row.addStretch(1)
    for widget in widgets:
        if isinstance(widget, QHBoxLayout):
            row.addLayout(widget)
        else:
            row.addWidget(widget)
    if stretch:
        row.addStretch(1)
    return row
