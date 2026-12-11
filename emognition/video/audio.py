# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The sound inside a video, on the video's own clock.

A video's sound track need not start with its picture: a container may begin
it a little after the first frame (or a little before). Read naively, ffmpeg
hands over the samples from the track's first one, so a track that starts
100 ms late would come back 100 ms *early* against the picture -- exactly the
error audiovisual stimuli can't afford.

So the samples are moved onto the video's clock: sample 0 is the instant of the
first frame. A late track gets silence in front (it was silent then); a track
that starts early loses what came before the first frame. The samples
themselves are never resampled or filtered.

What this cannot see: a delay *inside* the samples that the file doesn't
declare. Compressed audio (AAC) begins with a short stretch the encoder adds;
well-made files say how long it is and players skip it, but some don't -- the
RAVDESS videos' own sound is one frame (33 ms) behind the separately published
recordings. Only a comparison with such a recording shows it.
"""

from __future__ import annotations

import os
import re

import numpy as np

from .ffmpeg import VideoError, last_line, run
from .probe import probe

# The first decoded block of sound, as ffmpeg's ashowinfo filter describes it.
_FIRST_BLOCK = re.compile(r"Parsed_ashowinfo.*?\bn:0 .*?pts_time:(-?[\d.e+-]+).*?channels:(\d+).*?rate:(\d+)")


def read_audio(path: str) -> tuple[np.ndarray, int]:
    """The sound of the video at *path*: float32 samples ``(n, channels)`` and their rate.

    Sample 0 is the video's first frame (see the module docstring).

    Raises:
        VideoError: if the file can't be read, or has no picture or no sound.
    """
    info = probe(path)
    name = os.path.basename(path)
    if not info.has_audio:
        raise VideoError(f"{name} has no sound track.")
    result = run(["-nostdin", "-hide_banner", "-loglevel", "info", "-nostats", "-i", path,
                  "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", "ashowinfo", "-f", "f32le", "pipe:1"])
    stderr = result.stderr.decode("utf-8", "replace")
    first = _FIRST_BLOCK.search(stderr)
    if result.returncode != 0 or first is None:
        raise VideoError(f"Cannot read the sound of {name}: {last_line(result.stderr)}")
    start_s, channels, rate = float(first.group(1)), int(first.group(2)), int(first.group(3))
    samples = np.frombuffer(result.stdout, dtype="<f4")
    samples = samples[: samples.size - samples.size % channels].reshape(-1, channels)
    return on_video_clock(samples, rate, start_s - info.first_frame_s), rate


def on_video_clock(samples: np.ndarray, rate: int, offset_s: float) -> np.ndarray:
    """*samples* moved so that sample 0 is the first frame (a writable float32 copy).

    *offset_s* is when the track starts, in seconds after the first frame:
    positive -> that much silence goes in front; negative -> that much is cut.
    """
    shift = round(offset_s * rate)
    if shift > 0:
        pad = np.zeros((shift, samples.shape[1]), dtype=np.float32)
        return np.concatenate([pad, samples]).astype(np.float32, copy=False)
    return np.array(samples[-shift:], dtype=np.float32)


def extract_audio(path: str, wav_path: str, *, subtype: str = "FLOAT") -> str:
    """Write the sound of the video at *path* to *wav_path*; return *wav_path*.

    The file holds exactly what :func:`read_audio` returns (32-bit float by
    default, so nothing is rounded), for programs that read sound files only.
    """
    import soundfile as sf

    samples, rate = read_audio(path)
    sf.write(wav_path, samples, rate, subtype=subtype)
    return wav_path
