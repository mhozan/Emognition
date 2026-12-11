# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""What a video file holds: picture size, frame times, and its sound track.

One ffmpeg run answers everything, without decoding a single frame: with
``-c copy -f framecrc`` it lists every compressed frame of the picture (its
time, how long it lasts) on its standard output, while describing the file and
its streams on its standard error.

**Times.** Every time here is in seconds from the video's **first frame**, the
instant a player starts showing the picture. That is the clock a separate sound
file of the same name is laid on ("it starts with the first frame"), and the one
the video's own sound track is moved to (see :mod:`.audio`).

Frames are listed in decoding order, which differs from showing order when a
codec uses B-frames, so the times are sorted. A frame's own timestamp is what
counts, so a variable frame rate needs no special case.

**Frames nobody sees.** An MP4 can hold frames outside its *edit list* (the
part of the track the file says to show). ffmpeg marks such a packet *discard*
(``F=0x4`` in the listing) and its decoder drops it, so no player shows it.
They are left out here too: RAVDESS's videos each end with one, and counting it
made every clip one frame (33 ms) longer than what is shown.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from .ffmpeg import VideoError, last_line, run

# ffmpeg writes this for a frame without a presentation timestamp.
_NO_PTS = -0x8000000000000000
# AV_PKT_FLAG_DISCARD: a packet the decoder drops (outside the file's edit list).
_DISCARD = 0x4

_CHANNELS_BY_LAYOUT = {
    "mono": 1, "stereo": 2, "2.1": 3, "3.0": 3, "3.0(back)": 3, "4.0": 4, "quad": 4,
    "quad(side)": 4, "3.1": 4, "5.0": 5, "5.0(side)": 5, "4.1": 5, "5.1": 6, "5.1(side)": 6,
    "6.0": 6, "6.1": 7, "7.0": 7, "7.1": 8, "7.1(wide)": 8,
}


@dataclass(frozen=True, slots=True)
class VideoInfo:
    """One video file, as Emognition needs to know it (see the module docstring)."""

    path: str
    codec: str
    width: int                        # the frames' stored size, in pixels
    height: int
    display_aspect: float             # width / height as shown: pixel shape and rotation applied
    rotation: int                     # degrees a player turns the picture counter-clockwise
    frame_times: tuple[float, ...]    # each frame's start, seconds from the first frame
    duration: float                   # from the first frame to the end of the last
    first_frame_s: float              # the first frame's time on the file's own clock
    has_audio: bool
    audio_codec: str = ""
    audio_rate: int = 0
    audio_channels: int = 0

    @property
    def n_frames(self) -> int:
        return len(self.frame_times)

    @property
    def fps(self) -> float:
        """Frames per second, on average (exact for a constant frame rate)."""
        return self.n_frames / self.duration if self.duration > 0 else 0.0

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)

    def summary(self) -> str:
        """``1280×720 · 29.97 fps``: what the Calibration window shows."""
        return f"{self.width}×{self.height} · {self.fps:.2f} fps"


@dataclass(frozen=True, slots=True)
class PacketList:
    """The ``framecrc`` listing of one stream: its time base, size and frames."""

    time_base: Fraction
    width: int
    height: int
    sar: Fraction                     # sample (pixel) aspect ratio
    frames: tuple[tuple[int, int], ...]   # (pts, duration) in time-base ticks, in showing order


def parse_framecrc(text: str) -> PacketList:
    """Read ffmpeg's ``framecrc`` listing of one video stream (pure; for tests too).

    Header lines (``#tb 0: 1/30000``, ``#dimensions 0: 1280x720``, ``#sar 0: 1/1``)
    describe the stream; each other line is one compressed frame:
    ``stream, dts, pts, duration, size, checksum[, F=flags][, more]`` (the flags
    are written only when a frame isn't a plain key frame). Frames flagged
    *discard* are never shown, so they are left out.
    """
    time_base, width, height, sar = Fraction(1, 1), 0, 0, Fraction(1, 1)
    frames: list[tuple[int, int]] = []
    for line in text.splitlines():
        if line.startswith("#tb "):
            num, den = line.split(":", 1)[1].strip().split("/")
            time_base = Fraction(int(num), int(den))
        elif line.startswith("#dimensions "):
            width, height = (int(v) for v in line.split(":", 1)[1].strip().split("x"))
        elif line.startswith("#sar "):
            num, den = line.split(":", 1)[1].strip().split("/")
            sar = Fraction(int(num), int(den)) if int(num) > 0 and int(den) > 0 else Fraction(1, 1)
        elif line and not line.startswith("#"):
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 4:
                continue
            flags = next((int(f[2:], 16) for f in fields[6:] if f.startswith("F=")), 0)
            if flags & _DISCARD:
                continue
            dts, pts, duration = int(fields[1]), int(fields[2]), int(fields[3])
            frames.append((dts if pts == _NO_PTS else pts, duration))
    frames.sort()
    return PacketList(time_base, width, height, sar, tuple(frames))


def _channels(layout: str) -> int:
    """Channel count from ffmpeg's layout word (``stereo``, ``5.1``, ``3 channels``)."""
    layout = layout.strip()
    if layout in _CHANNELS_BY_LAYOUT:
        return _CHANNELS_BY_LAYOUT[layout]
    match = re.match(r"(\d+) channels", layout)
    return int(match.group(1)) if match else 0


def parse_banner(text: str) -> dict:
    """Read ffmpeg's description of an input file (pure; for tests too).

    Returns the video codec, the display rotation, and the first sound
    stream's codec, rate and channel count (``has_audio`` False if none).
    """
    out = {"video_codec": "", "rotation": 0, "has_audio": False,
           "audio_codec": "", "audio_rate": 0, "audio_channels": 0}
    in_video = False
    for line in text.splitlines():
        stream = re.search(r"Stream #\d+:\d+\S*: (Video|Audio): (.*)", line)
        if stream:
            kind, rest = stream.groups()
            in_video = kind == "Video" and not out["video_codec"] and "attached pic" not in rest
            if in_video:
                out["video_codec"] = rest.split()[0].rstrip(",")
            elif kind == "Audio" and not out["has_audio"]:
                out["has_audio"] = True
                out["audio_codec"] = rest.split()[0].rstrip(",")
                rate = re.search(r"(\d+) Hz, ([^,]+)", rest)
                if rate:
                    out["audio_rate"], out["audio_channels"] = int(rate.group(1)), _channels(rate.group(2))
            continue
        rotation = re.search(r"rotation of (-?[\d.]+) degrees", line)
        if rotation and in_video:
            out["rotation"] = round(float(rotation.group(1))) % 360
    return out


def video_info(path: str, packets: PacketList, banner: dict) -> VideoInfo:
    """Combine a file's packet listing and banner into a :class:`VideoInfo` (pure)."""
    if not packets.frames:
        raise VideoError(f"{os.path.basename(path)} has no picture.")
    tb = packets.time_base
    first = packets.frames[0][0]
    times = tuple(float((pts - first) * tb) for pts, _ in packets.frames)
    last_pts, last_duration = packets.frames[-1]
    if last_duration <= 0:      # no duration stored: assume the frames' usual spacing
        gaps = sorted(b[0] - a[0] for a, b in zip(packets.frames, packets.frames[1:]))
        last_duration = gaps[len(gaps) // 2] if gaps else 0
    rotation = banner["rotation"]
    aspect = float(Fraction(packets.width, max(1, packets.height)) * packets.sar) if packets.height else 0.0
    if rotation in (90, 270) and aspect:
        aspect = 1.0 / aspect
    return VideoInfo(
        path=path,
        codec=banner["video_codec"],
        width=packets.width,
        height=packets.height,
        display_aspect=aspect,
        rotation=rotation,
        frame_times=times,
        duration=float((last_pts + last_duration - first) * tb),
        first_frame_s=float(first * tb),
        has_audio=banner["has_audio"],
        audio_codec=banner["audio_codec"],
        audio_rate=banner["audio_rate"],
        audio_channels=banner["audio_channels"],
    )


def probe(path: str) -> VideoInfo:
    """Describe the video at *path* (see :class:`VideoInfo`).

    Results are remembered while the file is unchanged (same size and time),
    so asking twice costs nothing.

    Raises:
        VideoError: if the file can't be read or holds no picture.
    """
    try:
        stat = os.stat(path)
    except OSError as exc:
        raise VideoError(f"Cannot read {os.path.basename(path)}: {exc.strerror or exc}") from exc
    return _probe(os.path.abspath(path), stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=512)
def _probe(path: str, _size: int, _mtime_ns: int) -> VideoInfo:
    result = run(["-nostdin", "-hide_banner", "-i", path, "-map", "0:V:0", "-c", "copy",
                  "-f", "framecrc", "pipe:1"])
    stderr = result.stderr.decode("utf-8", "replace")
    if result.returncode != 0:
        if "matches no streams" in stderr:
            raise VideoError(f"{os.path.basename(path)} has no picture.")
        raise VideoError(f"Cannot read {os.path.basename(path)}: {last_line(result.stderr)}")
    return video_info(path, parse_framecrc(result.stdout.decode("ascii", "replace")), parse_banner(stderr))
