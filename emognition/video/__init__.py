# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Reading videos: the picture and the sound of an audiovisual stimulus.

Everything goes through the bundled ffmpeg program (see :mod:`.ffmpeg`); this
package imports no PsychoPy and no Qt, so the calibration window, the session
runner and the tests can all use it.

* :func:`probe` -- picture size, frame times, the sound track's format;
* :func:`read_audio` / :func:`extract_audio` -- the sound, on the picture's clock;
* :mod:`.synth` -- small videos written from numpy frames (tests, self-check).
"""

from .audio import extract_audio, read_audio
from .ffmpeg import VideoError, ffmpeg_exe, ffmpeg_version
from .probe import VideoInfo, probe

__all__ = [
    "VideoError",
    "VideoInfo",
    "extract_audio",
    "ffmpeg_exe",
    "ffmpeg_version",
    "probe",
    "read_audio",
]
