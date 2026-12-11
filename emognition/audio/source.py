# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The sound of any stimulus, from a sound file or from a video's sound track.

Every part of Emognition that measures or plays a stimulus's sound reads it
here: the Clip check, the loudness plan, the SPL tone's level, the speech
endpoints behind the speech-offset RT, the amplitude LED. So "the audio portion
of an audiovisual stimulus" works everywhere at once, and a sound file is read
exactly as before -- by libsndfile, with the same arguments.

A video's sound comes from the bundled ffmpeg (see :mod:`emognition.video`),
already placed on the picture's clock: sample 0 is the first frame.
"""

from __future__ import annotations

import numpy as np

from ..core.stimuli import is_video_name


def read_audio(path: str, *, dtype: str = "float64", always_2d: bool = False) -> tuple[np.ndarray, int]:
    """Samples and sample rate of the sound at *path*, as ``soundfile.read`` returns them.

    *dtype* and *always_2d* mean what they mean to soundfile: with
    ``always_2d=False`` a mono sound comes back one-dimensional.

    Raises:
        OSError / RuntimeError (soundfile) for an unreadable sound file;
        emognition.video.VideoError for an unreadable video or one without sound.
    """
    if not is_video_name(path):
        import soundfile as sf     # local: keeps `import emognition.audio` light

        return sf.read(path, dtype=dtype, always_2d=always_2d)
    from ..video import read_audio as read_video_sound

    samples, rate = read_video_sound(path)
    samples = samples.astype(dtype, copy=False)
    if not always_2d and samples.shape[1] == 1:
        samples = samples[:, 0]
    return samples, rate
