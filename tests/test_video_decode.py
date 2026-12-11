# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Decoding a stretch of video, the refresh arithmetic, and the background loader.

The clips are written here with frame k's grey level 10*k (FFV1 in .mkv is
lossless), so each decoded frame says which one it is.
"""

from __future__ import annotations

import random

import numpy as np
import pytest

from emognition.video import (
    ClipLoader,
    ClipRequest,
    DecodeStopped,
    VideoError,
    budget_size,
    decode_stretch,
    filmstrip,
    fit_size,
)
from emognition.video.decode import stretch_frames
from emognition.video.ffmpeg import live_processes
from emognition.video.synth import grey_frames, write_clip
from emognition.video.timing import (
    PlaybackLog,
    frame_for_refresh,
    next_flip,
    onset_flip,
    steady_period,
    summarize,
)

FPS = 25


def _levels(clip) -> list[int]:
    return [int(round(frame.mean())) for frame in clip.frames]


@pytest.fixture
def clip(tmp_path):
    return write_clip(str(tmp_path / "grey.mkv"), grey_frames(20), FPS)


# -- decoding ------------------------------------------------------------------------

def test_a_whole_clip_comes_back_frame_for_frame(clip):
    decoded = decode_stretch(clip, 0.0, 0.8, (64, 36))
    assert decoded.complete and decoded.size == (64, 36) and decoded.frames.dtype == np.uint8
    assert _levels(decoded) == [10 * k for k in range(20)]
    assert decoded.times == pytest.approx([k / FPS for k in range(20)])
    assert live_processes() == 0


def test_a_stretch_starts_with_the_frame_already_showing(clip):
    """From 0.1 s, frame 2 (0.08-0.12 s) is on screen: it comes first, 0.02 s early."""
    decoded = decode_stretch(clip, 0.1, 0.2, (64, 36))
    assert _levels(decoded) == [20, 30, 40, 50, 60, 70]
    assert decoded.times[0] == pytest.approx(-0.02) and decoded.times[-1] == pytest.approx(0.18)
    assert decoded.frame_index_at(-1) == 0 and decoded.frame_index_at(0.0) == 0
    assert decoded.frame_index_at(0.021) == 1 and decoded.frame_index_at(9.0) == 5


def test_frames_come_scaled_and_bottom_row_first(tmp_path):
    frames = np.zeros((4, 36, 64, 3), np.uint8)
    frames[:, :18] = 200                                    # top half light, bottom half dark
    path = write_clip(str(tmp_path / "halves.mkv"), frames, FPS)
    decoded = decode_stretch(path, 0.0, 0.16, (32, 18))
    assert decoded.frames.shape == (4, 18, 32, 3)
    assert decoded.frames[0, 0].mean() < 20 and decoded.frames[0, -1].mean() > 180   # flipped for OpenGL


def test_a_stretch_late_in_a_long_clip_seeks_and_stays_exact(tmp_path):
    path = write_clip(str(tmp_path / "long.mkv"), grey_frames(60), FPS)      # 2.4 s
    decoded = decode_stretch(path, 1.5, 0.3, (64, 36))
    assert _levels(decoded) == [(10 * k) % 256 for k in range(37, 45)]
    assert decoded.times[0] == pytest.approx(37 / FPS - 1.5)


def test_reordered_frames_and_a_variable_rate_keep_their_times(tmp_path):
    bframes = write_clip(str(tmp_path / "b.mov"), grey_frames(12), FPS, extra=["-bf", "2"])
    decoded = decode_stretch(bframes, 0.0, 0.48, (64, 36))
    assert [abs(level - 10 * k) <= 3 for k, level in enumerate(_levels(decoded))] == [True] * 12
    gaps = write_clip(str(tmp_path / "vfr.mkv"), grey_frames(10), FPS, drop=(3, 7))
    decoded = decode_stretch(gaps, 0.0, 0.4, (64, 36))
    assert _levels(decoded) == [0, 10, 20, 40, 50, 60, 80, 90]
    assert decoded.times == pytest.approx([0, 0.04, 0.08, 0.16, 0.2, 0.24, 0.32, 0.36])


def test_odd_sizes_and_awkward_paths_decode(tmp_path):
    path = write_clip(str(tmp_path / "un clip été.mkv"), grey_frames(5, width=33, height=19), FPS)
    decoded = decode_stretch(path, 0.0, 0.2, (33, 19))
    assert decoded.frames.shape == (5, 19, 33, 3) and _levels(decoded) == [0, 10, 20, 30, 40]


def test_a_decode_can_be_stopped_and_a_broken_file_is_reported(clip, tmp_path):
    with pytest.raises(DecodeStopped):
        decode_stretch(clip, 0.0, 0.8, (64, 36), should_stop=lambda: True)
    data = open(clip, "rb").read()
    (tmp_path / "broken.mkv").write_bytes(data[: len(data) // 2])        # cut off half way
    try:
        half = decode_stretch(str(tmp_path / "broken.mkv"), 0.0, 0.8, (64, 36))
    except VideoError:
        pass                                                             # said plainly, or...
    else:                                                                # ...a shorter video: what is left
        assert len(half.frames) < 20 and _levels(half) == [10 * k for k in range(len(half.frames))]
    assert live_processes() == 0


def test_a_filmstrip_spreads_its_frames_over_the_clip(clip):
    strip = filmstrip(clip, 4, 18)
    assert len(strip) == 4 and strip[0].shape == (18, 32, 3)
    assert [int(round(f.mean())) for f in strip] == [0, 60, 130, 190]


# -- sizes -------------------------------------------------------------------------------

def test_sizes_fit_the_box_and_the_memory_budget():
    assert fit_size(16 / 9, (1000, 1000)) == (1000, 562)
    assert fit_size(16 / 9, (800, 300)) == (532, 300)
    assert budget_size((1280, 720), 116, 10**9) == (1280, 720)
    small = budget_size((1280, 720), 116, 192 * 2**20)
    assert small[0] * small[1] * 3 * 116 <= 192 * 2**20 and small[0] / small[1] == pytest.approx(16 / 9, rel=0.01)
    with pytest.raises(ValueError):
        fit_size(0, (10, 10))


def test_the_stretch_takes_the_frame_on_screen_at_its_start():
    times = tuple(k / FPS for k in range(10))
    assert stretch_frames(times, 0.0, 0.4) == (0, 9)
    assert stretch_frames(times, 0.1, 0.2) == (2, 7)
    assert stretch_frames(times, 0.08, 0.04) == (2, 2)
    assert stretch_frames(times, 9.0, 1.0) == (9, 9)


# -- refresh arithmetic ------------------------------------------------------------------

def _flips(period: float, n: int, jitter: float = 0.0, seed: int = 0, missed: tuple[int, ...] = ()) -> list[float]:
    rng = random.Random(seed)
    return [k * period + rng.uniform(-jitter, jitter) for k in range(n) if k not in missed]


def test_the_refresh_period_comes_from_steady_recent_refreshes():
    assert steady_period(_flips(1 / 60, 100, jitter=0.0005)) == pytest.approx(1 / 60, abs=1e-4)
    assert steady_period(_flips(1 / 144, 100, missed=(40, 41, 80))) == pytest.approx(1 / 144, abs=1e-5)
    assert steady_period(_flips(1 / 60, 10)) is None                       # too few to tell
    rng = random.Random(3)
    irregular, t = [], 0.0
    for _ in range(100):
        t += rng.uniform(0.005, 0.04)
        irregular.append(t)
    assert steady_period(irregular) is None                                 # variable refresh: run free


def test_the_next_refresh_and_the_onset_sit_on_the_grid():
    period = 1 / 60
    assert next_flip(10.0, period, 10.001) == pytest.approx(10.0 + period)
    assert next_flip(10.0, period, 10.0 + 2.5 * period) == pytest.approx(10.0 + 3 * period)
    assert next_flip(10.0, None, 12.3) == 12.3
    assert onset_flip(10.0, period, 10.2) == pytest.approx(10.0 + 12 * period)
    assert onset_flip(10.0, period, 10.0 + 12 * period) == pytest.approx(10.0 + 12 * period)
    assert onset_flip(10.0, None, 10.2) == 10.2


def _play(fps: float, hz: float, n_frames: int, jitter: float) -> list[int]:
    """The frame each refresh of a playback of *n_frames* shows, with jittery refresh times."""
    times = [k / fps for k in range(n_frames)]
    period, rng = 1 / hz, random.Random(1)
    return [frame_for_refresh(times, k * period + rng.uniform(-jitter, jitter), period)
            for k in range(int(n_frames / fps * hz))]


def test_29_97_fps_on_60_hz_gives_every_frame_two_refreshes():
    shown = _play(30000 / 1001, 60, 116, jitter=0.001)              # a RAVDESS clip: 116 frames
    holds = [shown.count(frame) for frame in sorted(set(shown))]
    assert sorted(set(shown)) == list(range(116)) and set(holds) == {2}


def test_25_fps_on_60_hz_skips_nothing_and_60_on_60_never_repeats():
    shown = _play(25, 60, 50, jitter=0.001)
    assert sorted(set(shown)) == list(range(50))
    assert {shown.count(f) for f in set(shown)} <= {2, 3}
    same = _play(60, 60, 60, jitter=0.003)
    assert same == list(range(60))


def test_the_summary_counts_late_refreshes_and_frames_never_shown():
    times = [k / 30 for k in range(30)]
    period = 1 / 60
    log = PlaybackLog(onset=100.0, period=period)
    for k in range(60):
        due = 100.0 + k * period
        flipped = due + (0.0004 if k else 0.0012) + (period if k == 30 else 0.0)
        frame = frame_for_refresh(times, k * period, period)
        if k in (30, 31):
            frame = 14                                           # frame 15 never shown
        log.note(due, flipped, frame)
    summary = summarize(log, times, 1.0)
    assert summary["late_start_ms"] == pytest.approx(1.2)
    assert summary["late_refreshes"] == 1 and summary["skipped_frames"] == 1 and summary["frames_shown"] == 29
    assert summarize(PlaybackLog(), times, 1.0)["late_start_ms"] is None


# -- the background loader ----------------------------------------------------------------

def test_a_prefetched_clip_is_decoded_once(clip, monkeypatch):
    from emognition.video import decode as decode_module, loader as loader_module

    calls = []
    real = decode_module.decode_stretch
    monkeypatch.setattr(loader_module, "decode_stretch", lambda *a, **k: calls.append(a) or real(*a, **k))
    loader = ClipLoader()
    request = ClipRequest(clip, 0.0, 0.4, (64, 36))
    loader.prefetch(request)
    loader.prefetch(request)                                     # the same: nothing new
    first = loader.take(request)
    assert _levels(first) == [10 * k for k in range(10)] and len(calls) == 1
    other = loader.take(ClipRequest(clip, 0.4, 0.4, (64, 36)))   # not prefetched: decoded now
    assert _levels(other)[0] == 100 and len(calls) == 2 and not loader.busy
    loader.close()


def test_a_failed_decode_reaches_take_and_cancel_stops_ffmpeg(clip, tmp_path):
    loader = ClipLoader()
    with pytest.raises(VideoError):
        loader.take(ClipRequest(str(tmp_path / "missing.mkv"), 0.0, 1.0, (64, 36)))
    loader.prefetch(ClipRequest(clip, 0.0, 0.8, (64, 36)))
    loader.cancel()
    assert not loader.busy and live_processes() == 0


def test_the_rt_clock_is_zeroed_at_the_scheduled_onset_from_one_reading():
    from emognition.video.timing import start_clock_at

    clock_module = pytest.importorskip("psychopy.clock")
    clock = clock_module.Clock()
    now = clock_module.getTime()
    start_clock_at(clock, now + 0.5)
    assert clock.getTime() == pytest.approx(-0.5, abs=0.01)          # half a second before onset
    assert clock.getLastResetTime() == pytest.approx(now + 0.5, abs=1e-9)


def test_the_session_summary_adds_up_the_playbacks():
    from emognition.video.timing import session_summary

    summaries = [{"late_start_ms": 0.4, "late_refreshes": 0, "skipped_frames": 0, "frames_shown": 116},
                 {"late_start_ms": 16.9, "late_refreshes": 1, "skipped_frames": 1, "frames_shown": 115,
                  "free_running": True}]
    assert session_summary(summaries, 0.012) == {
        "playbacks": 2, "late_start_ms_mean": 8.65, "late_start_ms_max": 16.9, "late_refreshes": 1,
        "skipped_frames": 1, "free_running_playbacks": 1, "av_offset_ms": 12.0}
