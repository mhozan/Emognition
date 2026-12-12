# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Calibrating stimuli that have a picture: the sound is calibrated, the video copied.

The folder used here holds the three shapes a stimulus can take: a sound file
alone (a_hap_f), a sound file with its video (b_sad_m), and a video whose sound
is its own track (c_ang_f).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil

import numpy as np
import pytest
import soundfile as sf

from emognition.audio import (
    CalibrationCancelled,
    NormalizationMethod,
    apply_plan,
    folder_sources,
    plan_batch,
    read_calibration,
)
from emognition.audio.analysis import wav_files
from emognition.audio.preprocess import SIDECAR_NAME, copy_unchanged
from emognition.audio.review import before_after, measure_written, not_padded_note
from emognition.video import probe
from emognition.video.synth import grey_frames, write_clip

RATE = 48000
FPS = 25


def _speech(lead=0.4, speech=0.4, tail=0.4, level=0.05) -> np.ndarray:
    t = np.arange(int(speech * RATE)) / RATE
    burst = (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.concatenate([np.zeros(int(lead * RATE), np.float32), burst, np.zeros(int(tail * RATE), np.float32)])


def _digest(path) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@pytest.fixture
def folder(tmp_path):
    """a_hap_f.wav; b_sad_m.wav + b_sad_m.mkv; c_ang_f.mkv (sound in the video); notices."""
    src = tmp_path / "in"
    src.mkdir()
    sound = _speech()
    frames = grey_frames(int(round(sound.size / RATE * FPS)))
    sf.write(src / "a_hap_f.wav", _speech(level=0.2), RATE, subtype="PCM_16")
    sf.write(src / "b_sad_m.wav", sound, RATE, subtype="PCM_16")
    write_clip(str(src / "b_sad_m.mkv"), frames, FPS, audio=sound)
    write_clip(str(src / "c_ang_f.mkv"), frames, FPS, audio=_speech(lead=0.5, level=0.1))
    (src / "README.md").write_text("# Test set\nCC BY-NC-SA 4.0\n")
    (src / "dataset_description.json").write_text('{"Name": "test"}\n')
    (src / "notes.txt").write_text("not a notice\n")
    return src


def test_a_folder_lists_one_source_per_stimulus(folder):
    sources = folder_sources(str(folder))
    assert [(os.path.basename(s.sound), os.path.basename(s.video), s.sound_in_video) for s in sources] == [
        ("a_hap_f.wav", "", False), ("b_sad_m.wav", "b_sad_m.mkv", False), ("c_ang_f.mkv", "c_ang_f.mkv", True)]
    assert all(s.start_s == 0.0 and not s.problem for s in sources)
    assert [s.out_name for s in sources] == ["a_hap_f.wav", "b_sad_m.wav", "c_ang_f.wav"]


def test_a_folder_of_sound_files_lists_exactly_what_it_always_did():
    audio = os.path.join(os.path.dirname(__file__), os.pardir, "assets", "audio")
    assert [s.sound for s in folder_sources(audio)] == wav_files(audio)


def test_calibration_writes_sound_files_copies_videos_and_records_where_each_sound_starts(folder, tmp_path):
    before = {f.name: _digest(f) for f in folder.iterdir()}
    plan = plan_batch(folder_sources(str(folder)), str(tmp_path / "out"), method=NormalizationMethod.RMS)
    written = apply_plan(plan)
    out = tmp_path / "out"

    assert [os.path.basename(p) for p in written] == ["a_hap_f.wav", "b_sad_m.wav", "c_ang_f.wav"]
    assert sorted(f.name for f in out.iterdir()) == sorted(
        ["a_hap_f.wav", "b_sad_m.wav", "c_ang_f.wav", "b_sad_m.mkv", "c_ang_f.mkv",
         "README.md", "dataset_description.json", SIDECAR_NAME])
    for video in ("b_sad_m.mkv", "c_ang_f.mkv"):                      # copied, not re-encoded
        assert _digest(out / video) == before[video]
    assert {f.name: _digest(f) for f in folder.iterdir()} == before    # the originals are untouched
    assert sf.info(str(out / "c_ang_f.wav")).subtype == "PCM_16"      # the track, as a sound file

    record = json.loads((out / SIDECAR_NAME).read_text())
    assert record["format"] == "emognition-calibration" and record["format_version"] == 2
    entries = {e["file"]: e for e in record["clips"]}
    assert "video" not in entries["a_hap_f.wav"]
    clip_b = next(c for c in plan.clips if c.filename == "b_sad_m.wav")
    start = round((clip_b.onset_s - clip_b.pad_s) * RATE) / RATE        # the first sample kept
    assert entries["b_sad_m.wav"]["video"] == "b_sad_m.mkv" and entries["b_sad_m.wav"]["sound_from"] == "file"
    assert entries["b_sad_m.wav"]["video_start_s"] == pytest.approx(start, abs=1e-6)
    assert entries["b_sad_m.wav"]["video_duration_s"] == pytest.approx(probe(str(folder / "b_sad_m.mkv")).duration)
    assert entries["b_sad_m.wav"]["video_frames"] == 30 and entries["b_sad_m.wav"]["video_fps"] == 25
    assert entries["c_ang_f.wav"]["sound_from"] == "video" and entries["c_ang_f.wav"]["video"] == "c_ang_f.mkv"
    for entry in entries.values():
        assert entry["gain_applied_db"] == pytest.approx(entry["gain_db"], abs=1e-3) or entry["peak_limited"]

    # The calibrated folder is complete: a second calibration places its sounds from the record.
    again = {os.path.basename(s.sound): s for s in folder_sources(str(out))}
    assert again["b_sad_m.wav"].start_s == pytest.approx(start, abs=1e-6) and not again["b_sad_m.wav"].problem
    assert again["c_ang_f.wav"].video.endswith("c_ang_f.mkv") and not again["c_ang_f.wav"].sound_in_video
    assert read_calibration(str(out))["b_sad_m.wav"].video == "b_sad_m.mkv"


def test_a_trimmed_sound_file_beside_an_untrimmed_video_is_refused(folder, tmp_path):
    """Calibrating it would only hide the problem: every trial would play out of step."""
    sound, rate = sf.read(folder / "b_sad_m.wav")
    sf.write(folder / "b_sad_m.wav", sound[int(0.3 * rate):], rate, subtype="PCM_16")
    plan = plan_batch(folder_sources(str(folder)), str(tmp_path / "out"))
    assert len(plan.problems) == 1 and "no calibration.json" in plan.problems[0]
    with pytest.raises(ValueError, match="Nothing written: b_sad_m.wav lasts 0.90 s but b_sad_m.mkv lasts 1.20 s"):
        apply_plan(plan)
    assert not (tmp_path / "out").exists()


def test_a_stimulus_with_a_picture_is_trimmed_but_never_padded(tmp_path):
    """A video has no frames to show under added silence, so its sound keeps a silence shorter than the margin.

    Three stimuli cut close to the speech at both ends: a sound file alone is
    padded up to its margins; the same sound beside its video, and a video
    with the sound in its own track, are left exactly as long as they are.
    """
    src, out = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    close = _speech(lead=0.02, tail=0.03)
    frames = grey_frames(int(round(close.size / RATE * FPS)))
    sf.write(src / "a_hap_f.wav", close, RATE, subtype="PCM_16")
    sf.write(src / "b_sad_m.wav", close, RATE, subtype="PCM_16")
    write_clip(str(src / "b_sad_m.mkv"), frames, FPS, audio=close)
    write_clip(str(src / "c_ang_f.mkv"), frames, FPS, audio=close)

    plan = plan_batch(folder_sources(str(src)), str(out))
    alone, paired, own_track = plan.clips
    assert alone.added_ms > 100 and alone.new_duration == pytest.approx(alone.orig_duration + alone.added_ms / 1000)
    assert plan.short_of_margin_ms(alone) == (0.0, 0.0) and not_padded_note(plan, alone) == ""
    for clip in (paired, own_track):
        assert (clip.added_ms, clip.trim_ms) == (0.0, 0.0)
        assert clip.new_duration == clip.orig_duration and clip.video_start_s == 0.0
        before, after = plan.short_of_margin_ms(clip)
        assert before > 50 and after > 50                                   # under the 100 ms asked for, and kept
        note = not_padded_note(plan, clip)
        assert note == (f"Not padded (it has a video): {clip.onset_s * 1000:.0f} ms before the speech, "
                        f"{(clip.orig_duration - clip.offset_s) * 1000:.0f} ms after the speech")
    lead = {m.key: m for m in before_after(plan)}["lead"]
    assert lead.after[0] == pytest.approx(100.0) and lead.after[1:] == pytest.approx(lead.before[1:])

    written = apply_plan(plan)
    durations = [sf.info(p).duration for p in written]
    assert durations[0] == pytest.approx(alone.new_duration, abs=1e-4) and durations[0] > alone.orig_duration
    assert durations[1:] == pytest.approx([paired.orig_duration, own_track.orig_duration], abs=1e-4)
    entries = {e["file"]: e for e in json.loads((out / SIDECAR_NAME).read_text())["clips"]}
    assert entries["a_hap_f.wav"]["lead_pad_s"] > 0.05 and entries["a_hap_f.wav"]["tail_pad_s"] > 0.05
    for name in ("b_sad_m.wav", "c_ang_f.wav"):
        assert (entries[name]["lead_pad_s"], entries[name]["tail_pad_s"], entries[name]["video_start_s"]) == (0, 0, 0)
    # The pair still plays in step: its sound starts with the video's first frame, as recorded.
    again = {os.path.basename(s.sound): s for s in folder_sources(str(out))}
    assert again["b_sad_m.wav"].start_s == 0.0 and not again["b_sad_m.wav"].problem


def test_a_video_is_trimmed_at_the_end_that_has_silence_to_spare_and_left_at_the_other(tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    sound = _speech(lead=0.4, tail=0.03)                # long before the speech, short after it
    sf.write(src / "b_sad_m.wav", sound, RATE, subtype="PCM_16")
    write_clip(str(src / "b_sad_m.mkv"), grey_frames(int(round(sound.size / RATE * FPS))), FPS, audio=sound)
    plan = plan_batch(folder_sources(str(src)), str(tmp_path / "out"))
    (clip,) = plan.clips
    assert clip.lead_trim_s > 0.25 and clip.video_start_s == pytest.approx(clip.lead_trim_s, abs=1e-4)
    assert (clip.tail_trim_s, clip.added_ms) == (0.0, 0.0)
    assert plan.short_of_margin_ms(clip)[0] == pytest.approx(0.0, abs=1e-6) and plan.short_of_margin_ms(clip)[1] > 50
    assert not_padded_note(plan, clip).startswith("Not padded (it has a video): ")
    assert "before the speech" not in not_padded_note(plan, clip)           # only the side that is short


def test_without_trimming_nothing_is_cut_and_the_record_says_what_was_done(folder, tmp_path):
    plan = plan_batch(folder_sources(str(folder)), str(tmp_path / "out"), trim=False)
    assert all(c.new_duration == c.orig_duration and c.trim_ms == 0 and c.added_ms == 0 for c in plan.clips)
    assert all(c.video_start_s == 0.0 for c in plan.clips)
    metrics = {m.key: m for m in before_after(plan)}
    assert metrics["duration"].after == metrics["duration"].before
    assert metrics["lead"].after == pytest.approx(metrics["lead"].before) and metrics["lead"].reference is None
    written = apply_plan(plan)
    assert [sf.info(p).duration for p in written] == pytest.approx([c.orig_duration for c in plan.clips])
    record = json.loads((tmp_path / "out" / SIDECAR_NAME).read_text())
    assert record["trimmed"] is False and all(e["lead_trim_s"] == 0.0 for e in record["clips"])
    assert record["padded"] is False and all(e["lead_pad_s"] == 0.0 == e["tail_pad_s"] for e in record["clips"])
    measured = before_after(plan, measure_written(written, plan.method))      # joined by the written names
    assert len(measured[0].after) == 3


def test_the_record_gives_the_gain_really_applied_when_apply_trims_differently(folder, tmp_path):
    plan = plan_batch([str(folder / "a_hap_f.wav")], str(tmp_path / "out"), method=NormalizationMethod.RMS)
    (written,) = apply_plan(plan, trim=False)
    data, rate = sf.read(written)
    (entry,) = json.loads((tmp_path / "out" / SIDECAR_NAME).read_text())["clips"]
    original, _ = sf.read(folder / "a_hap_f.wav")
    really = 20 * np.log10(np.sqrt(np.mean(data ** 2)) / np.sqrt(np.mean(original ** 2)))
    assert entry["gain_db"] == pytest.approx(really, abs=0.01)
    assert abs(entry["gain_db"] - plan.clips[0].gain_db) > 2.5        # not the trimmed clip's gain (~3 dB more)


def test_apply_refuses_an_output_folder_that_holds_a_video(folder):
    sources = folder_sources(str(folder))
    with pytest.raises(ValueError, match="output folder is the input folder"):
        apply_plan(plan_batch(sources[1:2], str(folder)))


def test_apply_can_be_stopped_and_leaves_no_record(folder, tmp_path):
    plan = plan_batch(folder_sources(str(folder)), str(tmp_path / "out"))
    asked = []
    with pytest.raises(CalibrationCancelled, match="Stopped after 1 of 3 clips"):
        apply_plan(plan, should_stop=lambda: asked.append(1) or len(asked) > 1)
    left = sorted(f.name for f in (tmp_path / "out").iterdir())
    assert left == ["a_hap_f.wav"] and not any(n.endswith(".part") for n in left)


def test_apply_checks_the_disk_has_room_first(folder, tmp_path, monkeypatch):
    plan = plan_batch(folder_sources(str(folder)), str(tmp_path / "out"))
    monkeypatch.setattr(shutil, "disk_usage", lambda path: shutil._ntuple_diskusage(10**9, 10**9 - 1000, 1000))
    with pytest.raises(ValueError, match="Not enough free disk space"):
        apply_plan(plan)
    assert not any((tmp_path / "out").iterdir())


def test_a_video_already_copied_is_not_copied_again(folder, tmp_path):
    src, dst = str(folder / "b_sad_m.mkv"), str(tmp_path / "copy.mkv")
    assert copy_unchanged(src, dst) is True and _digest(dst) == _digest(src)
    assert copy_unchanged(src, dst) is False


def test_an_old_record_without_videos_still_reads(tmp_path):
    (tmp_path / SIDECAR_NAME).write_text(json.dumps({"method": "rms", "clips": [
        {"file": "x_hap_f.wav", "source": "/a/x_hap_f.wav", "duration_s": 1.25}]}))
    (clip,) = read_calibration(str(tmp_path)).values()
    assert (clip.file, clip.duration_s, clip.video) == ("x_hap_f.wav", 1.25, "")
    (tmp_path / SIDECAR_NAME).write_text("{ not json")
    assert read_calibration(str(tmp_path)) == {}
