# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""What the Clip check shows of a stimulus's picture (emognition/audio/picture.py).

The test clips' frames each carry their own number (frame k is grey level 5k),
so which frame the strip shows at a time can be read off its pixels.
"""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from emognition.audio.analysis import check_samples, stimulus_flags
from emognition.audio.picture import lag_note, picture_preview
from emognition.audio.preprocess import ClipSource
from emognition.video.synth import grey_frames, write_clip

RATE = 48000
FPS = 25


def _noise(seconds: float, seed: int = 1) -> np.ndarray:
    """A sound with no repeats, so cross-correlation has one clear peak."""
    return (0.1 * np.random.default_rng(seed).standard_normal(int(seconds * RATE))).astype(np.float32)


def _pair(tmp_path, sound: np.ndarray, *, own: np.ndarray | None = None, delay: float = 0.0):
    """x_hap_f.wav (*sound*) beside x_hap_f.mkv (1.6 s; its own track *own*, *delay* late)."""
    wav, video = tmp_path / "x_hap_f.wav", tmp_path / "x_hap_f.mkv"
    sf.write(wav, sound, RATE, subtype="FLOAT")
    write_clip(str(video), grey_frames(40, step=5), FPS, audio=sound if own is None else own,
               audio_delay_s=delay)
    return str(wav), str(video)


def test_the_strip_is_on_the_sounds_own_clock(tmp_path):
    wav, video = _pair(tmp_path, _noise(1.2))
    preview = picture_preview(ClipSource(wav, video, start_s=0.4), 1.2, height=18)
    assert preview.frames.shape[1:] == (18, 32, 3) and preview.summary == "64×36 · 25.00 fps"
    assert preview.times[0] == pytest.approx(0.0) and preview.times[1] == pytest.approx(0.04)
    shown = [int(round(preview.frames[preview.frame_at(t)].mean())) for t in (0.0, 0.5, 1.19)]
    assert shown == [50, 110, 195]                    # frames 10, 22 and 39: 0.4 s in, as placed


def test_the_lag_line_says_how_the_videos_own_sound_lines_up(tmp_path):
    sound = _noise(1.6)
    wav, video = _pair(tmp_path, sound)
    assert lag_note(ClipSource(wav, video)) == "The video's own sound lines up with this sound file."
    wav, video = _pair(tmp_path, sound, delay=0.1)
    assert lag_note(ClipSource(wav, video)) == (
        "The video's own sound is 100 ms later than this sound file (sessions play the sound file).")


def test_a_trimmed_sound_placed_by_its_record_still_lines_up(tmp_path):
    sound = _noise(1.6)
    wav, video = _pair(tmp_path, sound)
    sf.write(wav, sound[int(0.3 * RATE):], RATE, subtype="FLOAT")              # what calibration writes
    assert lag_note(ClipSource(wav, video, start_s=0.3)) == "The video's own sound lines up with this sound file."


def test_a_different_recording_is_called_so_and_a_videos_own_sound_needs_no_line(tmp_path):
    wav, video = _pair(tmp_path, _noise(1.6, seed=1), own=_noise(1.6, seed=2))
    assert "doesn't match this sound file" in lag_note(ClipSource(wav, video))
    assert lag_note(ClipSource(video, video)) == ""
    assert lag_note(ClipSource(wav)) == ""


def test_flags_for_a_pair_out_of_step_and_a_silent_track():
    speech = check_samples(_noise(1.0), RATE)
    silent = check_samples(np.zeros(RATE, np.float32), RATE)
    assert [f.key for f in stimulus_flags(speech, problem="x.wav lasts 1.00 s but ...")] == ["pair"]
    assert [f.key for f in stimulus_flags(silent, own_track=True)] == ["silent"]
    assert stimulus_flags(silent) == [] and stimulus_flags(speech, own_track=True) == []
