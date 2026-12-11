# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The video's place in the participant's window: one texture, updated in place.

Setting ``ImageStim.image`` for every frame would re-create the whole texture
each time (and a PIL image is converted on the way) -- far too slow for 30 or
60 frames a second. Instead one ImageStim is made at the clip's size, and each
new frame's pixels are written straight into its texture with
``glTexSubImage2D``. PsychoPy's legacy drawing path binds that same texture
when it draws the stimulus, so the new frame shows at the next refresh. (The
app already reaches into ``stim._texID`` for its smooth replay button.)

Frames are uploaded only when the frame changes -- at 30 fps on a 60 Hz
display, every other refresh -- and the clip was decoded at the size it is
shown, so an upload is one memory copy to the GPU. A self-test at start-up
draws a known pattern through this path and reads it back, so a driver where it
doesn't work fails loudly before the participant sits down.
"""

from __future__ import annotations

import ctypes

import numpy as np
from PIL import Image
from psychopy import visual
from pyglet import gl

from ..video.decode import DecodedClip


class VideoSurface:
    """Where a trial's video is drawn: a fixed place, a texture of the clip's size."""

    def __init__(self, win: visual.Window, pos: tuple[float, float], size: tuple[float, float],
                 pixels: tuple[int, int]) -> None:
        """*size* is in the window's units; *pixels* is the texture's (and the clip's) size."""
        self.win = win
        self.pixels = pixels
        self.stim = visual.ImageStim(win, image=Image.new("RGB", pixels), pos=pos, size=size,
                                     interpolate=True, autoLog=False)
        self._clamp_to_edge()
        self._shown: tuple[int, int] | None = None     # (clip id, frame) now in the texture

    def _clamp_to_edge(self) -> None:
        """Sample the texture's own edge pixels at its border (no dark fringe when scaled)."""
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.stim._texID)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)

    def upload(self, frame: np.ndarray) -> None:
        """Write one frame (``(height, width, 3)`` uint8, bottom row first) into the texture."""
        height, width = frame.shape[:2]
        if (width, height) != self.pixels:
            raise ValueError(f"frame is {width}x{height}, the surface {self.pixels[0]}x{self.pixels[1]}")
        frame = np.ascontiguousarray(frame)
        gl.glBindBuffer(gl.GL_PIXEL_UNPACK_BUFFER, 0)          # PsychoPy may leave a buffer bound
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.stim._texID)
        gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)            # rows of odd widths are packed
        gl.glTexSubImage2D(gl.GL_TEXTURE_2D, 0, 0, 0, width, height, gl.GL_RGB, gl.GL_UNSIGNED_BYTE,
                           frame.ctypes.data_as(ctypes.POINTER(ctypes.c_ubyte)))
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)

    def show(self, clip: DecodedClip, index: int) -> None:
        """Make frame *index* of *clip* the one drawn (uploaded only if it changed)."""
        key = (id(clip), index)
        if key != self._shown:
            self.upload(clip.frames[index])
            self._shown = key

    def forget(self) -> None:
        """The texture's frame no longer counts as shown (a new clip, or a replay)."""
        self._shown = None

    def draw(self) -> None:
        self.stim.draw()

    def self_test(self) -> bool:
        """Draw two known colours through the upload path and read them back; True if they arrive.

        Run before the session (never between trials): it draws into the back
        buffer and clears it again, so nothing is shown.
        """
        width, height = self.pixels
        pattern = np.zeros((height, width, 3), np.uint8)
        pattern[:, : width // 2] = (255, 0, 0)
        pattern[:, width // 2:] = (0, 0, 255)
        self.upload(pattern)
        self._shown = None
        self.win.clearBuffer()
        self.draw()
        gl.glFinish()
        found = [self._read_pixel(x) for x in (0.25, 0.75)]
        self.win.clearBuffer()
        return found[0][0] > 200 > found[0][2] and found[1][2] > 200 > found[1][0]

    def _read_pixel(self, fraction: float) -> tuple[int, int, int]:
        """The back buffer's colour at *fraction* of the way across the surface, mid-height."""
        win_w, win_h = (int(v) for v in self.win.size)
        x_units, y_units = self.stim.pos
        w_units, h_units = self.stim.size
        # 'height' units: 1 unit = the window's height in pixels, origin in the centre.
        x = int(win_w / 2 + (x_units - w_units / 2 + w_units * fraction) * win_h)
        y = int(win_h / 2 + y_units * win_h)
        pixel = (ctypes.c_ubyte * 3)()
        gl.glReadBuffer(gl.GL_BACK)
        gl.glPixelStorei(gl.GL_PACK_ALIGNMENT, 1)
        gl.glReadPixels(x, y, 1, 1, gl.GL_RGB, gl.GL_UNSIGNED_BYTE, pixel)
        return pixel[0], pixel[1], pixel[2]
