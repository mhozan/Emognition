# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Writing small videos from numpy frames: for tests, the self-check, sync clips.

The frames are piped to ffmpeg as raw pixels; a sound track, if any, is written
to a temporary sound file beside the output first. The codecs are ones every
ffmpeg build has, chosen by the output's extension:

======  ========================  ==============
ext     picture                   sound
======  ========================  ==============
.mkv    FFV1, lossless RGB         16-bit PCM
.mov    MPEG-4 part 2              16-bit PCM
.avi    MPEG-4 part 2              16-bit PCM
.mp4    MPEG-4 part 2              AAC
======  ========================  ==============

FFV1 in ``.mkv`` gives back every pixel exactly, so a frame can carry its own
number (e.g. as its grey level) and a test can check which frame it got.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable, Sequence

import numpy as np

from .ffmpeg import VideoError, last_line, run

_CODECS = {
    ".mkv": (["-c:v", "ffv1", "-pix_fmt", "bgr0"], ["-c:a", "pcm_s16le"]),
    ".mov": (["-c:v", "mpeg4", "-q:v", "2"], ["-c:a", "pcm_s16le"]),
    ".avi": (["-c:v", "mpeg4", "-q:v", "2"], ["-c:a", "pcm_s16le"]),
    ".mp4": (["-c:v", "mpeg4", "-q:v", "2"], ["-c:a", "aac", "-b:a", "128k"]),
}


def grey_frames(n: int, width: int = 64, height: int = 36, step: int = 10) -> np.ndarray:
    """*n* frames, frame k filled with grey level ``step * k``: each says its own number."""
    levels = (np.arange(n, dtype=np.int64) * step % 256).astype(np.uint8)
    return np.broadcast_to(levels[:, None, None, None], (n, height, width, 3)).copy()


def write_clip(
    path: str,
    frames: np.ndarray,
    fps: float,
    *,
    audio: np.ndarray | None = None,
    rate: int = 48000,
    audio_delay_s: float = 0.0,
    drop: Iterable[int] = (),
    extra: Sequence[str] = (),
) -> str:
    """Write *frames* (uint8, ``(n, height, width, 3)``, RGB) as a video at *path*.

    Args:
        fps: The frame rate the frames are written at.
        audio: Samples for a sound track (``(n,)`` or ``(n, channels)``, -1..1).
        rate: The sound's sample rate.
        audio_delay_s: Start the sound track this long after the first frame
            (the file says so; the samples are unchanged).
        drop: Frame numbers left out, keeping the others' times: a variable
            frame rate.
        extra: More ffmpeg output options (e.g. ``["-bf", "2"]`` for B-frames).

    Returns:
        *path*.

    Raises:
        ValueError: for an extension it has no codecs for.
        VideoError: if ffmpeg fails.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext not in _CODECS:
        raise ValueError(f"no test codecs for {ext} (use one of {', '.join(_CODECS)})")
    frames = np.ascontiguousarray(frames, dtype=np.uint8)
    n, height, width, _ = frames.shape
    video_codec, audio_codec = _CODECS[ext]
    args = ["-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-framerate", f"{fps}",
            "-i", "pipe:0"]
    sound_file = None
    try:
        if audio is not None:
            import soundfile as sf

            handle, sound_file = tempfile.mkstemp(suffix=".wav", dir=os.path.dirname(os.path.abspath(path)))
            os.close(handle)
            sf.write(sound_file, np.asarray(audio, dtype=np.float32), rate, subtype="FLOAT")
            if audio_delay_s:
                args += ["-itsoffset", f"{audio_delay_s}"]
            args += ["-i", sound_file]
        dropped = sorted(set(drop))
        if dropped:
            keep = "+".join(f"eq(n\\,{k})" for k in dropped)
            args += ["-vf", f"select='not({keep})'", "-fps_mode", "passthrough"]
        args += ["-map", "0:v:0", *video_codec]
        if audio is not None:
            args += ["-map", "1:a:0", *audio_codec]
        args += [*extra, path]
        result = run(args, input=frames.tobytes())
        if result.returncode != 0:
            raise VideoError(f"Could not write the test clip {os.path.basename(path)}: {last_line(result.stderr)}")
    finally:
        if sound_file is not None and os.path.exists(sound_file):
            os.remove(sound_file)
    return path
