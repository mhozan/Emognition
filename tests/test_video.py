# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The video package: what a file holds, and its sound on the picture's clock.

The parsers are tested on ffmpeg's own text; the rest on small videos written
here with the bundled ffmpeg (FFV1 in .mkv is lossless, so samples and pixels
come back exactly).
"""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest
import soundfile as sf

from emognition.video import VideoError, extract_audio, probe, read_audio
from emognition.video.ffmpeg import ffmpeg_version, live_processes
from emognition.video.probe import parse_banner, parse_framecrc, video_info
from emognition.video.synth import grey_frames, write_clip

RATE = 48000


def _tone(seconds: float, freq: float = 440.0, channels: int = 1) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    wave = (0.25 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return wave if channels == 1 else np.stack([wave, -wave], axis=1)


def _pcm16(x: np.ndarray) -> np.ndarray:
    """*x* as ffmpeg stores it in 16-bit PCM (the .mkv test clips' sound): x * 2^15, rounded."""
    return np.clip(np.round(x * 32768.0), -32768, 32767).astype(np.float32) / 32768.0


# -- ffmpeg's own text ---------------------------------------------------------------

_FRAMECRC_BFRAMES = """\
#software: Lavf61.1.100
#tb 0: 1/12800
#media_type 0: video
#codec_id 0: mpeg4
#dimensions 0: 64x36
#sar 0: 1/1
0,       -512,          0,      512,     1708, 0x2dfac940
0,          0,       1536,      512,      900, 0x00000001
0,        512,        512,      512,      100, 0x00000002, F=0x0
0,       1024,       1024,      512,      100, 0x00000003, F=0x0
"""


def test_framecrc_lists_frames_in_showing_order():
    listing = parse_framecrc(_FRAMECRC_BFRAMES)
    assert listing.time_base == Fraction(1, 12800)
    assert (listing.width, listing.height, listing.sar) == (64, 36, Fraction(1))
    assert [pts for pts, _ in listing.frames] == [0, 512, 1024, 1536]    # decoding order differs


# The end of a RAVDESS video's listing: its last frame lies outside the MP4's
# edit list, flagged discard (F=0x4); the decoder never outputs it.
_FRAMECRC_DISCARD = """\
#tb 0: 1/30000
#dimensions 0: 1280x720
#sar 0: 1/1
0,      -1001,          0,     1001,   102527, 0x8f4ecf9d
0,          0,       3003,     1001,    44777, 0xca8af690, F=0x0
0,       1001,       1001,     1001,    19362, 0x1df59132, F=0x0
0,       2002,       2002,     1001,    23184, 0xcb73fa14, F=0x0
0,       3003,       4004,     1001,    53817, 0x7529745f, F=0x4
"""


def test_frames_outside_the_edit_list_are_not_counted():
    info = video_info("x.mp4", parse_framecrc(_FRAMECRC_DISCARD), parse_banner(""))
    assert info.n_frames == 4 and info.frame_times[-1] == pytest.approx(3003 / 30000)
    assert info.duration == pytest.approx(4 * 1001 / 30000)       # not 5 frames


_BANNER = """\
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':
  Duration: 00:00:03.87, start: 0.000000, bitrate: 10154 kb/s
  Stream #0:0[0x1](eng): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), 1280x720 [SAR 1:1 DAR 16:9], 9891 kb/s, 29.97 fps, 29.97 tbr, 30k tbn (default)
      Side data:
        displaymatrix: rotation of -90.00 degrees
  Stream #0:1[0x2](eng): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, 5.1, fltp, 189 kb/s (default)
  Stream #0:2[0x3](und): Video: mjpeg (Baseline), yuvj420p, 300x300, 90k tbn (attached pic)
"""


def test_the_banner_gives_codec_rotation_and_sound_format():
    banner = parse_banner(_BANNER)
    assert banner == {"video_codec": "h264", "rotation": 270, "has_audio": True,
                      "audio_codec": "aac", "audio_rate": 48000, "audio_channels": 6}
    assert parse_banner("  Stream #0:0: Video: ffv1 (FFV1), 64x36\n")["has_audio"] is False


def test_display_shape_takes_pixel_shape_and_rotation_into_account():
    listing = parse_framecrc(_FRAMECRC_BFRAMES.replace("#sar 0: 1/1", "#sar 0: 2/1"))
    upright = video_info("x.mp4", listing, parse_banner("  Stream #0:0: Video: mpeg4, 64x36\n"))
    assert upright.display_aspect == pytest.approx(64 * 2 / 36)
    assert upright.frame_times == pytest.approx((0, 0.04, 0.08, 0.12))
    assert upright.duration == pytest.approx(0.16) and upright.n_frames == 4
    turned = video_info("x.mp4", listing, parse_banner(_BANNER))
    assert turned.rotation == 270 and turned.display_aspect == pytest.approx(36 / 128)
    with pytest.raises(VideoError, match="no picture"):
        video_info("x.mp4", parse_framecrc("#tb 0: 1/1000\n"), parse_banner(""))


# -- real files ---------------------------------------------------------------------

def test_probe_reads_size_frame_times_and_the_sound_track(tmp_path):
    path = write_clip(str(tmp_path / "clip.mkv"), grey_frames(10), 25, audio=_tone(0.4, channels=2))
    info = probe(path)
    assert (info.codec, info.width, info.height, info.n_frames) == ("ffv1", 64, 36, 10)
    assert info.frame_times == pytest.approx([k / 25 for k in range(10)])
    assert info.duration == pytest.approx(0.4) and info.fps == pytest.approx(25)
    assert info.display_aspect == pytest.approx(64 / 36) and info.rotation == 0
    assert (info.has_audio, info.audio_codec, info.audio_rate, info.audio_channels) == (True, "pcm_s16le", RATE, 2)
    assert info.summary() == "64×36 · 25.00 fps"
    assert probe(path) is info                                    # asked again: remembered
    write_clip(path, grey_frames(5), 25)                          # the file changed: read again
    assert probe(path).n_frames == 5 and not probe(path).has_audio


def test_a_variable_frame_rate_and_reordered_frames_keep_their_own_times(tmp_path):
    gaps = probe(write_clip(str(tmp_path / "vfr.mkv"), grey_frames(10), 25, drop=(3, 7)))
    assert gaps.n_frames == 8
    assert gaps.frame_times == pytest.approx([0, 0.04, 0.08, 0.16, 0.2, 0.24, 0.32, 0.36])
    bframes = probe(write_clip(str(tmp_path / "b.mov"), grey_frames(12), 25, extra=["-bf", "2"]))
    assert bframes.frame_times == pytest.approx([k / 25 for k in range(12)])


def test_read_audio_gives_the_samples_exactly(tmp_path):
    tone = _tone(0.4, channels=2)
    path = write_clip(str(tmp_path / "clip.mkv"), grey_frames(10), 25, audio=tone)
    samples, rate = read_audio(path)
    assert rate == RATE and samples.dtype == np.float32 and samples.shape == tone.shape
    assert np.allclose(samples, _pcm16(tone), atol=1e-6)
    samples[0, 0] = 1.0                                           # a writable copy


def test_a_late_sound_track_is_put_back_where_it_belongs(tmp_path):
    """Read naively, a track starting 0.1 s after the first frame would play 0.1 s early."""
    tone = _tone(0.3)
    path = write_clip(str(tmp_path / "late.mkv"), grey_frames(10), 25, audio=tone, audio_delay_s=0.1)
    samples, _ = read_audio(path)
    lead = int(0.1 * RATE)
    assert samples.shape == (lead + tone.size, 1)
    assert not samples[:lead].any()                               # silent until it starts
    assert np.allclose(samples[lead:, 0], _pcm16(tone), atol=1e-6)


def test_extract_audio_writes_exactly_what_read_audio_gives(tmp_path):
    path = write_clip(str(tmp_path / "a clip é.mkv"), grey_frames(10), 25, audio=_tone(0.4))
    wav = extract_audio(path, str(tmp_path / "out.wav"))
    data, rate = sf.read(wav, dtype="float32", always_2d=True)
    assert rate == RATE and np.array_equal(data, read_audio(path)[0])
    assert sf.info(wav).subtype == "FLOAT"


def test_problems_are_reported_in_plain_words(tmp_path):
    silent = write_clip(str(tmp_path / "silent.mkv"), grey_frames(4), 25)
    with pytest.raises(VideoError, match="silent.mkv has no sound track"):
        read_audio(silent)
    (tmp_path / "junk.mp4").write_bytes(b"not a video")
    with pytest.raises(VideoError, match="Cannot read junk.mp4"):
        probe(str(tmp_path / "junk.mp4"))
    with pytest.raises(VideoError, match="Cannot read gone.mp4"):
        probe(str(tmp_path / "gone.mp4"))
    with pytest.raises(ValueError, match="no test codecs"):
        write_clip(str(tmp_path / "x.webm"), grey_frames(2), 25)
    assert live_processes() == 0


def test_the_bundled_ffmpeg_runs():
    assert ffmpeg_version().startswith("ffmpeg version")


def test_a_frames_grey_level_says_its_number():
    frames = grey_frames(30, width=4, height=2)
    assert frames.shape == (30, 2, 4, 3) and frames[3].max() == frames[3].min() == 30
    assert frames[26, 0, 0, 0] == 260 % 256
