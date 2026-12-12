# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""What each trial plays, settled before the window opens (emognition/playlist.py).

The folder used here holds the three shapes a stimulus can take: a sound file
alone (a_hap_f), a sound file with its video (b_sad_m), and a video whose sound
is its own track (c_ang_f). Also: the session's settings, log and reports that
carry how stimuli were presented.
"""

from __future__ import annotations

import csv
import json
import os

import numpy as np
import pytest
import soundfile as sf

from emognition import app
from emognition.audio import NormalizationMethod, apply_plan, folder_sources, plan_batch, read_calibration
from emognition.config import ExperimentSettings
from emognition.core import Emotion, Response
from emognition.core.databases import read_dataset_description, source_line
from emognition.core.playback import Modality, Playback
from emognition.naming import scan_stimuli
from emognition.playlist import (
    PlaylistProblem,
    media_record,
    plan_playlist,
    presentable,
    resolve_modality,
    same_media,
)
from emognition.reports import write_csv_report
from emognition.video import probe
from emognition.video.synth import grey_frames, write_clip

RATE = 48000
FPS = 25


def _speech(lead=0.4, speech=0.4, tail=0.4, level=0.05) -> np.ndarray:
    t = np.arange(int(speech * RATE)) / RATE
    burst = (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.concatenate([np.zeros(int(lead * RATE), np.float32), burst, np.zeros(int(tail * RATE), np.float32)])


@pytest.fixture
def folder(tmp_path):
    """a_hap_f.wav; b_sad_m.wav + b_sad_m.mkv; c_ang_f.mkv (sound in the video)."""
    src = tmp_path / "in"
    src.mkdir()
    sound = _speech()
    frames = grey_frames(int(round(sound.size / RATE * FPS)))        # 1.2 s, as long as the sound
    sf.write(src / "a_hap_f.wav", _speech(level=0.2), RATE, subtype="PCM_16")
    sf.write(src / "b_sad_m.wav", sound, RATE, subtype="PCM_16")
    write_clip(str(src / "b_sad_m.mkv"), frames, FPS, audio=sound)
    write_clip(str(src / "c_ang_f.mkv"), frames, FPS, audio=_speech(lead=0.5, level=0.1))
    return src


def _by_name(stimuli):
    return {s.filename: s for s in stimuli}


# -- which stimuli, presented how ----------------------------------------------


def test_auto_means_sound_and_picture_when_anything_has_a_video(folder):
    stimuli = scan_stimuli(str(folder))
    assert resolve_modality("auto", stimuli) is Modality.AV
    sounds_only = [s for s in stimuli if not s.has_video]
    assert resolve_modality("auto", sounds_only) is Modality.AUDIO
    assert resolve_modality("video", sounds_only) is Modality.VIDEO      # asked for: kept


def test_sound_only_keeps_every_stimulus_without_its_picture(folder):
    kept, left_out = presentable(scan_stimuli(str(folder)), Modality.AUDIO)
    assert [(s.filename, s.video) for s in kept] == [
        ("a_hap_f.wav", ""), ("b_sad_m.wav", ""), ("c_ang_f.mkv", "")]
    assert left_out == {}


@pytest.mark.parametrize("modality", [Modality.AV, Modality.VIDEO])
def test_a_picture_leaves_out_the_stimuli_without_one_and_counts_them(folder, modality):
    kept, left_out = presentable(scan_stimuli(str(folder)), modality)
    assert [s.filename for s in kept] == ["b_sad_m.wav", "c_ang_f.mkv"]
    assert left_out == {"no video": 1}


# -- what each trial plays -------------------------------------------------------


def test_sound_files_only_take_the_old_path_untouched(folder, tmp_path):
    stimuli = [s for s in scan_stimuli(str(folder)) if not s.has_video]
    assert plan_playlist(stimuli, Modality.AUDIO, workdir=str(tmp_path)) is None


def test_sound_only_plays_a_videos_own_track_written_out(folder, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.AUDIO)
    plays = plan_playlist(trials, Modality.AUDIO, workdir=str(work))
    assert [os.path.basename(p.sound) for p in plays] == ["a_hap_f.wav", "b_sad_m.wav", "c_ang_f.wav"]
    assert not any(p.video for p in plays)
    assert os.path.dirname(plays[2].sound) == str(work)                   # the copy, not the folder
    assert plays[2].duration_s == pytest.approx(sf.info(plays[2].sound).duration)
    assert plays[0].duration_s == pytest.approx(sf.info(folder / "a_hap_f.wav").duration)


def test_sound_and_picture_place_each_sound_in_its_video(folder, tmp_path):
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.AV)
    pair, own = plan_playlist(trials, Modality.AV, workdir=str(tmp_path))
    assert pair == Playback(sound=str(folder / "b_sad_m.wav"), video=str(folder / "b_sad_m.mkv"),
                            video_start_s=0.0, duration_s=pytest.approx(1.2))
    assert os.path.basename(own.sound) == "c_ang_f.wav" and own.video == str(folder / "c_ang_f.mkv")
    # Its own track (1.3 s) outlasts the picture (1.2 s): the trial lasts as long as the
    # sound, as every trial does, and the last frame stays up.
    assert own.video_start_s == 0.0 and own.duration_s == pytest.approx(1.3, abs=0.03)


def test_picture_only_plays_no_sound_and_lasts_as_long_as_the_stimulus(folder, tmp_path):
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.VIDEO)
    pair, own = plan_playlist(trials, Modality.VIDEO, workdir=str(tmp_path))
    assert pair.sound == "" and own.sound == ""
    assert pair.duration_s == pytest.approx(1.2)                          # the sound file's length
    assert own.duration_s == pytest.approx(probe(str(folder / "c_ang_f.mkv")).duration)
    assert os.listdir(tmp_path) == ["in"]                                 # nothing written out


def test_a_trimmed_sound_beside_its_full_video_is_refused_by_name(folder, tmp_path):
    sf.write(folder / "b_sad_m.wav", _speech(lead=0.1, tail=0.1), RATE, subtype="PCM_16")   # 0.6 s
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.AV)
    with pytest.raises(PlaylistProblem, match="b_sad_m") as caught:
        plan_playlist(trials, Modality.AV, workdir=str(tmp_path))
    assert len(caught.value.problems) == 1


def test_a_calibrated_folder_starts_each_sound_where_its_record_says(folder, tmp_path):
    out = tmp_path / "out"
    apply_plan(plan_batch(folder_sources(str(folder)), str(out), method=NormalizationMethod.RMS))
    records = read_calibration(str(out))
    trials, _ = presentable(scan_stimuli(str(out)), Modality.AV)
    plays = {os.path.basename(p.video): p
             for p in plan_playlist(trials, Modality.AV, workdir=str(tmp_path), records=records)}
    for name, clip in ((n, records[n]) for n in ("b_sad_m.wav", "c_ang_f.wav")):
        play = plays[clip.video]
        assert play.video_start_s == pytest.approx(clip.video_start_s) and play.video_start_s > 0.2
        assert play.duration_s == pytest.approx(clip.duration_s)
        assert os.path.basename(play.sound) == name                       # the calibrated sound


def test_a_video_ffmpeg_cannot_read_is_named_before_the_session(folder, tmp_path):
    (folder / "c_ang_f.mkv").write_bytes(b"not a video")
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.AV)
    with pytest.raises(PlaylistProblem, match="c_ang_f.mkv"):
        plan_playlist(trials, Modality.AV, workdir=str(tmp_path))


def test_media_records_say_when_a_resume_would_play_something_else():
    play = Playback(sound="/c/x.wav", video="/c/x.mp4", video_start_s=0.4, duration_s=1.5)
    saved = json.loads(json.dumps(media_record(play)))                   # as the log keeps it
    assert same_media(saved, play)
    assert same_media(saved, Playback(sound="/moved/x.wav", video="/moved/x.mp4",
                                      video_start_s=0.4005, duration_s=1.5))
    assert not same_media(saved, Playback(sound="/c/x.wav", video="/c/x.mp4", video_start_s=0.3, duration_s=1.5))
    assert not same_media(saved, Playback(sound="/c/x.wav", video="/c/y.mp4", video_start_s=0.4, duration_s=1.5))


def test_a_resume_refuses_a_stimulus_calibrated_again_in_between(folder, tmp_path):
    trials, _ = presentable(scan_stimuli(str(folder)), Modality.AV)
    plays = app._plan_playbacks(trials, Modality.AV, str(folder), str(tmp_path))
    saved = [media_record(p) for p in plays]
    assert app._plan_playbacks(trials, Modality.AV, str(folder), str(tmp_path), saved) is not None
    saved[0]["video_start_s"] = 0.25
    with pytest.raises(ValueError, match="Cannot resume: b_sad_m.wav"):
        app._plan_playbacks(trials, Modality.AV, str(folder), str(tmp_path), saved)


# -- settings, command line, reports ------------------------------------------------


def test_the_command_line_takes_the_folder_by_either_name_and_the_new_options():
    parser = app.build_parser()
    assert parser.parse_args(["--audio-dir=/clips"]).audio_dir == "/clips"
    args = parser.parse_args(["--stimulus-dir=/faces", "--modality", "video", "--av-offset-ms=-12.5"])
    assert (args.audio_dir, args.modality, args.av_offset_ms) == ("/faces", "video", -12.5)
    assert parser.parse_args([]).modality == "auto"
    with pytest.raises(SystemExit):
        parser.parse_args(["--av-offset-ms=1500"])


def test_settings_pass_modality_and_offset_only_when_set():
    argv = ExperimentSettings().to_argv()
    assert not any(a.startswith(("--modality", "--av-offset-ms")) for a in argv)
    s = ExperimentSettings(audio_dir="/faces", modality="av", av_offset_ms=20.0)
    args = app.build_parser().parse_args(s.to_argv())
    assert (args.audio_dir, args.modality, args.av_offset_ms) == ("/faces", "av", 20.0)


def test_the_presentation_row_says_what_was_left_out():
    assert app._presentation_label(Modality.AUDIO, {}) == "Sound only"
    assert app._presentation_label(Modality.AV, {"no video": 3}) == "Sound and picture (left out: 3 with no video)"


def test_a_folder_says_where_its_stimuli_came_from(tmp_path):
    assert read_dataset_description(str(tmp_path)) == {} and source_line({}) == ""
    (tmp_path / "dataset_description.json").write_text(json.dumps({
        "Name": "RAVDESS (renamed for Emognition)", "License": "CC-BY-NC-SA-4.0",
        "ReferencesAndLinks": ["https://zenodo.org/records/1188976", "https://doi.org/10.5281/zenodo.1188976"]}))
    assert source_line(read_dataset_description(str(tmp_path))) == (
        "RAVDESS (renamed for Emognition) · CC-BY-NC-SA-4.0 · https://doi.org/10.5281/zenodo.1188976")
    (tmp_path / "dataset_description.json").write_text("{ torn")
    assert read_dataset_description(str(tmp_path)) == {}                 # never stops a session


def test_the_trial_csv_ends_with_the_video_columns(folder, tmp_path):
    stim = _by_name(scan_stimuli(str(folder)))["b_sad_m.wav"]
    responses = [Response(stim, Emotion.SAD, 1.6, 0.4, modality="av", video_late_start_ms=0.1234),
                 Response(_by_name(scan_stimuli(str(folder)))["a_hap_f.wav"], Emotion.HAPPY, 1.2, 0.2)]
    path, _summary = write_csv_report(responses, str(tmp_path / "r.csv"))
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0])[-4:] == ["video_file", "modality", "video_late_start_ms", "answered_with"]
    assert (rows[0]["video_file"], rows[0]["modality"], rows[0]["video_late_start_ms"]) == (
        "b_sad_m.mkv", "av", "0.123")
    assert (rows[1]["video_file"], rows[1]["modality"], rows[1]["video_late_start_ms"]) == ("", "audio", "")
