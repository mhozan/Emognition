# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The eight emotions in the experimenter's windows, under Qt's offscreen platform.

The setup window ticks calm, disgusted and surprised for a folder that has them,
shows the experimenter's own names, and has the faces' layout; Calibration has
the Emotions tab (renaming) and "Use for sessions" (a calibrated or imported
folder becomes the Stimulus folder), which reach the setup window by signal.
"""

import os
import shutil
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtCore = pytest.importorskip("PyQt6.QtCore")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from emognition.config import ExperimentSettings  # noqa: E402
from emognition.core import Emotion, emotion_names  # noqa: E402
from emognition.ui import calibration_window  # noqa: E402
from emognition.ui.assets import audio_dir  # noqa: E402
from emognition.ui.config_window import ConfigWindow, configure_app  # noqa: E402
from emognition.ui.emotions_tab import caption_problem, file_words  # noqa: E402
from emognition.ui.import_dialog import ImportDialog  # noqa: E402
from emognition.ui.monitor_window import MonitorWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return configure_app(QtWidgets.QApplication.instance() or QtWidgets.QApplication([]))


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))          # ~/.emognition lives in tmp
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    w = ConfigWindow(settings_path=str(tmp_path / "settings.json"))
    yield w
    w.hide()
    w.deleteLater()


@pytest.fixture
def calib(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    w = calibration_window.CalibrationWindow(volume=0.6)
    yield w
    w.clip_check.shutdown()
    w._wait_for_task()
    w.deleteLater()


def _wait(app, predicate, timeout_ms=20000):
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.timeout.connect(lambda: predicate() and loop.quit())
    timer.start(20)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


def _folder(path, *names):
    path.mkdir(parents=True, exist_ok=True)
    for name in names:
        (path / name).write_bytes(b"")
    return path


def _ticked(window) -> list[str]:
    return [tag for tag, box in window.emotion_boxes.items() if box.isChecked()]


FIVE = ["hap", "sca", "neu", "sad", "ang"]


# -- the setup window: which emotions ------------------------------------------------------

def test_the_three_newer_emotions_are_ticked_for_a_folder_that_has_them(window, tmp_path):
    assert list(window.emotion_boxes) == [*FIVE, "cal", "dis", "sur"]
    assert _ticked(window) == FIVE                              # the bundled clips: the original five
    eight = _folder(tmp_path / "eight", "speaker-01_emotion-calm_sex-f.wav",
                    "speaker-01_emotion-surprised_sex-m.wav", "speaker-01_emotion-sad_sex-f.wav")
    window._use_folder(str(eight))
    assert _ticked(window) == [*FIVE, "cal", "sur"]             # what the folder has; disgusted it hasn't
    assert window.settings_from_form().emotions == [*FIVE, "cal", "sur"]
    assert "--emotions" in window.settings_from_form().to_argv()

    window.emotion_boxes["cal"].setChecked(False)               # the experimenter's own choice...
    assert window.stimulus_count.text() == "3 stimuli, sound only · 1 won't be played (emotion unticked)"
    window._on_stimulus_dir_changed()                           # ...stands while the folder is the same
    assert _ticked(window) == [*FIVE, "sur"]
    window.emotion_boxes["hap"].setChecked(False)
    window._use_folder(audio_dir())                             # another folder, without them
    assert _ticked(window) == ["sca", "neu", "sad", "ang"]      # the original five as they were left


def test_saved_emotions_are_kept_as_saved_when_the_window_opens(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    eight = _folder(tmp_path / "eight", "speaker-01_emotion-calm_sex-f.wav", "speaker-01_emotion-sad_sex-f.wav")
    path = ExperimentSettings(audio_dir=str(eight), emotions=["hap", "sad"]).save(str(tmp_path / "settings.json"))
    window = ConfigWindow(settings_path=path)
    try:
        assert _ticked(window) == ["hap", "sad"]                # not re-ticked: it was unticked on purpose
        window._reset_settings = None                           # (not used below)
    finally:
        window.deleteLater()


def test_reset_goes_back_to_the_folders_emotions_and_keeps_the_names(window, tmp_path, monkeypatch):
    eight = _folder(tmp_path / "eight", "speaker-01_emotion-calm_sex-f.wav", "speaker-01_emotion-sad_sex-f.wav")
    window._use_folder(str(eight))
    window._on_emotion_names_changed({"scared": "Fearful"})
    for tag in ("cal", "hap"):
        window.emotion_boxes[tag].setChecked(False)
    window.faces.setCurrentIndex(window.faces.findData("column"))
    monkeypatch.setattr(window, "_choose", lambda *a, **k: "Reset")
    window._reset_settings()
    assert _ticked(window) == [*FIVE, "cal"]
    s = window.settings_from_form()
    assert s.layout == "ring" and s.emotion_names == {"scared": "Fearful"}
    assert window.emotion_boxes["sca"].text() == "Fearful"


# -- the setup window: names and layout ------------------------------------------------------

def test_the_experimenters_names_show_on_the_boxes_and_go_to_the_session(window, tmp_path):
    assert window.emotion_boxes["sca"].text() == "Scared"
    window.apply_settings(ExperimentSettings(emotion_names={"scared": "Fearful"}))
    assert window.emotion_boxes["sca"].text() == "Fearful" and Emotion.SCARED.label == "Fearful"
    assert "--emotion-name=scared=Fearful" in window.settings_from_form().to_argv()

    window._on_emotion_names_changed({"scared": "Fearful", "angry": "Mad"})      # from Calibration > Emotions
    assert window.emotion_boxes["ang"].text() == "Mad"
    assert ExperimentSettings.load(str(tmp_path / "settings.json")).emotion_names == {
        "scared": "Fearful", "angry": "Mad"}                    # saved at once
    window._on_emotion_names_changed({})
    assert window.emotion_boxes["sca"].text() == "Scared" and window.settings_from_form().emotion_names == {}


def test_saved_names_that_no_longer_pass_fall_back_to_the_built_in_ones(window):
    window.apply_settings(ExperimentSettings(emotion_names={"scared": "Sad"}))   # a hand-edited settings file
    assert window.emotion_boxes["sca"].text() == "Scared" and window.settings_from_form().emotion_names == {}


def test_the_faces_layout_is_a_setting_recorded_with_the_session(window):
    assert window.faces.currentData() == "ring" and window.settings_from_form().layout == "ring"
    window.faces.setCurrentIndex(window.faces.findData("column"))
    s = window.settings_from_form()
    assert s.layout == "column" and s.to_argv()[s.to_argv().index("--layout") + 1] == "column"
    window.faces.setCurrentIndex(0)
    window.apply_settings(s)
    assert window.faces.currentData() == "column"


def test_key_numbers_are_off_unless_ticked_for_either_layout(window, monkeypatch):
    assert not window.key_numbers.isChecked() and not window.settings_from_form().key_numbers   # the default
    for layout in ("ring", "column"):
        window.faces.setCurrentIndex(window.faces.findData(layout))
        s = window.settings_from_form()
        assert (s.layout, s.key_numbers) == (layout, False) and "--no-key-numbers" in s.to_argv()
    window.key_numbers.setChecked(True)
    shown = window.settings_from_form()
    assert shown.key_numbers and "--no-key-numbers" not in shown.to_argv()
    window.key_numbers.setChecked(False)
    window.apply_settings(shown)
    assert window.key_numbers.isChecked()                           # remembered
    monkeypatch.setattr(window, "_choose", lambda *a, **k: "Reset")
    window._reset_settings()
    assert not window.key_numbers.isChecked()                       # a default like the others


# -- the setup window and Calibration --------------------------------------------------------

def test_import_database_opens_calibration_on_its_dialog_and_uses_the_copy(app, window, tmp_path, monkeypatch):
    copy = _folder(tmp_path / "copy")
    asked = []

    class _Accepting:                                 # stands in for the import dialog
        DialogCode = ImportDialog.DialogCode

        def __init__(self, *_args, **_kwargs):
            self.imported, self.copied, self.set_aside = str(copy), 4, []
            asked.append(self)

        def exec(self):
            for name in ("speaker-02_emotion-calm_sex-f.mp4", "speaker-02_emotion-calm_sex-f.wav",
                         "speaker-02_emotion-happy_sex-f.mp4", "speaker-02_emotion-happy_sex-f.wav"):
                (copy / name).write_bytes(b"")
            return ImportDialog.DialogCode.Accepted

    monkeypatch.setattr("emognition.ui.import_dialog.ImportDialog", _Accepting)
    window.show()
    window._import_database()
    assert window._calib is not None and not window.isVisible()         # Calibration took over...
    assert _wait(app, lambda: bool(asked) and window.audio_dir.text() == str(copy), 5000)   # ...straight to the dialog
    calib = window._calib
    try:
        assert calib.folder.text() == str(copy) and calib.use_btn.text() == "Used for sessions"
        assert "Sessions will use it." in calib.stim_status.text()
        assert window.stimulus_count.text().startswith("2 stimuli, all with video")
        assert _ticked(window) == [*FIVE, "cal"]                        # the copy has calm clips
        assert window.settings_from_form().audio_dir == str(copy)
    finally:
        calib.clip_check.shutdown()
        calib._wait_for_task()
        calib.close()
    assert _wait(app, lambda: window._calib is None and window.isVisible(), 5000)


def test_calibration_is_told_the_session_folder_and_the_names(app, window, tmp_path):
    window._on_emotion_names_changed({"scared": "Fearful"})
    window.show()
    window._open_calibration()
    calib = window._calib
    try:
        assert calib.use_btn.text() == "Used for sessions" and not calib.use_btn.isEnabled()
        assert calib.emotions.fields[Emotion.SCARED].text() == "Fearful"
        other = _folder(tmp_path / "other", "01_hap_f.wav")
        calib.folder.setText(str(other))
        calib._on_folder_changed()
        assert calib.use_btn.text() == "Use for sessions" and calib.use_btn.isEnabled()
        calib.use_btn.click()
        assert window.audio_dir.text() == str(other) and "Stimulus folder" in window.status.text()
        assert calib.use_btn.text() == "Used for sessions" and not calib.use_btn.isEnabled()
        calib.emotions.fields[Emotion.ANGRY].setText("Mad")             # renamed over there...
        calib.emotions._on_edited()
        assert window.emotion_boxes["ang"].text() == "Mad"              # ...shown here
    finally:
        calib.clip_check.shutdown()
        calib._wait_for_task()
        calib.close()
    assert _wait(app, lambda: window._calib is None, 5000)


# -- Calibration: Use for sessions ------------------------------------------------------------

def test_use_for_sessions_is_offered_for_any_other_folder_with_one(app, calib, tmp_path):
    chosen = []
    calib.use_for_sessions.connect(chosen.append)
    assert calib.use_btn.text() == "Used for sessions" and not calib.use_btn.isEnabled()   # where it started
    calib.folder.setText(str(tmp_path / "gone"))
    calib._on_folder_changed()
    assert calib.use_btn.text() == "Use for sessions" and not calib.use_btn.isEnabled()    # no such folder
    calib._use_for_sessions()
    assert chosen == []
    calib.folder.setText(str(_folder(tmp_path / "set", "01_hap_f.wav")))
    calib._on_folder_changed()
    assert calib.use_btn.isEnabled()
    calib.use_btn.click()
    assert chosen == [str(tmp_path / "set")] and not calib.use_btn.isEnabled()


def test_calibrated_copies_can_be_used_for_sessions_in_one_click(app, calib, tmp_path):
    src = _folder(tmp_path / "in")
    for name in sorted(n for n in os.listdir(audio_dir()) if n.endswith(".wav"))[:2]:
        shutil.copy(os.path.join(audio_dir(), name), src / name)
    chosen = []
    calib.use_for_sessions.connect(chosen.append)
    calib.folder.setText(str(src))
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib.loud_table.rowCount() == 2)
    assert calib.use_calibrated_sessions.isHidden()                      # nothing written yet
    calib._apply_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Wrote 2 files"))
    assert "Use for sessions makes it the Stimulus folder." in calib.loud_status.text()
    assert not calib.use_calibrated_sessions.isHidden() and not calib.use_calibrated.isHidden()
    calib.use_calibrated_sessions.click()
    out = str(tmp_path / "in_calibrated")
    assert chosen == [out] and calib.folder.text() == out               # this window moves there too
    assert calib.use_btn.text() == "Used for sessions"
    assert _wait(app, lambda: calib._busy is None)
    calib.folder.setText(str(src))                                       # a new preview: the offer is withdrawn
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib._plan_for == calib._loudness_key()
                 and calib._plan_for[0] == str(src))
    assert calib.use_calibrated_sessions.isHidden()


def test_an_import_inside_calibration_waits_for_use_for_sessions(app, calib, tmp_path, monkeypatch):
    copy = tmp_path / "copy"
    chosen = []
    calib.use_for_sessions.connect(chosen.append)

    class _Accepting:
        DialogCode = ImportDialog.DialogCode

        def __init__(self, *_args, **_kwargs):
            self.imported, self.copied, self.set_aside = str(copy), 1, []

        def exec(self):
            _folder(copy, "speaker-02_emotion-happy_sex-f.wav")
            return ImportDialog.DialogCode.Accepted

    monkeypatch.setattr("emognition.ui.import_dialog.ImportDialog", _Accepting)
    calib._import_database()                                             # its own Import database... button
    assert chosen == [] and calib.use_btn.isEnabled()
    assert "Use for sessions (above) makes it the Stimulus folder." in calib.stim_status.text()
    calib.import_for_sessions()                                          # the setup window's button
    assert chosen == [str(copy)]


# -- Calibration: Emotions ---------------------------------------------------------------------

def test_the_emotions_tab_lists_the_eight_with_their_words_and_counts(app, calib, tmp_path):
    tab = calib.emotions
    assert list(tab.fields) == list(Emotion)
    assert [field.text() for field in tab.fields.values()] == [
        "Happy", "Scared", "Neutral", "Sad", "Angry", "Calm", "Disgusted", "Surprised"]
    assert file_words(Emotion.SCARED) == "scared, SCA (also fear, fearful)"
    assert file_words(Emotion.HAPPY) == "happy, HAP"
    assert all(label.pixmap().isNull() for label in tab.faces.values())         # not drawn until the tab shows
    tab.draw_faces()
    assert all(not label.pixmap().isNull() for label in tab.faces.values())
    calib.folder.setText(str(_folder(tmp_path / "set", "01_hap_f.wav", "02_hap_m.wav", "01_cal_f.wav")))
    calib._count_emotions()
    assert (tab.counts[Emotion.HAPPY].text(), tab.counts[Emotion.CALM].text()) == ("2", "1")
    assert tab.counts[Emotion.SAD].text() == "—"
    assert calib.tabs.tabText(4) == "Emotions && keys"
    assert "Your own names" in calib.emotions_help.toPlainText() and "Keys" in calib.emotions_help.toPlainText()


def test_renaming_an_emotion_is_checked_applied_and_passed_on(app, calib):
    tab, heard = calib.emotions, []
    calib.emotion_names_changed.connect(heard.append)
    assert not tab.reset_btn.isEnabled()                                 # nothing renamed yet
    tab.fields[Emotion.SCARED].setText("  Fearful ")
    tab._on_edited()
    assert heard == [{"scared": "Fearful"}] and emotion_names() == {Emotion.SCARED: "Fearful"}
    assert tab.fields[Emotion.SCARED].text() == "Fearful" and "shown as \"Fearful\"" in tab.status.text()
    assert tab.reset_btn.isEnabled() and calib._stim_for is None         # the Balance rows will follow

    tab.fields[Emotion.ANGRY].setText("fearful")                         # taken (whatever the case)
    tab._on_edited()
    assert "can't both be called" in tab.status.text() and len(heard) == 1
    assert emotion_names() == {Emotion.SCARED: "Fearful"}                # nothing changed
    tab.fields[Emotion.ANGRY].setText("害怕")                             # not in the caption type
    tab._on_edited()
    assert "can't be written under a face" in tab.status.text() and len(heard) == 1

    tab.fields[Emotion.ANGRY].setText("")                                # blank: the built-in name
    tab._on_edited()
    assert tab.fields[Emotion.ANGRY].text() == "Angry" and len(heard) == 1    # no change, no news
    tab.reset_btn.click()
    assert heard[-1] == {} and emotion_names() == {} and tab.fields[Emotion.SCARED].text() == "Scared"
    assert "built-in name again" in tab.status.text() and not tab.reset_btn.isEnabled()


def test_a_caption_problem_is_said_in_the_experimenters_words():
    assert caption_problem("Fearful") == "" and caption_problem("Grossed out") == ""
    assert "has no \"害怕\"" in caption_problem("害怕")
    assert "too long" in caption_problem("W" * 24)                       # 24 wide letters: unreadably small


def test_the_balance_chart_uses_the_experimenters_names(app, calib):
    calib.folder.setText(audio_dir())
    calib.emotions.apply_names({"scared": "Fearful"})
    calib._inspect_stimuli()
    assert [name for name, _counts in calib.balance._rows] == ["Happy", "Fearful", "Neutral", "Sad", "Angry"]


# -- the monitor -----------------------------------------------------------------------------

def test_the_monitor_shows_the_experimenters_names_when_the_session_sends_them(app):
    m = MonitorWindow()
    m.handle_event({"status": "start", "total": 2, "mode": "test", "participant": "P1"})
    m.handle_event({"status": "trial", "index": 1, "total": 2, "emotion": "scared", "emotion_label": "Fearful",
                    "sex": "female", "responded": "angry", "responded_label": "Mad", "correct": False,
                    "rt_ms": 700})
    assert m._lbl_played.text() == "Fearful  (F)" and m._lbl_responded.text().startswith("Mad ")
    m.handle_event({"status": "trial", "index": 2, "total": 2, "emotion": "sad", "sex": "male",
                    "responded": "sad", "correct": True, "rt_ms": 600})       # an older session: no labels
    assert m._lbl_played.text() == "Sad  (M)" and m._lbl_responded.text().startswith("Sad ")


# -- keys: Calibration > Emotions & keys, and the setup window ---------------------------------

K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
# The Control key as Qt names it on the computer running the tests: on a Mac it is
# Qt's Meta (Qt's Control is the Command key there, which the key fields refuse).
CTRL = M.MetaModifier if sys.platform == "darwin" else M.ControlModifier


def test_a_key_is_set_by_pressing_it_checked_and_passed_on(app, calib):
    tab, heard = calib.emotions, []
    calib.keys_changed.connect(heard.append)
    assert set(tab.key_fields) == {*(e.word for e in Emotion), "replay", "next"}
    assert tab.key_fields["angry"].placeholderText() == "its number"
    assert (tab.key_fields["replay"].placeholderText(), tab.key_fields["next"].placeholderText()) == (
        "R", "Space or Enter")
    assert not tab.reset_keys_btn.isEnabled()

    tab.key_fields["angry"].take(K.Key_5, CTRL)                             # the pad's button, say
    assert heard == [{"angry": "ctrl+5"}] and tab.key_fields["angry"].text() == "Ctrl+5"
    assert "Angry answers to Ctrl+5" in tab.status.text() and tab.reset_keys_btn.isEnabled()

    tab.key_fields["sad"].take(K.Key_5, CTRL)                               # taken already
    assert "Angry and Sad can't both have the key Ctrl+5" in tab.status.text()
    assert tab.key_fields["sad"].text() == "" and len(heard) == 1           # nothing changed
    tab.key_fields["sad"].take(K.Key_P, M.NoModifier)                       # the experimenter's own
    assert "pauses" in tab.status.text() and tab.keys() == {"angry": "ctrl+5"}

    tab.key_fields["replay"].take(K.Key_F9, M.NoModifier)
    tab.key_fields["next"].take(K.Key_G, CTRL)
    assert heard[-1] == {"angry": "ctrl+5", "replay": "f9", "next": "ctrl+g"}
    tab.key_fields["angry"].clear_chord()                                   # the small x: its number again
    assert heard[-1] == {"replay": "f9", "next": "ctrl+g"} and "usual key again" in tab.status.text()
    tab.reset_keys_btn.click()
    assert heard[-1] == {} and tab.keys() == {} and not tab.reset_keys_btn.isEnabled()
    assert all(field.text() == "" for field in tab.key_fields.values())


def test_calibration_shows_the_keys_it_is_given_and_ignores_unreadable_ones(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for given, shown in (({"angry": "ctrl+5", "next": "f10"}, {"angry": "Ctrl+5", "next": "F10"}),
                         ({"angry": "ctrl+p"}, {})):                        # a hand-edited settings file
        w = calibration_window.CalibrationWindow(volume=0.6, keys=given)
        try:
            assert {a: f.text() for a, f in w.emotions.key_fields.items() if f.text()} == shown
        finally:
            w.clip_check.shutdown()
            w._wait_for_task()
            w.deleteLater()


def test_the_setup_window_keeps_the_keys_and_sends_them_to_the_session(app, window, tmp_path):
    window.show()
    window._open_calibration()
    calib = window._calib
    try:
        calib.emotions.key_fields["angry"].take(K.Key_5, CTRL)
        calib.emotions.key_fields["replay"].take(K.Key_F9, M.NoModifier)
    finally:
        calib.clip_check.shutdown()
        calib._wait_for_task()
        calib.close()
    assert _wait(app, lambda: window._calib is None, 5000)
    s = window.settings_from_form()
    assert s.keys == {"angry": "ctrl+5", "replay": "f9"}
    assert {"--key=angry=ctrl+5", "--key=replay=f9"} <= set(s.to_argv())
    assert ExperimentSettings.load(str(tmp_path / "settings.json")).keys == s.keys     # saved at once
    window._open_calibration()                                               # ...and shown again next time
    try:
        assert window._calib.emotions.key_fields["angry"].text() == "Ctrl+5"
    finally:
        window._calib.clip_check.shutdown()
        window._calib._wait_for_task()
        window._calib.close()
    assert _wait(app, lambda: window._calib is None, 5000)


def test_proceed_refuses_two_faces_on_one_key_and_names_them(window):
    window._on_keys_changed({"happy": "3"})                                 # fine in itself...
    window._on_proceed()                                                     # ...but Neutral is the third face
    assert window._proc is None
    assert "Happy and Neutral would both have the key 3" in window.status.text()
    for tag in ("sca", "neu"):                                               # with those two unticked
        window.emotion_boxes[tag].setChecked(False)
    assert window.settings_from_form().keys == {"happy": "3"}                # (kept either way)


def test_reset_keeps_the_keys_and_unreadable_saved_keys_fall_back(window, monkeypatch):
    window._on_keys_changed({"angry": "ctrl+5"})
    monkeypatch.setattr(window, "_choose", lambda *a, **k: "Reset")
    window._reset_settings()
    assert window.settings_from_form().keys == {"angry": "ctrl+5"}
    window.apply_settings(ExperimentSettings(keys={"angry": "shift+5"}))     # not a key that works everywhere
    assert window.settings_from_form().keys == {}
