# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The Calibration window under Qt's offscreen platform (nothing is shown or played).

Heavy work runs off the GUI thread; the clip check flags what it should; the
charts are fed predicted values, then measured ones; the SPL tone is launched
at the session's Volume; and the explanations carry the folder's own numbers.
"""

import math
import os
import shutil

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtCore = pytest.importorskip("PyQt6.QtCore")
QtGui = pytest.importorskip("PyQt6.QtGui")
QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from emognition.audio import average_rms  # noqa: E402
from emognition.audio.loudness import NormalizationMethod  # noqa: E402
from emognition.ui import calibration_window  # noqa: E402
from emognition.ui.assets import audio_dir  # noqa: E402
from emognition.ui.calibration_charts import nice_ticks, range_text, summary_lines  # noqa: E402
from emognition.ui.calibration_help import clips_help, tone_numbers  # noqa: E402
from emognition.ui.config_window import configure_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return configure_app(QtWidgets.QApplication.instance() or QtWidgets.QApplication([]))


def _wait(app, predicate, timeout_ms=20000):
    """Spin the event loop until *predicate()* is true (or time runs out)."""
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.timeout.connect(lambda: predicate() and loop.quit())
    timer.start(20)
    QtCore.QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    timer.stop()
    return predicate()


@pytest.fixture
def calib(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    w = calibration_window.CalibrationWindow(volume=0.6)
    yield w
    w.clip_check.shutdown()
    w._wait_for_task()
    w.deleteLater()


@pytest.fixture
def two_clips(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    for name in sorted(n for n in os.listdir(audio_dir()) if n.endswith(".wav"))[:2]:
        shutil.copy(os.path.join(audio_dir(), name), src / name)
    return src


def _bundled_wavs():
    return sorted(os.path.join(audio_dir(), n) for n in os.listdir(audio_dir()) if n.endswith(".wav"))


# -- Loudness & trim ---------------------------------------------------------------

def test_preview_and_apply_run_in_the_background(app, calib, two_clips, tmp_path):
    assert calib.method.currentData() is NormalizationMethod.RMS                 # the default
    calib.folder.setText(str(two_clips))
    calib._preview_loudness()
    assert calib._busy is not None and "Analysing" in calib.loud_status.text()   # returned at once
    assert _wait(app, lambda: calib._busy is None and calib.loud_table.rowCount() == 2)
    assert "RMS level spread" in calib.loud_status.text()
    assert not calib.strip.measured and len(calib.strip.metrics) == 5            # predicted
    assert "In this folder" in calib.loud_help.toPlainText()                     # its own numbers
    calib._apply_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Wrote 2 files"))
    assert (tmp_path / "in_calibrated" / "calibration.json").exists()
    assert calib.strip.measured                                     # measured in the written files
    by = {m.key: m for m in calib.strip.metrics}
    assert max(by["loudness"].after) - min(by["loudness"].after) < 0.5      # equal loudness, really
    assert max(by["tail"].after) <= 110                             # the 100 ms pad (+ one frame)
    assert not calib.use_calibrated.isHidden()
    calib._use_calibrated()
    assert calib.folder.text() == str(tmp_path / "in_calibrated")


def test_each_adjustment_has_its_tick_and_the_padding_can_be_changed(app, calib, two_clips, tmp_path):
    import json

    import soundfile as sf

    def preview():
        calib._preview_loudness()
        assert _wait(app, lambda: calib._busy is None and calib._plan is not None)
        return calib._plan

    calib.folder.setText(str(two_clips))
    ticks = (calib.equalise, calib.silence_before, calib.silence_after)
    assert all(box.isChecked() for box in ticks)                            # all on to begin with
    calib.silence_before.setChecked(False)
    calib.silence_after.setChecked(False)
    assert not (calib.pad_before.isEnabled() or calib.pad_after.isEnabled())   # nothing to keep a margin of
    assert calib._plan_for is None                                          # the preview is out of date
    plan = preview()
    assert not plan.trim and plan.normalize and "silences left as they are" in calib.loud_status.text()
    calib._apply_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Wrote 2 files"))
    for clip in plan.clips:                                                # full length kept
        assert sf.info(str(tmp_path / "in_calibrated" / clip.filename)).duration == pytest.approx(clip.orig_duration)

    # The level and the silence after the speech only: every clip keeps its start as recorded.
    # 300 ms is more than either clip has after its last word (about 250 and 230 ms): both are
    # padded up to it -- the other side of trimming.
    calib.silence_after.setChecked(True)
    calib.pad_after.setValue(300)
    assert calib.pad_after.isEnabled() and not calib.pad_before.isEnabled()   # each side has its own margin
    plan = preview()
    assert (plan.trim_start, plan.trim_end, plan.normalize) == (False, True, True)
    assert plan.pad_after_s == pytest.approx(0.3)
    assert f"up to {plan.max_added_ms:.0f} ms of silence added after the speech" in calib.loud_status.text()
    for clip in plan.clips:
        assert (clip.lead_trim_s, clip.lead_pad_s, clip.tail_trim_s) == (0.0, 0.0, 0.0)
        tail = clip.orig_duration - clip.offset_s
        assert clip.tail_pad_s == pytest.approx(0.3 - tail, abs=1e-4) and clip.tail_pad_s > 0
    calib._apply_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Wrote 2 files"))
    record = json.load(open(tmp_path / "in_calibrated" / "calibration.json", encoding="utf-8"))
    assert (record["trimmed_start"], record["trimmed_end"], record["normalized"]) == (False, True, True)
    for clip in plan.clips:                                                # each file is longer by what it was given
        written = sf.info(str(tmp_path / "in_calibrated" / clip.filename)).duration
        assert written == pytest.approx(clip.orig_duration + clip.tail_pad_s, abs=1e-4)

    # Both silences, each with its own margin: 40 ms before the speech (less than the clips
    # have: trimmed), 300 ms after it (more than they have: padded).
    calib.silence_before.setChecked(True)
    calib.pad_before.setValue(40)
    plan = preview()
    assert (plan.pad_s, plan.pad_after_s) == (pytest.approx(0.04), pytest.approx(0.3))
    for clip in plan.clips:
        assert clip.lead_trim_s == pytest.approx(clip.onset_s - 0.04, abs=1e-6) and clip.lead_trim_s > 0
        assert (clip.lead_after_s, clip.tail_after_s) == (pytest.approx(0.04, abs=1e-4), pytest.approx(0.3, abs=1e-4))
    assert (f"up to {plan.max_trim_ms:.0f} ms of silence trimmed and up to {plan.max_added_ms:.0f} ms added per clip"
            in calib.loud_status.text())
    assert "padded up to it" in calib.loud_help.toPlainText()               # the help says so of this folder
    calib.silence_before.setChecked(False)

    # Only the silences: the levels are left exactly as they are.
    calib.silence_before.setChecked(True)
    calib.equalise.setChecked(False)
    assert not calib.method.isEnabled()
    plan = preview()
    assert not plan.normalize and all(clip.gain_db == 0.0 for clip in plan.clips)
    assert "levels left as they are" in calib.loud_status.text()

    # Nothing ticked: there is nothing to apply, and Apply says so.
    calib.silence_before.setChecked(False)
    calib.silence_after.setChecked(False)
    plan = preview()
    assert "nothing to apply" in calib.loud_status.text()
    calib._apply_loudness()
    assert calib.loud_status.text().startswith("Nothing to apply") and calib._busy is None


def test_the_loudness_tab_holds_still_as_its_adjustments_are_ticked(app, calib, two_clips):
    """Its status line was one line or two (and a pixel or two taller with an arrow in it), so the
    charts and the table under it jumped at every tick; and each new preview sent the help panel and
    the table back to their tops."""
    calib.folder.setText(str(two_clips))
    calib.resize(1100, 760)
    calib.show()
    calib.tabs.setCurrentIndex(2)

    def settled():
        assert _wait(app, lambda: calib._busy is None and not calib._refresh_after_task
                     and calib._plan_for == calib._loudness_key())
        for _ in range(6):
            app.processEvents()
        return [(w.mapTo(calib, w.rect().topLeft()).y(), w.height())
                for w in (calib.loud_status, calib.strip, calib.loud_table, calib.apply_btn)]

    opened = settled()
    calib.loud_help.verticalScrollBar().setValue(120)             # the experimenter is reading further down
    for box in (calib.equalise, calib.silence_before, calib.silence_after):
        box.setChecked(False)
        assert settled() == opened, box.text()
    assert "nothing to apply" in calib.loud_status.text()          # (the longest message it has)
    for box in (calib.equalise, calib.silence_before, calib.silence_after):
        box.setChecked(True)
        assert settled() == opened, box.text()
    assert calib.loud_help.verticalScrollBar().value() == 120      # ...and still is


def test_a_preview_overtaken_by_a_change_is_neither_shown_nor_applied(app, calib, two_clips):
    """Boxes ticked while a preview is being worked out: what comes back is a plan for settings that
    are no longer on screen. It used to be shown as current -- and Apply would have written it."""
    calib.folder.setText(str(two_clips))
    calib._preview_loudness()
    assert calib._busy is not None
    calib.silence_before.setChecked(False)                 # ...while it runs
    calib.equalise.setChecked(False)
    assert _wait(app, lambda: calib._busy is None and calib._plan is not None
                 and calib._plan_for == calib._loudness_key())
    plan = calib._plan
    assert (plan.trim_start, plan.trim_end, plan.normalize) == (False, True, False)    # the boxes as they are
    assert "levels left as they are" in calib.loud_status.text()

    calib.pad_after.blockSignals(True)                  # a margin changed, and no new preview yet
    calib.pad_after.setValue(250)
    calib.pad_after.blockSignals(False)
    calib._apply_loudness()
    assert "press Preview again" in calib.loud_status.text() and calib._busy is None


def test_a_video_is_calibrated_through_its_sound_and_copied(app, calib, tmp_path):
    from emognition.video.synth import grey_frames, write_clip

    folder = tmp_path / "av"
    folder.mkdir()
    rate = 48000
    t = np.arange(int(0.4 * rate)) / rate
    sound = np.concatenate([np.zeros(int(0.4 * rate)), 0.05 * np.sin(2 * np.pi * 220 * t), np.zeros(int(0.4 * rate))])
    write_clip(str(folder / "x_hap_f.mkv"), grey_frames(30), 25, audio=sound)
    shutil.copy(_bundled_wavs()[0], folder)
    calib.folder.setText(str(folder))
    calib._count_files()
    assert calib.folder_info.text() == "2 clips, 1 with video"
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib._plan is not None)
    assert [c.filename for c in calib._plan.clips] == [os.path.basename(_bundled_wavs()[0]), "x_hap_f.mkv"]
    calib._apply_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Wrote 2 files and copied 1 video to"))
    out = tmp_path / "av_calibrated"
    assert (out / "x_hap_f.wav").exists() and (out / "x_hap_f.mkv").read_bytes() == (folder / "x_hap_f.mkv").read_bytes()


def test_the_row_sets_the_silence_and_a_video_that_cannot_be_padded_says_so(app, calib, tmp_path):
    """Set silence ... to: a sound file cut close to its word is padded; one with a video isn't, and says so."""
    import soundfile as sf
    from emognition.video.synth import grey_frames, write_clip
    from PyQt6.QtWidgets import QLabel

    assert (calib.silence_before.text(), calib.silence_after.text()) == ("before the speech to", "after it to")
    assert any(label.text() == "Set silence" for label in calib.findChildren(QLabel))
    for tip in (calib.silence_before.toolTip(), calib.silence_after.toolTip()):
        assert "cut down to it" in tip and "padded up to it" in tip

    folder = tmp_path / "close"
    folder.mkdir()
    rate = 48000
    t = np.arange(int(0.4 * rate)) / rate
    close = np.concatenate([np.zeros(int(0.02 * rate)), 0.05 * np.sin(2 * np.pi * 220 * t), np.zeros(int(0.03 * rate))])
    sf.write(folder / "a_sad_m.wav", close, rate, subtype="PCM_16")                   # a sound file alone
    write_clip(str(folder / "x_hap_f.mkv"), grey_frames(int(round(close.size / rate * 25))), 25, audio=close)
    calib.folder.setText(str(folder))
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib._plan is not None)
    plan = calib._plan
    alone, video = plan.clips
    assert alone.added_ms > 100 and video.added_ms == 0.0
    status = calib.loud_status.text()
    assert f"up to {plan.max_added_ms:.0f} ms of silence added per clip" in status
    assert "1 with a video not padded (see Note)" in status
    notes = [calib.loud_table.item(row, calib.loud_table.columnCount() - 1).text() for row in range(2)]
    assert notes[0] == "" and notes[1].startswith("Not padded (it has a video): ")
    said = calib.loud_help.toPlainText()
    assert "1 clip with less is padded up to it" in said and "except 1 with a video" in said


def test_a_pair_out_of_step_is_shown_and_never_written(app, calib, tmp_path):
    import soundfile as sf
    from emognition.video.synth import grey_frames, write_clip

    folder = tmp_path / "pair"
    folder.mkdir()
    write_clip(str(folder / "x_hap_f.mkv"), grey_frames(30), 25)
    sf.write(folder / "x_hap_f.wav", 0.1 * np.sin(np.arange(24000) * 0.05), 48000)    # 0.5 s, video 1.2 s
    calib.folder.setText(str(folder))
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib._plan is not None)
    assert "can't be calibrated (see Note)" in calib.loud_status.text()
    note = calib.loud_table.item(0, calib.loud_table.columnCount() - 1).text()
    assert "x_hap_f.wav lasts 0.50 s but x_hap_f.mkv lasts 1.20 s" in note
    calib._apply_loudness()
    assert calib.loud_status.text().startswith("Nothing written: x_hap_f.wav lasts")
    assert not (tmp_path / "pair_calibrated").exists()


def test_apply_can_be_cancelled(app, calib, two_clips, monkeypatch):
    import time

    from emognition.audio import CalibrationCancelled

    def slow_apply(plan, *, progress=None, should_stop=None, **_kwargs):
        while not should_stop():
            time.sleep(0.005)
        raise CalibrationCancelled(f"Stopped after 0 of {len(plan.clips)} clips; {plan.out_dir} is incomplete.")

    monkeypatch.setattr(calibration_window, "apply_plan", slow_apply)
    calib.folder.setText(str(two_clips))
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib._plan is not None)
    calib._apply_loudness()
    assert not calib.cancel_apply.isHidden()
    calib.cancel_apply.click()
    assert _wait(app, lambda: calib._busy is None)
    assert calib.loud_status.text().startswith("Stopped after 0 of 2 clips")
    assert calib.cancel_apply.isHidden()


def test_unreadable_folder_is_reported_not_fatal(app, calib, tmp_path):
    calib.folder.setText(str(tmp_path / "does-not-exist"))
    calib._preview_loudness()
    assert _wait(app, lambda: calib.loud_status.text().startswith("Nothing written"))
    calib._apply_loudness()                       # no plan yet: explains instead of crashing
    assert "Preview first" in calib.loud_status.text()


def test_strip_chart_hover_names_the_clip(app, calib, two_clips):
    calib.folder.setText(str(two_clips))
    calib._preview_loudness()
    assert _wait(app, lambda: calib._busy is None and calib.strip.metrics)
    strip = calib.strip
    strip.resize(900, 440)
    assert not strip.grab().isNull()                              # paints (and records its dots)
    x, y, panel, clip, row = strip._points[0]
    move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(x + 3, y), QtCore.QPointF(x + 3, y),
                             QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.NoButton,
                             QtCore.Qt.KeyboardModifier.NoModifier)
    strip.mouseMoveEvent(move)                                    # within the 24 px hit target
    assert strip._hover == clip
    assert strip.metrics[panel].names[clip] in strip._tip(panel, clip, row)


# -- Clip check -------------------------------------------------------------------------

def _clipped_clip(folder):
    import soundfile as sf

    t = np.arange(11025) / 22050.0                                # 0.5 s of a too-loud tone
    loud = np.clip(1.5 * np.sin(2 * math.pi * 440 * t), -1.0, 1.0)
    sf.write(folder / "zz_clipped.wav", np.concatenate([np.zeros(4410), loud, np.zeros(4410)]), 22050)


def test_clip_check_lists_every_clip_flagged_first_and_shows_one_in_full(app, calib, two_clips):
    from emognition.audio.analysis import ClipAnalysis

    _clipped_clip(two_clips)
    cc = calib.clip_check
    cc.refresh(str(two_clips))
    assert _wait(app, lambda: not cc.busy and cc.table_model.rowCount() == 3)
    first = cc.proxy.mapToSource(cc.proxy.index(0, 0)).row()
    assert cc.table_model.clips[first].filename == "zz_clipped.wav"           # flagged first
    assert {f.key for f in cc.table_model.flags[first]} >= {"clipped", "rate"}  # 22.05 kHz among 44.1
    assert _wait(app, lambda: cc.detail.clip is not None)
    assert cc.detail.clip.filename == "zz_clipped.wav" and isinstance(cc.detail.clip, ClipAnalysis)
    text = cc.status.text()
    assert "3 clips" in text and "1 flagged" in text and "checked in" in text
    cc.flagged_only.setChecked(True)
    assert cc.proxy.rowCount() == 1
    cc.flagged_only.setChecked(False)
    cc.table.setCurrentIndex(cc.proxy.index(1, 0))                              # another clip
    assert _wait(app, lambda: cc.detail.clip is not None and cc.detail.clip.filename != "zz_clipped.wav")
    assert "about" in cc.deep_btn.text()                                         # with an estimate
    cc.table.resize(900, 300)
    assert not cc.table.grab().isNull()                                          # waveforms paint


def test_deep_analysis_makes_a_card_per_clip(app, calib, two_clips):
    cc = calib.clip_check
    cc.refresh(str(two_clips))
    assert _wait(app, lambda: not cc.busy and cc.table_model.rowCount() == 2)
    cc.start_deep_analysis()
    assert cc.stack.currentIndex() == 1                                          # the Cards view
    assert _wait(app, lambda: not cc.busy)
    assert cc.cards_model.rowCount() == 2 and cc.deep_btn.text() == "Analyze (done)"
    cc.cards.resize(800, 400)
    assert not cc.cards.grab().isNull()
    cc.cards.setCurrentIndex(cc.cards_model.index(1, 0))                        # a card shows its clip
    path = cc.table_model.clips[cc.cards_model.rows[1]].path
    assert _wait(app, lambda: cc.detail.clip is not None and cc.detail.clip.path == path)


def test_deep_analysis_can_be_cancelled(app, calib, two_clips, monkeypatch):
    import time as _time

    from emognition.ui import clip_check

    slow = clip_check.analyse_clip
    monkeypatch.setattr(clip_check, "analyse_clip", lambda path: (_time.sleep(0.2), slow(path))[1])
    cc = calib.clip_check
    cc.refresh(str(two_clips))
    assert _wait(app, lambda: cc._check_job is None and cc.table_model.rowCount() == 2)
    cc.start_deep_analysis()
    cc.cancel_deep_analysis()
    assert _wait(app, lambda: cc._deep_job is None)
    assert "cancelled" in cc.status.text() and cc.cards_model.rowCount() <= 2


def test_play_runs_the_helper_and_moves_the_playhead(app, calib, two_clips, monkeypatch, tmp_path):
    import sys
    import textwrap

    from emognition.ui import audition

    script = tmp_path / "fake_player.py"                          # speaks --audition's protocol
    script.write_text(textwrap.dedent("""
        import json, sys
        print(json.dumps({"status": "ready"}), flush=True)
        for raw in sys.stdin.buffer:
            command, _, arg = raw.decode().strip().partition(" ")
            if command == "play":
                print(json.dumps({"status": "playing", "path": arg, "duration": 0.6}), flush=True)
            elif command == "stop":
                print(json.dumps({"status": "stopped", "path": arg}), flush=True)
            elif command == "quit":
                break
    """), encoding="utf-8")
    monkeypatch.setattr(audition, "self_command", lambda argv: [sys.executable, str(script), *argv])
    cc = calib.clip_check
    cc.refresh(str(two_clips))
    assert _wait(app, lambda: cc.detail.clip is not None)
    cc.toggle_play()
    assert _wait(app, lambda: cc.detail._playhead is not None)                # the playhead moves
    assert cc.play_btn.text().startswith("\u25a0") and "Volume 0.60" in cc.play_status.text()
    cc.toggle_play()                                                              # Stop
    assert _wait(app, lambda: cc.play_btn.text().startswith("\u25b6") and cc.detail._playhead is None)
    cc.toggle_play()                                                              # again, then
    assert _wait(app, lambda: cc.detail._playhead is not None)

    class _NoStart(QtCore.QProcess):                              # the tone, not really played
        def start(self, *args):
            pass

    monkeypatch.setattr(calibration_window, "QProcess", _NoStart)
    calib._start_tone(0.05)
    assert not cc.player.running                                  # the tone gets the audio device


# -- Stimuli / naming ----------------------------------------------------------------

def test_inspect_counts_the_balance(app, calib):
    calib.folder.setText(audio_dir())
    calib._inspect_stimuli()
    assert dict(calib.balance._rows) == {e: (1, 1) for e in ("Happy", "Scared", "Neutral", "Sad", "Angry")}
    assert calib.balance._series == ("Female", "Male")       # no clip of unknown sex: no third bar
    calib.balance.resize(360, 240)
    assert not calib.balance.grab().isNull()


def test_inspect_says_why_a_clip_is_not_used(app, calib, tmp_path):
    for name in ("speaker-01_emotion-contempt_sex-f.wav", "speaker-01_emotion-sad_sex-f.wav", "notes.wav"):
        (tmp_path / name).write_bytes(b"")
    calib.folder.setText(str(tmp_path))
    calib._inspect_stimuli()
    statuses = {calib.stim_table.item(r, 0).text(): calib.stim_table.item(r, 5).text() for r in range(3)}
    assert statuses == {"notes.wav": "UNRECOGNIZED",
                        "speaker-01_emotion-contempt_sex-f.wav": "not one of Emognition's emotions (contempt)",
                        "speaker-01_emotion-sad_sex-f.wav": "ok"}
    assert calib.stim_status.text() == ("1/3 recognized. 1 not one of Emognition's emotions (not used). "
                                        "1 with a name that can't be read.")


def test_the_balance_shows_calm_disgusted_and_surprised_only_when_the_folder_has_them(app, calib, tmp_path):
    for name in ("speaker-01_emotion-calm_sex-f.wav", "speaker-02_emotion-surprised_sex-m.wav",
                 "speaker-01_emotion-sad_sex-f.wav"):
        (tmp_path / name).write_bytes(b"")
    calib.folder.setText(str(tmp_path))
    calib._inspect_stimuli()
    assert [name for name, _counts in calib.balance._rows] == [
        "Happy", "Scared", "Neutral", "Sad", "Angry", "Calm", "Surprised"]
    assert calib.stim_status.text() == "3/3 recognized."


def test_a_video_and_its_sound_are_one_row_and_are_renamed_together(app, calib, tmp_path):
    for name in ("01_ang_f.wav", "01_ang_f.mp4", "02_hap_m.mp4"):
        (tmp_path / name).write_bytes(b"")
    calib.folder.setText(str(tmp_path))
    calib._inspect_stimuli()
    rows = [[calib.stim_table.item(r, c).text() for c in (0, 1, 5)] for r in range(calib.stim_table.rowCount())]
    assert rows == [["01_ang_f.wav", "01_ang_f.mp4", "ok"], ["02_hap_m.mp4", "(the same file)", "ok"]]
    assert calib.stim_status.text() == "2/2 recognized."

    asked = []
    calib._confirm = lambda *a: asked.append(a) or False           # "No": nothing happens
    calib._rename_canonical()
    assert "Rename 3 files" in asked[0][1] and "01_ang_f.wav" in asked[0][2]
    assert calib.stim_status.text() == "Nothing renamed." and (tmp_path / "01_ang_f.wav").exists()

    calib._confirm = lambda *a: True
    calib._rename_canonical()
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "speaker-01_emotion-angry_sex-f.mp4", "speaker-01_emotion-angry_sex-f.wav",
        "speaker-02_emotion-happy_sex-m.mp4"]
    assert calib.stim_status.text() == "Renamed 3 file(s)."


# -- SPL tone ------------------------------------------------------------------------

def test_tone_plays_at_the_session_volume(app, calib, monkeypatch):
    launched = []

    class _NoStart(QtCore.QProcess):              # record the command instead of playing
        def start(self, *args):
            launched.append(list(self.arguments()))

    monkeypatch.setattr(calibration_window, "QProcess", _NoStart)
    calib.folder.setText(audio_dir())
    calib._play_tone()                            # measures first, then plays
    assert _wait(app, lambda: launched)
    (args,) = launched
    assert args[args.index("--volume") + 1] == "0.60"
    assert float(args[args.index("--tone-rms") + 1]) == pytest.approx(average_rms(_bundled_wavs()), rel=1e-3)
    assert "Volume 0.60" in calib.tone_level.text()
    assert "This folder" in calib.tone_help.toPlainText()


def test_each_play_button_explains_itself(app, calib):
    """One key used to be defined twice, so the clip's Play showed the tone's tooltip."""
    assert "selected clip" in calib.clip_check.play_btn.toolTip()
    assert "1 kHz" not in calib.clip_check.play_btn.toolTip()


def test_tone_numbers_add_the_volume_in_db():
    text = tone_numbers(0.1, 0.5)                 # -20 dBFS, and -6.0 dB of Volume
    assert "−20.0" in text and "−26.0" in text and "−6.0 dB" in text


# -- the pieces ----------------------------------------------------------------------

def test_nice_ticks_are_round_and_cover_the_range():
    assert nice_ticks(0.0, 1.92, 6) == [0.0, 0.5, 1.0, 1.5, 2.0]
    assert nice_ticks(-35.5, -20.2, 4) == [-40.0, -35.0, -30.0, -25.0, -20.0]
    assert nice_ticks(100.0, 100.0)[0] < 100.0 < nice_ticks(100.0, 100.0)[-1]   # a single value


def test_ranges_and_the_summary_read_well():
    from emognition.audio.review import Metric

    assert range_text(188.4, 276.2, "ms") == "188–276"
    assert range_text(-35.5, -20.2, "dB") == "−35.5 to −20.2"
    loud = Metric("loudness", "Loudness", "LUFS", ("a", "b"), (-30.0, -20.0), (-23.0, -24.0),
                  reference=-23.0, limited=(False, True))
    lines = summary_lines([loud])
    assert lines[0] == "Loudness spread: 10.0 → 1.0 LU" and lines[-1] == "1 clip peak-limited"


def test_the_explanations_quote_the_detectors_constants():
    text = clips_help()
    assert "40 dB below the loudest frame" in text and "25 ms Hann" in text


def test_clip_check_shows_each_stimulus_with_its_picture(app, calib, tmp_path):
    """A sound file alone, a pair, a video with its own sound, a silent video, a pair out of step."""
    import soundfile as sf

    from emognition.video.synth import grey_frames, write_clip

    rate, fps = 48000, 25
    t = np.arange(int(1.2 * rate)) / rate
    speech = np.where((t > 0.3) & (t < 0.9), 0.2 * np.sin(2 * np.pi * 220 * t), 0.0).astype(np.float32)
    folder = tmp_path / "av"
    folder.mkdir()
    sf.write(folder / "a_hap_f.wav", speech, rate)
    sf.write(folder / "b_sad_m.wav", speech, rate)
    write_clip(str(folder / "b_sad_m.mkv"), grey_frames(30), fps, audio=speech)
    write_clip(str(folder / "c_ang_f.mkv"), grey_frames(30), fps, audio=speech)
    write_clip(str(folder / "d_neu_m.mkv"), grey_frames(30), fps, audio=np.zeros_like(speech))
    sf.write(folder / "e_sca_f.wav", speech[: rate // 2], rate)                  # trimmed: out of step
    write_clip(str(folder / "e_sca_f.mkv"), grey_frames(30), fps, audio=speech)

    cc = calib.clip_check
    cc.refresh(str(folder))
    assert _wait(app, lambda: not cc.busy and cc.table_model.rowCount() == 5)
    model = cc.table_model
    rows = {c.filename: i for i, c in enumerate(model.clips)}
    assert set(rows) == {"a_hap_f.wav", "b_sad_m.wav", "c_ang_f.mkv", "d_neu_m.mkv", "e_sca_f.wav"}
    assert model.videos[rows["a_hap_f.wav"]] == ""
    assert model.videos[rows["b_sad_m.wav"]] == "64×36 · 25.00 fps"
    assert model.videos[rows["c_ang_f.mkv"]] == "64×36 · 25.00 fps · own sound"
    assert "silent" in {f.key for f in model.flags[rows["d_neu_m.mkv"]]}
    assert "pair" in {f.key for f in model.flags[rows["e_sca_f.wav"]]}
    assert "5 clips (4 with video)" in cc.status.text()
    assert not cc.table.isColumnHidden(2)                                        # the Video column

    pair = cc.proxy.mapFromSource(model.index(rows["b_sad_m.wav"], 0))
    cc.table.setCurrentIndex(pair)
    assert _wait(app, lambda: cc.detail.clip is not None and cc.detail.clip.filename == "b_sad_m.wav"
                 and cc.detail.picture is not None)
    assert cc.detail.picture.lag_note == "The video's own sound lines up with this sound file."
    cc.detail.resize(800, 420)
    assert not cc.detail.grab().isNull()                                         # the strip paints

    own = model.clips[rows["c_ang_f.mkv"]]
    played = cc._playable(own)                                                   # its sound, written out
    assert played.endswith(".wav") and sf.info(played).duration == pytest.approx(1.2, abs=0.01)
    assert cc._playable(model.clips[rows["a_hap_f.wav"]]) == str(folder / "a_hap_f.wav")
