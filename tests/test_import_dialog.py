# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The Import database dialog, and the Calibration window around it (offscreen)."""

from __future__ import annotations

import os
import zipfile

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtCore = pytest.importorskip("PyQt6.QtCore")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from emognition.ui import calibration_window  # noqa: E402
from emognition.ui.config_window import configure_app  # noqa: E402
from emognition.ui.fit import needed_height  # noqa: E402
from emognition.ui.import_dialog import ImportDialog  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return configure_app(QtWidgets.QApplication.instance() or QtWidgets.QApplication([]))


def _wait(app, predicate, timeout_ms=20000):
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.timeout.connect(lambda: predicate() and loop.quit())
    timer.start(20)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


@pytest.fixture
def download(tmp_path):
    folder = tmp_path / "RAVDESS"
    folder.mkdir()
    with zipfile.ZipFile(folder / "Video_Speech_Actor_02.zip", "w") as archive:
        for name in ("01-01-03-01-01-01-02.mp4", "02-01-03-01-01-01-02.mp4", "01-01-02-01-01-01-02.mp4"):
            archive.writestr(f"Actor_02/{name}", name.encode())
    with zipfile.ZipFile(folder / "Audio_Speech_Actors_01-24.zip", "w") as archive:
        for name in ("03-01-03-01-01-01-02.wav", "03-01-02-01-01-01-02.wav"):
            archive.writestr(f"Actor_02/{name}", name.encode())
    return folder


def test_the_dialog_reads_a_download_shows_the_plan_and_imports_it(app, download, tmp_path):
    dialog = ImportDialog()
    dialog.set_sources([str(download)])
    assert _wait(app, lambda: not dialog.busy and dialog._plan is not None)
    assert dialog.found.text() == "RAVDESS: 2 recordings, 5 files."
    # Every emotion is copied unless the original five alone are asked for.
    assert not dialog.five.isChecked()
    assert dialog.summary.text().startswith("2 recordings (2 with video): 4 files")
    assert "CC BY-NC-SA 4.0" in dialog.licence.text() and dialog.import_btn.isEnabled()
    assert dialog.destination.text() == str(download) + "_emognition"

    dialog.five.setChecked(True)                      # the choices re-plan at once
    assert dialog.summary.text().startswith("1 recording (1 with video): 2 files")
    assert "not one of the original five emotions" in dialog.summary.text()
    dialog.destination.setText(str(tmp_path / "copy"))
    dialog._replan()
    dialog._start_import()
    assert _wait(app, lambda: dialog.result() == ImportDialog.DialogCode.Accepted)
    assert dialog.imported == str(tmp_path / "copy") and dialog.copied == 2
    assert sorted(os.listdir(tmp_path / "copy")) == [
        "README.md", "dataset_description.json",
        "speaker-02_emotion-happy_sex-f_intensity-normal_sentence-1_take-1.mp4",
        "speaker-02_emotion-happy_sex-f_intensity-normal_sentence-1_take-1.wav",
        "stimuli.json", "stimuli.tsv"]


def test_the_dialog_grows_to_hold_what_it_says_about_a_download(app, download):
    """Its plan, licence and citation wrap over several lines and arrive after it opened.

    It used to keep its height, and Qt then squeezed every row into it: fields,
    buttons and text on top of each other.
    """
    dialog = ImportDialog()
    dialog.show()
    dialog.resize(dialog.width(), dialog.minimumHeight())     # as small as it may be while empty:
    app.processEvents()                                       # what its fields then get is their due
    empty = dialog.height()
    controls = (dialog.source, dialog.voice, dialog.destination, dialog.import_btn)
    due = [w.height() for w in controls]
    dialog.set_sources([str(download)])
    assert _wait(app, lambda: not dialog.busy and dialog._plan is not None)
    for _ in range(5):
        app.processEvents()
    assert dialog.height() > empty and dialog.height() >= needed_height(dialog)
    for label in (dialog.found, dialog.summary, dialog.licence):
        assert label.height() >= label.heightForWidth(label.width())          # every line of it
    assert [w.height() for w in controls] == due                               # nothing gave way for the text
    rows = [dialog.source, dialog.found, dialog.voice, dialog.destination, dialog.summary, dialog.licence,
            dialog.import_btn]
    tops = [w.mapTo(dialog, w.rect().topLeft()).y() for w in rows]
    bottoms = [top + w.height() for top, w in zip(tops, rows)]
    assert all(bottom <= top for bottom, top in zip(bottoms, tops[1:]))        # one under the other
    assert bottoms[-1] <= dialog.height()
    # The row of choices is whole: the dialog can't be made too narrow for it.
    assert dialog.minimumWidth() >= dialog.layout().minimumSize().width()
    assert dialog.with_video.width() >= dialog.with_video.sizeHint().width()
    dialog.close()


def test_names_from_no_known_database_are_said_so(app, tmp_path):
    (tmp_path / "speaker-01_emotion-sad_sex-f.wav").write_bytes(b"")
    dialog = ImportDialog()
    dialog.set_sources([str(tmp_path)])
    assert _wait(app, lambda: not dialog.busy and "aren't from a database" in dialog.found.text())
    assert not dialog.import_btn.isEnabled()


def test_the_calibration_window_spots_database_names_and_offers_the_import(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("01-01-03-01-01-01-02.mp4", "03-01-03-01-01-01-02.wav"):
        (tmp_path / name).write_bytes(b"")
    window = calibration_window.CalibrationWindow(folder=str(tmp_path), volume=0.5)
    try:
        window._inspect_stimuli()
        assert "These look like RAVDESS files: Import database..." in window.stim_status.text()

        class _Accepting:                                 # stands in for the dialog
            DialogCode = ImportDialog.DialogCode

            def __init__(self, *_args, **_kwargs):
                self.imported, self.copied = str(tmp_path / "copy"), 2
                self.set_aside = ["speaker-02_emotion-sad_sex-f.wav"]

            def exec(self):
                os.makedirs(self.imported, exist_ok=True)
                for ext in (".mp4", ".wav"):
                    open(os.path.join(self.imported, "speaker-02_emotion-happy_sex-f" + ext), "w").close()
                return ImportDialog.DialogCode.Accepted

        monkeypatch.setattr("emognition.ui.import_dialog.ImportDialog", _Accepting)
        window._import_database()
        assert window.folder.text() == str(tmp_path / "copy")
        assert window.stim_status.text().startswith("Imported 2 files into")
        assert "1 separate sound file didn't line up with its video" in window.stim_status.text()
        assert window.stim_table.rowCount() == 1
    finally:
        window.clip_check.shutdown()
        window._wait_for_task()
        window.deleteLater()
