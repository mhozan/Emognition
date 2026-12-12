# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Capture the README's screenshots of the participant's screen.

Two pictures, both in the default layout (the faces on a circle at the right):

* ``experiment.png``    -- a sound-only trial waiting for its answer, the
  original five emotions, the replay button showing;
* ``experiment_av.png`` -- an audiovisual trial while its clip plays, all eight
  emotions (a bundled RAVDESS sample).

Run with:  DISPLAY=:0 .venv/bin/python scripts/screenshot_experiment.py
(any X display will do, a virtual one included: nothing is played, no sound
device is opened).
"""
import ctypes
import os
import sys
import textwrap

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

OUT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "docs", "screenshots"))

# Bootstrap must come before any psychopy.sound / psychopy.visual import.
from emognition.runtime import bootstrap
bootstrap()

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from psychopy import visual
from pyglet.gl import GL_RGB, GL_UNSIGNED_BYTE, glFinish, glReadPixels

from emognition.core import SessionMode
from emognition.core.backgrounds import SPEC_DEFAULT, resolve_background
from emognition.core.emotions import EMOTIONS_IN_ORDER, ORIGINAL_EMOTIONS
from emognition.core.playback import Modality, Playback
from emognition.naming import scan_stimuli
from emognition.ui.assets import Caption, audiovisual_dir, background_folders
from emognition.ui.experiment_window import TestExperiment
from emognition.video import ClipLoader, probe


def open_window() -> visual.Window:
    """A windowed (not full-screen) window of the session's own size and settings (app.py)."""
    return visual.Window(size=(1280, 800), fullscr=False, color=(-0.3, -0.3, -0.3), units="height",
                         title="Emognition", allowGUI=True, screen=0)


def grab(win: visual.Window) -> Image.Image:
    """The back buffer as a picture (call after drawing, before the flip)."""
    w_px, h_px = win.size
    buf = (ctypes.c_ubyte * (w_px * h_px * 3))()
    glFinish()
    glReadPixels(0, 0, w_px, h_px, GL_RGB, GL_UNSIGNED_BYTE, buf)
    arr = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape((h_px, w_px, 3)))   # GL's origin: bottom left
    return Image.fromarray(np.ascontiguousarray(arr))


def annotate(img: Image.Image, text: str) -> Image.Image:
    """*img* with *text* on a dark banner under it."""
    w, h = img.size
    font_size = max(15, h // 28)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
    except Exception:
        font = ImageFont.load_default()
    wrapped = "\n".join(textwrap.wrap(text, width=max(40, w // (font_size // 2 + 1))))
    bbox = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), wrapped, font=font)
    bar_h = (bbox[3] - bbox[1]) + 18
    banner = Image.new("RGBA", (w, bar_h), (20, 20, 40, 210))
    ImageDraw.Draw(banner).text((12, 9), wrapped, font=font, fill=(220, 220, 255, 255))
    out = Image.new("RGB", (w, h + bar_h))
    out.paste(img.convert("RGB"), (0, 0))
    out.paste(banner.convert("RGB"), (0, h))
    return out


def save(img: Image.Image, name: str) -> None:
    img.save(os.path.join(OUT, name))
    print(f"Saved {name} ({img.size[0]}x{img.size[1]})")


background = resolve_background(SPEC_DEFAULT, picture_folders=background_folders())   # the calm gradient

# -- 1. a sound-only trial, waiting for its answer -------------------------------------------
win = open_window()
exp = TestExperiment(win, caption=Caption.ENGLISH, emotions=list(ORIGINAL_EMOTIONS), mode=SessionMode.TEST,
                     background=background, allow_replays=True, max_replays=5, key_numbers=False)
exp._progress_frac = 0.4                      # mid-session: 4 of 10 trials done
for _ in range(5):                            # several draws: every texture is on the GPU
    exp._draw_scene(enabled=True)
    win.flip()
exp._draw_scene(enabled=True)
shot = grab(win)
exp.close()
win.close()
save(annotate(shot, "The participant's screen: a clip plays, then they click the emotion they heard. The "
                    "faces are on a circle and the pointer starts at its centre, so every face is "
                    "equally far; they light up when the clip ends. The replay button (bottom left) "
                    "shows when replays are allowed."), "experiment.png")

# -- 2. an audiovisual trial, its clip playing ----------------------------------------------
stim = next(s for s in scan_stimuli(audiovisual_dir())
            if s.filename.startswith("speaker-01_emotion-happy"))
win = open_window()
exp = TestExperiment(win, caption=Caption.ENGLISH, emotions=list(EMOTIONS_IN_ORDER), mode=SessionMode.TEST,
                     background=background, modality=Modality.AV, key_numbers=False)
exp._progress_frac = 0.1
playback = Playback(sound="", video=stim.video, video_start_s=0.0, duration_s=probe(stim.video).duration)
request, size = exp._clip_request(playback)
exp._ensure_surface(request.size, size)
loader = ClipLoader()
clip = loader.take(request)                   # the whole clip, decoded at its size on screen
loader.close()
frame = min(range(len(clip.times)), key=lambda i: abs(clip.times[i] - 1.6))   # mid-sentence
for _ in range(5):
    exp._draw_scene(enabled=False, show_prompt=False)
    exp._surface.show(clip, frame)
    exp._surface.draw()
    win.flip()
exp._draw_scene(enabled=False, show_prompt=False)
exp._surface.draw()
shot = grab(win)
exp.close()
win.close()
save(annotate(shot, "Audiovisual trial: the talker's face and voice play together, in step; the faces "
                    "(here all eight emotions) become clickable when the clip ends. (A bundled RAVDESS "
                    "sample, Livingstone & Russo 2018, CC BY-NC-SA 4.0.)"), "experiment_av.png")
sys.exit(0)
