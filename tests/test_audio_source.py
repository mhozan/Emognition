# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""One way to read a stimulus's sound, and the one rule for where it belongs in its video."""

from __future__ import annotations

import os

import numpy as np
import pytest
import soundfile as sf

from emognition.audio import (
    PAIR_TOLERANCE_S,
    SoundRecord,
    average_rms,
    lag_between,
    plan_batch,
    read_audio,
    speech_span,
    where_sound_starts,
)
from emognition.audio.analysis import quick_check
from emognition.video.synth import grey_frames, write_clip

ASSETS_AUDIO = os.path.join(os.path.dirname(__file__), os.pardir, "assets", "audio")
RATE = 48000


def _speech_like(lead=0.3, speech=0.6, tail=0.3, rate=RATE) -> np.ndarray:
    """Silence, a 220 Hz burst, silence (mono, float32)."""
    t = np.arange(int(speech * rate)) / rate
    burst = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.concatenate([np.zeros(int(lead * rate), np.float32), burst, np.zeros(int(tail * rate), np.float32)])


def _video_with_sound(path, sound) -> str:
    n_frames = int(round(len(sound) / RATE * 25))
    return write_clip(str(path), grey_frames(n_frames), 25, audio=sound)


# -- reading ----------------------------------------------------------------------

@pytest.mark.parametrize("dtype, always_2d", [("float64", False), ("float32", True), ("float64", True)])
def test_a_sound_file_is_read_exactly_as_before(dtype, always_2d):
    clip = os.path.join(ASSETS_AUDIO, sorted(f for f in os.listdir(ASSETS_AUDIO) if f.endswith(".wav"))[0])
    ours, rate = read_audio(clip, dtype=dtype, always_2d=always_2d)
    theirs, their_rate = sf.read(clip, dtype=dtype, always_2d=always_2d)
    assert rate == their_rate and ours.dtype == theirs.dtype and np.array_equal(ours, theirs)


def test_a_videos_sound_reads_like_a_sound_file(tmp_path):
    path = _video_with_sound(tmp_path / "x_hap_f.mkv", _speech_like())
    mono, rate = read_audio(path)
    assert rate == RATE and mono.ndim == 1 and mono.dtype == np.float64
    both, _ = read_audio(path, dtype="float32", always_2d=True)
    assert both.shape == (mono.size, 1) and both.dtype == np.float32


def test_every_measurement_works_on_a_videos_sound(tmp_path):
    sound = _speech_like()
    video = _video_with_sound(tmp_path / "x_hap_f.mkv", sound)
    wav = tmp_path / "x_hap_f.wav"
    sf.write(wav, sound, RATE, subtype="PCM_16")

    stats = quick_check(video)
    assert (stats.rate, stats.channels) == (RATE, 1) and stats.duration == pytest.approx(1.2, abs=1e-3)
    onset, offset = speech_span(video)
    assert onset == pytest.approx(0.3, abs=0.02) and offset == pytest.approx(0.9, abs=0.02)
    assert (onset, offset) == speech_span(str(wav))
    assert average_rms([video]) == pytest.approx(average_rms([str(wav)]), rel=1e-4)
    plan = plan_batch([video], str(tmp_path / "out"))
    assert plan.clips[0].onset_s == pytest.approx(onset) and plan.clips[0].rate == RATE


# -- where a separate sound file belongs ----------------------------------------------

def test_an_untouched_pair_starts_together():
    assert where_sound_starts(3.8705, 3.8705).start_s == 0.0
    near = where_sound_starts(3.8705, 3.8705 + PAIR_TOLERANCE_S - 0.001)
    assert near.ok and near.start_s == 0.0


def test_a_videos_own_sound_is_always_in_place():
    assert where_sound_starts(1.0, 9.0, sound_in_video=True).ok


def test_lengths_that_differ_with_nothing_to_explain_them_are_refused():
    placement = where_sound_starts(1.70, 3.87, sound_name="x.wav", video_name="x.mp4")
    assert not placement.ok
    assert "x.wav lasts 1.70 s but x.mp4 lasts 3.87 s" in placement.problem
    assert "no calibration.json" in placement.problem


def test_a_calibration_record_places_a_trimmed_sound_while_it_still_matches():
    record = SoundRecord(duration_s=1.70, video_start_s=0.91, video_duration_s=3.8705)
    assert where_sound_starts(1.70, 3.8705, record=record).start_s == 0.91
    edited = where_sound_starts(1.75, 3.8705, record=record, sound_name="x.wav")
    assert not edited.ok and "x.wav is not the file calibration wrote" in edited.problem
    swapped = where_sound_starts(1.70, 3.30, record=record, video_name="x.mp4")
    assert not swapped.ok and "x.mp4 is not the video calibration saw" in swapped.problem


# -- how far apart two recordings of one sound are ------------------------------------

def test_lag_between_finds_a_one_frame_delay():
    """The RAVDESS case: the video's own track is 1600 samples (33.3 ms) behind the .wav."""
    rng = np.random.default_rng(1)
    sound = _speech_like() + 0.01 * rng.standard_normal(int(1.2 * RATE)).astype(np.float32)
    late = np.concatenate([np.zeros(1600, np.float32), sound])[: sound.size]
    lag, similarity = lag_between(sound, RATE, late, RATE)
    assert lag == pytest.approx(1600 / RATE, abs=0.0002) and similarity > 0.95
    early, _ = lag_between(late, RATE, sound, RATE)
    assert early == pytest.approx(-1600 / RATE, abs=0.0002)
    resampled = np.interp(np.arange(int(sound.size * 44100 / RATE)) * RATE / 44100, np.arange(sound.size), late)
    assert lag_between(sound, RATE, resampled, 44100)[0] == pytest.approx(1600 / RATE, abs=0.0005)
    assert lag_between(np.zeros(RATE), RATE, sound, RATE) is None
    assert lag_between(sound[:100], RATE, sound[:100], RATE) is None
