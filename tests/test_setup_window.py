# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Setup + monitor windows under Qt's offscreen platform (nothing is shown).

Covers the window lifecycle that once killed sessions (closing the monitor quit
the app), the background picker, and how the session's output is handled.
"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtCore = pytest.importorskip("PyQt6.QtCore")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from emognition.config import ExperimentSettings  # noqa: E402
from emognition.ui import config_window  # noqa: E402
from emognition.ui.config_window import ConfigWindow, configure_app  # noqa: E402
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


def _run_until(app, steps, timeout_ms=3000):
    """Run the event loop through (delay_ms, action) steps; return the exit code.

    The timers are stopped afterwards: a pending ``app.exit(99)`` would end the
    next test's event loop early (QApplication.exit ends every loop).
    """
    timers = []
    for delay, action in [*steps, (timeout_ms, lambda: app.exit(99))]:
        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(action)
        timer.start(delay)
        timers.append(timer)
    try:
        return app.exec()
    finally:
        for timer in timers:
            timer.stop()


def test_closing_the_monitor_mid_session_keeps_the_app_alive(app, window):
    assert not app.quitOnLastWindowClosed()
    seen = []

    def start_session():
        window._monitor = MonitorWindow()
        window._monitor.show()
        window.hide()                                  # what Proceed does
        QtCore.QTimer.singleShot(100, window._monitor.close)

    code = _run_until(app, [(50, start_session), (500, lambda: (seen.append("alive"), app.exit(7)))])
    assert code == 7 and seen == ["alive"]


def test_closing_calibration_brings_the_setup_window_back(app, window):
    window.show()
    code = _run_until(app, [
        (50, window._open_calibration),
        (200, lambda: window._calib.close()),
        (600, lambda: app.exit(0 if window.isVisible() and window._calib is None else 1)),
    ])
    assert code == 0


def test_the_slideshow_is_a_switch_that_starts_with_the_chosen_picture(window):
    labels = [window.background.itemText(i) for i in range(window.background.count())]
    assert labels[0] == "Calm gradient (default)" and labels[-1] == "None (plain)"
    assert not any("Slideshow" in label for label in labels)        # not hidden in the list any more
    assert not window.slideshow.isChecked() and window.slideshow_options.isHidden()
    window.apply_settings(ExperimentSettings(background="slideshow", background_every=3,
                                             background_shuffle=False))   # how it used to be saved
    assert window.slideshow.isChecked() and not window.slideshow_options.isHidden()
    s = window.settings_from_form()
    assert (s.slideshow, s.background, s.background_every, s.background_shuffle) == (True, "default", 3, False)
    window.background.setCurrentIndex(2)                           # a picture: the show starts there
    s = window.settings_from_form()
    assert s.slideshow_first == window._background_value()
    assert "--background=slideshow" in s.to_argv()
    assert f"--background-first={s.slideshow_first}" in s.to_argv()
    window.slideshow.setChecked(False)
    assert window.slideshow_options.isHidden()
    assert window.settings_from_form().background_spec == window._background_value()


def test_add_picture_imports_and_selects_it(window, tmp_path, monkeypatch):
    from PIL import Image

    photo = tmp_path / "beach day.jpg"
    Image.new("RGB", (3000, 2000), (60, 120, 160)).save(photo)
    monkeypatch.setattr(config_window.QFileDialog, "getOpenFileNames",
                        lambda *a, **k: ([str(photo)], ""))
    window._add_pictures()
    chosen = window._background_value()
    assert chosen.endswith(os.path.join(".emognition", "backgrounds", "beach-day.jpg"))
    assert os.path.isfile(chosen) and "Added 1" in window.status.text()


def test_output_lines_reach_log_and_monitor(window, tmp_path):
    window._monitor = MonitorWindow()
    window._log_fh = open(tmp_path / "log.txt", "w", encoding="utf-8")
    window._handle_lines(['{"status": "waiting"}', "plain text",
                          '{"status": "begun", "total": 12}'])
    window._log_fh.close()
    window._log_fh = None
    assert window._monitor._lbl_trial.text() == "0 / 12"
    assert open(tmp_path / "log.txt", encoding="utf-8").read().splitlines()[1] == "plain text"


class _FakeProc:
    def __init__(self, code, crashed=False):
        self._code, self._crashed = code, crashed

    def exitCode(self):
        return self._code

    def exitStatus(self):
        status = QtCore.QProcess.ExitStatus
        return status.CrashExit if self._crashed else status.NormalExit


@pytest.mark.parametrize("proc, error, expect", [
    (_FakeProc(0), None, "finished."),
    (_FakeProc(3), None, "some reports failed"),
    (_FakeProc(1), None, "FAILED (exit 1)"),
    (_FakeProc(0, crashed=True), None, "CRASHED"),
    (_FakeProc(0), "Could not start the session: no such file", "Could not start"),
])
def test_outcome_messages_are_honest(window, proc, error, expect):
    window._proc, window._launch_error, window._participant = proc, error, "P01"
    window._show_outcome()
    assert expect in window.status.text()


# --- settings and participant-ID hygiene (Phase 3) -----------------------------

def test_default_folders_are_stored_as_defaults_not_absolute_paths(window):
    s = window.settings_from_form()               # first run: fields show bundled/default paths
    assert window.audio_dir.text() and s.audio_dir == "" and s.save_dir == ""
    window.audio_dir.setText("/data/my-clips")
    assert window.settings_from_form().audio_dir == "/data/my-clips"


def test_a_vanished_audio_folder_falls_back_to_the_bundled_clips(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = tmp_path / "settings.json"
    ExperimentSettings(audio_dir=str(tmp_path / "old-install" / "assets" / "audio")).save(str(settings))
    w = ConfigWindow(settings_path=str(settings))
    assert "not found" in w.status.text()
    assert os.path.isdir(w.audio_dir.text())      # re-filled with the bundled folder


def test_the_next_free_id_is_filled_in_and_follows_recorded_sessions(window, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    window.save_dir.setText(str(out))
    window._on_save_dir_changed()
    assert window.participant.text() == "sub-001"
    (out / "sub-001_20261027_101500.csv").write_text("trial\n")
    window._proc, window._launch_error, window._participant = _FakeProc(0), None, "sub-001"
    window._show_outcome()
    assert window.participant.text() == "sub-002"            # recorded: on to the next one
    window.participant.setText("custom-7")
    window._proc = _FakeProc(1)
    window._show_outcome()
    assert window.participant.text() == "custom-7"           # failed: keep it for a retry


@pytest.mark.parametrize("clicked, expect", [
    ("Use sub-002", "sub-002"), ("Reuse sub-001", "sub-001"), ("Edit ID", None), (None, None),
])
def test_an_existing_id_offers_the_next_free_reuse_or_edit(window, tmp_path, clicked, expect):
    out = tmp_path / "reports"
    out.mkdir()
    s = ExperimentSettings(participant="sub-001", save_dir=str(out))
    asked = []
    window._choose = lambda *a: asked.append(a) or clicked
    assert window._resolve_existing_id(s) is s and not asked     # no reports yet: no question
    (out / "sub-001_20261027_101500.csv").write_text("trial\n")
    result = window._resolve_existing_id(s)
    assert (result.participant if result else None) == expect
    assert asked[0][3] == ["Use sub-002", "Reuse sub-001", "Edit ID"]
    if expect == "sub-002":
        assert window.participant.text() == "sub-002"


def test_another_participants_reports_are_not_a_reused_id(window, tmp_path):
    out = tmp_path / "reports"
    out.mkdir()
    (out / "P09_retest_20261027_101500.csv").write_text("trial\n")   # "P09_..." but not P09
    s = ExperimentSettings(participant="P09", save_dir=str(out))
    assert window._resolve_existing_id(s) is s


def _unfinished_log(folder, participant="P10"):
    from datetime import datetime

    from emognition.core import Emotion, Response, Sex, Stimulus
    from emognition.io.autosave import PARTIAL_SUFFIX, SessionLog

    path = str(folder / f"{participant}_20261027_101500{PARTIAL_SUFFIX}")
    log = SessionLog(path, {"participant": participant, "started_at": datetime(2026, 10, 27, 10, 15),
                            "trial_order": ["/c/a_hap_f.wav", "/c/b_sad_m.wav"]})
    log.append(Response(Stimulus("/c/a_hap_f.wav", Emotion.HAPPY, Sex.FEMALE), Emotion.HAPPY, 1.2, 0.3))
    log.close()
    return path


@pytest.mark.parametrize("clicked, expect", [("Resume", "log"), ("Start new", ""), (None, None)])
def test_an_unfinished_session_is_offered_for_resume(window, tmp_path, clicked, expect):
    out = tmp_path / "reports"
    out.mkdir()
    s = ExperimentSettings(participant="P10", save_dir=str(out))
    asked = []
    window._choose = lambda *a: asked.append(a) or clicked
    assert window._ask_resume(s) == "" and not asked               # nothing unfinished: no question
    log = _unfinished_log(out)
    assert window._ask_resume(s) == (log if expect == "log" else expect)
    assert "1 of 2 trials" in asked[0][1]


def test_resuming_launches_with_the_log_and_only_the_display(window, tmp_path, monkeypatch):
    out = tmp_path / "reports"
    out.mkdir()
    log = _unfinished_log(out)
    launched = []

    class _NoStart(QtCore.QProcess):              # record the command instead of running it
        def start(self, *args):
            launched.append(list(self.arguments()))

    monkeypatch.setattr(config_window, "QProcess", _NoStart)
    monkeypatch.setattr(window, "_should_open_monitor", lambda: False)
    window._choose = lambda *a: "Resume"
    window.participant.setText("P10")
    window.save_dir.setText(str(out))
    window._on_proceed()
    window._log_fh.close()
    (args,) = launched
    assert f"--resume={log}" in args
    assert not any(a.startswith(("--participant", "--mode", "--emotions")) for a in args)


# --- calibration (more in test_calibration_window.py) -------------------------

def test_audio_package_no_longer_loads_scipy_at_import():
    import subprocess
    import sys

    code = "import sys, emognition.audio; print('scipy' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert out.stdout.strip() == "False", out.stderr


# --- monitor events (Phase 4) ---------------------------------------------------

def test_monitor_tracks_trials_badges_and_final_accuracy(app):
    m = MonitorWindow()
    m.handle_event({"status": "start", "total": 3, "mode": "active", "participant": "P1"})
    m.handle_event({"status": "trial", "index": 1, "total": 3, "emotion": "happy", "sex": "female",
                    "responded": "happy", "correct": True, "rt_ms": 640})
    m.handle_event({"status": "trial", "index": 2, "total": 3, "emotion": "sad", "sex": "male",
                    "responded": "angry", "correct": False, "rt_ms": 900})
    assert m._lbl_trial.text() == "2 / 3" and m._lbl_rt.text() == "900 ms"
    assert "1 / 2" in m._lbl_accuracy.text() and m._lbl_responded.objectName() == "wrong_badge"
    m.handle_event({"status": "trial", "index": 3, "total": 3, "responded": None, "correct": None})
    assert m._lbl_responded.objectName() == "neutral_badge" and m._lbl_responded.text() == "(answer shown)"
    m.handle_event({"status": "done", "n_correct": 1, "n_trials": 3, "n_answered": 2, "aborted": True})
    assert "1 / 2" in m._lbl_accuracy.text() and "aborted" in m._lbl_trial.text()


def test_monitor_carries_counts_across_a_resume(app):
    m = MonitorWindow()
    m.handle_event({"status": "start", "total": 20, "mode": "test", "participant": "P1",
                    "done": 7, "n_correct": 5, "n_answered": 7})
    assert m._lbl_trial.text() == "7 / 20" and "5 / 7" in m._lbl_accuracy.text()
    m.handle_event({"status": "begun", "total": 20, "done": 7})
    assert m._lbl_trial.text() == "7 / 20"
    m.handle_event({"status": "trial", "index": 8, "total": 20, "emotion": "happy", "sex": "female",
                    "responded": "happy", "correct": True, "rt_ms": 500})
    assert m._lbl_trial.text() == "8 / 20" and "6 / 8" in m._lbl_accuracy.text()


def test_modes_are_named_for_what_they_do_and_offer_only_their_options(window):
    """Practice's own option stays in its place and is greyed out in the other modes (hidden, it
    pushed the boxes under it up and down as the mode changed)."""
    items = [window.mode.itemText(i) for i in range(window.mode.count())]
    assert items == ["Familiarization (answer shown)", "Practice (with feedback)", "Test (no feedback)"]
    assert window._mode_value() == "test" and not window.retry.isEnabled()   # the default
    window._select_mode("passive")
    assert not window.retry.isEnabled() and window.proceed_btn.text() == "Start Familiarization"
    window._select_mode("active")
    assert window.retry.isEnabled() and window.proceed_btn.text() == "Start Practice"
    window.retry.setChecked(True)
    s = window.settings_from_form()
    assert s.mode == "active" and s.retry_until_correct
    window.apply_settings(ExperimentSettings(mode="test", retry_until_correct=False))
    assert not window.retry.isChecked() and not window.retry.isEnabled() and not window.retry.isHidden()
    assert not hasattr(window, "practice")                    # no practice trials any more


def test_replays_are_allowed_five_a_trial_unless_changed(window):
    assert window.allow_replays.isChecked() and not window.replay_limit_row.isHidden()   # on by default
    assert window.max_replays.limit == 5 and window.settings_from_form().max_replays == 5
    for tag in ("sca", "neu", "ang"):                        # happy vs sad: the limit is its own number,
        window.emotion_boxes[tag].setChecked(False)          # whatever emotions are ticked
    assert window.max_replays.limit == 5
    window.max_replays.setValue(2)
    window.allow_replays.setChecked(False)                   # off: the limit goes out of sight...
    assert window.replay_limit_row.isHidden() and not window.settings_from_form().allow_replays
    window.allow_replays.setChecked(True)                    # ...and is the same number when it comes back
    assert not window.replay_limit_row.isHidden() and window.settings_from_form().max_replays == 2
    window.max_replays.setValue(window.max_replays.NO_LIMIT)
    assert window.max_replays.text() == "no limit" and window.settings_from_form().max_replays == 0


def test_resume_button_lists_unfinished_sessions(window, tmp_path, monkeypatch):
    out = tmp_path / "reports"
    out.mkdir()
    window.save_dir.setText(str(out))
    window._on_save_dir_changed()
    assert not window.resume_btn.isEnabled()
    log = _unfinished_log(out, participant="sub-007")
    window._on_save_dir_changed()
    assert window.resume_btn.isEnabled() and window.resume_btn.text() == "Resume... (1)"
    offered, launched = [], []
    monkeypatch.setattr(config_window.QInputDialog, "getItem",
                        lambda *a: offered.append(a[3]) or (a[3][0], True))
    monkeypatch.setattr(window, "_launch", lambda settings, resume="": launched.append((settings, resume)))
    window._resume_dialog()
    assert "sub-007" in offered[0][0] and "1 of 2 trials" in offered[0][0]
    (settings, resume), = launched
    assert resume == log and settings.participant == "sub-007"


def test_pacing_controls_round_trip_and_read_off_at_zero(window):
    assert window.stars_every.text() == "off" and window.break_every.text() == "off"
    assert window.max_run.text() == "off"
    window.apply_settings(ExperimentSettings(next_button=True, stars_every=5, break_every=10,
                                             max_run=2))
    s = window.settings_from_form()
    assert (s.next_button, s.stars_every, s.break_every, s.max_run) == (True, 5, 10, 2)


# --- defaults, remembered settings, New ID, Clear and Reset -----------------------

def test_a_first_run_starts_from_the_defaults(window):
    s = window.settings_from_form()
    assert s.mode == "test" and sorted(s.emotions) == sorted(ExperimentSettings().emotions)
    assert s.shuffle and s.fullscreen
    assert not (s.amp_visualizer or s.slideshow)
    assert (s.allow_replays, s.max_replays, s.caption, s.key_numbers) == (True, 5, "english", False)
    assert s.experimenter == "MH" and s.background == "default" and s.volume == 1.0
    assert s.modality == "auto"
    assert [window.present.itemText(i) for i in range(window.present.count())] == [
        "Audio only", "Video only", "Audiovisual (default)"]


def test_settings_are_remembered_when_the_window_closes(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    path = str(tmp_path / "settings.json")
    first = ConfigWindow(settings_path=path)
    first.shuffle.setChecked(False)
    first._select_mode("active")
    first.close()                                  # no session was started: saved anyway
    second = ConfigWindow(settings_path=path)
    assert not second.shuffle.isChecked() and second._mode_value() == "active"
    second.deleteLater()


def test_new_id_is_clickable_only_when_it_would_change_the_field(window, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "sub-001_20261027_101500.csv").write_text("trial\n")
    window.save_dir.setText(str(out))
    window._on_save_dir_changed()
    assert window.participant.text() == "sub-002" and not window.new_id_btn.isEnabled()
    assert "already the next free ID" in window.new_id_btn.toolTip()
    window.participant.setText("typed-by-hand")
    assert window.new_id_btn.isEnabled()
    window.new_id_btn.click()
    assert window.participant.text() == "sub-002" and "sub-002" in window.status.text()
    assert not window.new_id_btn.isEnabled()


def test_clear_puts_unfinished_sessions_away_without_deleting_them(window, tmp_path, monkeypatch):
    out = tmp_path / "reports"
    out.mkdir()
    log = _unfinished_log(out, participant="sub-004")
    window.save_dir.setText(str(out))
    window._on_save_dir_changed()
    assert window.clear_btn.isEnabled()
    monkeypatch.setattr(config_window.QInputDialog, "getItem", lambda *a: (a[3][0], True))
    asked = []
    window._choose = lambda *a: asked.append(a) or "Clear"
    window._clear_dialog()
    assert "cleared" in asked[0][2] and not os.path.exists(log)
    assert os.path.exists(out / "cleared" / os.path.basename(log))          # moved, not deleted
    assert not window.resume_btn.isEnabled() and not window.clear_btn.isEnabled()
    window._on_save_dir_changed()
    assert window.participant.text() == "sub-005"          # a cleared session's ID stays used


def test_reset_restores_the_defaults_but_keeps_folders_experimenter_and_volume(window, tmp_path):
    window.apply_settings(ExperimentSettings(mode="active", shuffle=False, allow_replays=False, max_replays=9,
                                             fullscreen=False, caption="spanish", slideshow=True,
                                             key_numbers=True))
    window.experimenter.setText("Dr. K")
    window.audio_dir.setText(str(tmp_path))
    window.volume.setValue(0.55)
    window._choose = lambda *a: "Reset"
    window._reset_settings()
    s = window.settings_from_form()
    assert (s.mode, s.shuffle, s.allow_replays, s.max_replays, s.fullscreen, s.caption, s.slideshow,
            s.key_numbers) == ("test", True, True, 5, True, "english", False, False)
    # Who runs the sessions is not a session option: it stays, like the folders and the Volume (an
    # SPL calibration depends on it: a reset must not make sessions louder). "MH" is only what a new
    # installation starts with.
    assert (s.experimenter, s.audio_dir, s.volume) == ("Dr. K", str(tmp_path), 0.55)
    window.experimenter.setText("   ")                                    # an emptied field: the original's word
    assert window.settings_from_form().experimenter == "APPstaff"
    assert ExperimentSettings.load(window.settings_path).mode == "test"      # and saved


def test_monitor_shows_a_break(app):
    m = MonitorWindow()
    m.handle_event({"status": "trial", "index": 10, "total": 30, "responded": "sad", "correct": True})
    m.handle_event({"status": "paused", "reason": "break"})
    assert m._lbl_trial.text() == "Break"
    m.handle_event({"status": "resumed"})
    assert m._lbl_trial.text() == "10 / 30"


def test_monitor_shows_retries_on_the_badge(app):
    m = MonitorWindow()
    m.handle_event({"status": "start", "total": 2, "mode": "active", "participant": "P1"})
    m.handle_event({"status": "trial", "index": 1, "total": 2, "emotion": "sad", "sex": "female",
                    "responded": "angry", "correct": False, "rt_ms": 700, "attempts": 3})
    assert m._lbl_responded.text().endswith("(3 tries)")


def test_monitor_shows_a_pause_and_puts_the_counter_back(app):
    m = MonitorWindow()
    m.handle_event({"status": "start", "total": 10, "mode": "test", "participant": "P1"})
    m.handle_event({"status": "trial", "index": 3, "total": 10, "responded": "sad", "correct": True})
    m.handle_event({"status": "paused", "reason": "pause"})
    assert m._lbl_trial.text() == "Paused"
    m.handle_event({"status": "paused", "reason": "quit"})       # still held: counter kept
    assert m._lbl_trial.text() == "Quit?"
    m.handle_event({"status": "resumed"})
    assert m._lbl_trial.text() == "3 / 10"


def test_monitor_shrugs_off_unknown_or_odd_events(app):
    m = MonitorWindow()
    m.handle_event({"status": "something-new"})
    m.handle_event({})
    m.handle_event({"status": "trial", "index": 1, "total": 0})     # used to divide by zero
    assert m._lbl_trial.text() == "1 / 0"


# --- one readable theme, whatever the desktop's (ui/theme.py) -----------------------

def test_theme_overrides_a_dark_desktop_palette(app):
    from PyQt6.QtGui import QColor, QPalette

    from emognition.ui.theme import apply_theme

    dark = QPalette()
    for role in (QPalette.ColorRole.Window, QPalette.ColorRole.Base, QPalette.ColorRole.Button):
        dark.setColor(role, QColor("#202020"))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        dark.setColor(role, QColor("#f0f0f0"))
    app.setPalette(dark)                     # what a dark desktop theme hands Qt
    apply_theme(app)
    p, R, G = app.palette(), QPalette.ColorRole, QPalette.ColorGroup
    assert p.color(R.Base).lightness() > 240 and p.color(R.Window).lightness() > 230
    assert p.color(R.Text).lightness() < 60 and p.color(R.ButtonText).lightness() < 60
    assert p.color(G.Disabled, R.Text) != p.color(G.Active, R.Text)   # greyed, visibly
    assert p.color(R.ToolTipBase).lightness() < 80 and p.color(R.ToolTipText).lightness() > 240


def _touch(folder, *names):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"")
    return folder


def test_the_stimulus_folder_is_counted_and_present_is_a_choice_only_for_videos(window, tmp_path):
    """Present is always there (the window used to change size as it came and went). For a folder
    without videos it is greyed out at Audio only; the choice made for videos is kept meanwhile."""
    window.show()
    assert window.stimulus_count.text() == "10 stimuli, sound only"
    assert window.present.isVisibleTo(window) and not window.present.isEnabled()
    assert window.present.currentText() == "Audio only" and window.settings_from_form().modality == "auto"
    faces = _touch(tmp_path / "faces", "01_hap_f.wav", "01_hap_f.mp4", "02_sad_m.mp4", "03_ang_f.wav")
    (faces / "dataset_description.json").write_text('{"Name": "Test faces"}')
    window.audio_dir.setText(str(faces))
    window._on_stimulus_dir_changed()
    assert window.stimulus_count.text() == "3 stimuli, 2 with video · Test faces"
    assert window.present.isEnabled() and window.present.currentText() == "Audiovisual (default)"
    assert window.settings_from_form().modality == "auto"
    window.present.setCurrentIndex(window.present.findData("video"))
    s = window.settings_from_form()
    assert s.modality == "video" and "--modality" in s.to_argv()
    window.apply_settings(s)                                  # remembered as chosen
    assert window.present.currentData() == "video"
    # A folder without videos: nothing to choose, and nothing said on the command line...
    window.bundled.linkActivated.emit("sound")
    assert not window.present.isEnabled() and window.present.currentText() == "Audio only"
    assert window.settings_from_form().modality == "auto"
    # ...and back among videos the choice is what it was.
    window.audio_dir.setText(str(faces))
    window._on_stimulus_dir_changed()
    assert window.present.isEnabled() and window.present.currentData() == "video"


def _places(app, window) -> dict:
    """Where everything in the setup window is: the window, its boxes, and every control it names."""
    for _ in range(8):
        app.processEvents()
    places = {"window": (window.width(), window.height())}
    for box in window.findChildren(QtWidgets.QGroupBox):
        places["box " + box.title()] = box.geometry().getRect()
    for name, widget in vars(window).items():
        if isinstance(widget, QtWidgets.QWidget) and widget is not window and widget.isVisibleTo(window):
            corner = widget.mapTo(window, widget.rect().topLeft())
            places[name] = (corner.x(), corner.y(), widget.width(), widget.height())
    return places


def test_nothing_in_the_window_moves_whatever_is_ticked_or_chosen(app, window):
    """The window used to jump: options that came and went changed their row's height and so the
    window's; Present came and went with a row of its own; Retry until correct pushed the boxes under
    Session down; Proceed changed width with its label and pushed the buttons beside it; the line under
    the Stimulus folder was one line or two. Now every control keeps its place, whatever is done."""
    window.show()
    opened = _places(app, window)

    def moved(step: str) -> list:
        now = _places(app, window)
        return [(step, name, opened[name], now[name]) for name in opened if name in now and now[name] != opened[name]]

    problems = []
    for name, box in [(n, w) for n, w in vars(window).items() if isinstance(w, QtWidgets.QCheckBox)]:
        box.toggle()
        problems += moved(f"{name} ticked")
        box.toggle()
        problems += moved(f"{name} back")
    for name in ("mode", "faces", "caption", "background", "present"):
        combo = getattr(window, name)
        start = combo.currentIndex()
        for index in range(min(combo.count(), 6)):
            combo.setCurrentIndex(index)
            problems += moved(f"{name}: {combo.itemText(index)}")
        combo.setCurrentIndex(start)
    window.bundled.linkActivated.emit("audiovisual")            # two lines under the folder; Present a choice
    problems += moved("the audiovisual examples")
    for index in range(window.present.count()):
        window.present.setCurrentIndex(index)
        problems += moved(f"present: {window.present.itemText(index)}")
    window.bundled.linkActivated.emit("sound")                  # one line; Present greyed out
    problems += moved("the sound examples")
    window._say("Settings reset to their defaults.")
    problems += moved("a message at the bottom")
    assert not problems, problems[:4]
    # What is there in place, not hidden away: Present and Practice's own option.
    assert window.present.isVisibleTo(window) and not window.present.isEnabled()
    assert window.retry.isVisibleTo(window) and not window.retry.isEnabled()
    window._select_mode("active")
    assert window.retry.isEnabled()
    assert window.slideshow_options.isHidden() and window.slideshow_options.sizePolicy().retainSizeWhenHidden()


def test_a_drop_down_is_a_short_list_under_its_box(app, window):
    """Left to the style, a drop-down was a menu of every item: Background's forty pictures made one
    as tall as the screen, over the window."""
    window.show()
    for _ in range(8):
        app.processEvents()
    combo = window.background
    option = QtWidgets.QStyleOptionComboBox()
    combo.initStyleOption(option)
    assert not combo.style().styleHint(QtWidgets.QStyle.StyleHint.SH_ComboBox_Popup, option, combo)
    assert combo.count() > combo.maxVisibleItems() >= 8          # more pictures than rows: it scrolls
    assert isinstance(combo.itemDelegate(), QtWidgets.QStyledItemDelegate)       # (roomy rows: ui/theme.py)
    combo.showPopup()
    for _ in range(8):
        app.processEvents()
    popup = combo.view().window()
    assert popup.height() < window.height() / 2 and popup.width() <= combo.width() + 4
    combo.hidePopup()


def test_the_caption_reads_as_a_language_and_is_saved_as_before(window):
    labels = [window.caption.itemText(i) for i in range(window.caption.count())]
    assert labels == ["English (default)", "Spanish", "Chinese (Traditional)", "None"]
    assert window.settings_from_form().caption == "english"
    for value in ("spanish", "mandarin", "none", "english"):       # the values on the command line and in the logs
        window.apply_settings(ExperimentSettings(caption=value))
        assert window.caption.currentData() == value and window.settings_from_form().caption == value


def _has_its_due(widget) -> bool:
    """Laid out at least as tall as its layout must make it: not squeezed."""
    item = QtWidgets.QWidgetItem(widget)
    return item.geometry().height() >= item.minimumSize().height()


def test_the_window_grows_for_a_long_line_under_the_stimulus_folder(app, window, tmp_path):
    """That line wraps: "No stimuli here..." takes three lines, and used to be cut to two."""
    from emognition.ui.fit import needed_height

    window.show()
    for _ in range(5):
        app.processEvents()
    line = window.stimulus_count
    assert line.height() >= line.heightForWidth(line.width())
    fields = (window.audio_dir, window.volume, window.save_dir, window.present, window.import_btn)
    assert all(_has_its_due(w) for w in fields)
    before = window.height()
    window.audio_dir.setText(str(_touch(tmp_path / "empty", "notes.txt")))
    window._on_stimulus_dir_changed()
    for _ in range(5):
        app.processEvents()
    assert line.text().startswith("No stimuli here.")
    assert line.height() >= line.heightForWidth(line.width()) > 0             # every line of it
    assert all(_has_its_due(w) for w in fields)                                # ...and nothing gave way for it
    # (On this computer's fonts the window may have had the room already: it grows only if it must.)
    assert window.height() >= before and window.height() >= needed_height(window)


def test_the_bundled_examples_are_a_line_of_links_under_the_folder(window):
    """Not a button among the ways to choose a folder (it was "Samples", between Browse and Import)."""
    assert not hasattr(window, "samples_btn")
    text = window.bundled.text()
    assert text.startswith("Bundled examples: ") and "sound clips" in text and "audiovisual clips" in text
    window.bundled.linkActivated.emit("audiovisual")
    assert window.audio_dir.text() == window._bundled_sets["audiovisual"][1]
    assert window.stimulus_count.text().startswith("16 stimuli, all with video")
    assert window.settings_from_form().audio_dir == "bundled:audiovisual"
    window.bundled.linkActivated.emit("sound")
    assert window.stimulus_count.text() == "10 stimuli, sound only"
    window.bundled.linkActivated.emit("something else")           # (a link it doesn't know: nothing happens)
    assert window.stimulus_count.text() == "10 stimuli, sound only"


def test_the_bundled_audiovisual_set_is_saved_as_a_token_not_a_path(window, tmp_path, monkeypatch):
    from emognition.config import BUNDLED_AUDIOVISUAL
    from emognition.ui import assets

    samples = _touch(tmp_path / "audiovisual", "speaker-01_emotion-happy_sex-m.mp4")
    monkeypatch.setattr(config_window, "audiovisual_dir", lambda: str(samples))
    monkeypatch.setattr(assets, "audiovisual_dir", lambda: str(samples))
    window._use_folder(str(samples))
    s = window.settings_from_form()
    assert s.audio_dir == BUNDLED_AUDIOVISUAL and f"--stimulus-dir={BUNDLED_AUDIOVISUAL}" in s.to_argv()
    window.audio_dir.clear()
    window.apply_settings(s)
    assert window.audio_dir.text() == str(samples)            # this install's own copy
    assert window.stimulus_count.text() == "1 stimulus, all with video"


def test_proceed_refuses_a_folder_without_stimuli(window, tmp_path):
    window.audio_dir.setText(str(_touch(tmp_path / "empty", "notes.txt")))
    window._on_proceed()
    assert window._proc is None and "No stimuli here" in window.status.text()
    window.audio_dir.setText(str(tmp_path / "gone"))
    window._on_proceed()
    assert window._proc is None and "Folder not found" in window.status.text()
