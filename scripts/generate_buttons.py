# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Generate the participant-screen button images into assets/images/.

Run with:  .venv/bin/python scripts/generate_buttons.py [--size 512] [--out DIR]

Two kinds: the emoticon faces (``<caption><emotion>.png``) and the replay
button (``replaybutton.png``) -- each in two shapes: the original's square tiles
(for the column of faces) in ``assets/images``, and round buttons (for the
circle of faces) in ``assets/images/round``.

The faces -- the original five, redrawn as geometry, and calm, disgusted and
surprised in the same hand -- are drawn by ``emognition/imaging/faces.py`` (its
docstring tells the story), which a session also uses to put an experimenter's
own word under a face. This script writes every face in each caption set.

Captions use one type family across scripts, so the sets look alike:

* English and Spanish -- **Noto Sans Bold** (bundled with PsychoPy:
  ``psychopy/assets/fonts``);
* Chinese (Traditional, as in the original) -- **Noto Sans CJK TC Bold**
  (Debian/Ubuntu package ``fonts-noto-cjk``; or pass ``--cjk-font PATH``), the
  same weight as the Latin captions, so every set reads alike.

Both are SIL Open Font License; only the rendered PNGs ship with the app.

Caption sets, by file prefix (= emognition.ui.assets.Caption): 0 English,
1 Chinese, 2 none (the original default), 3 Spanish (Latin-American usage).

The replay button keeps the original's idea -- a dark tile with a circular arrow
and "REPLAY" -- drawn cleanly: a smooth clockwise ring ending in an arrowhead,
on a rounded tile whose corners are transparent, so it sits on any background.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

_REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _REPO)

from emognition.imaging.faces import (  # noqa: E402
    CAPTIONS,
    CJK_CAPTIONS,
    FACE_NAMES,
    ROUND,
    SUPERSAMPLE,
    TILE,
    latin_font_path,
    render_face,
)

EMOTIONS = FACE_NAMES
ROUND_DIR = "round"             # the round buttons' folder, inside the output folder


def find_fonts(cjk_font: str | None = None) -> tuple[str, tuple[str, int]]:
    """(Noto Sans Bold path, (Noto Sans CJK TC Bold path, face index)); exits with a hint if missing."""
    candidates = [cjk_font] if cjk_font else [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
    ]
    cjk = next((p for p in candidates if p and os.path.exists(p)), None)
    try:
        latin = latin_font_path()
    except FileNotFoundError:
        latin = None
    if latin is None or cjk is None:
        sys.exit("Needs Noto Sans Bold (PsychoPy's assets) and Noto Sans CJK "
                 "(apt install fonts-noto-cjk, or --cjk-font PATH).")
    return latin, (cjk, _cjk_tc_index(cjk))


def _cjk_tc_index(path: str) -> int:
    """The Traditional Chinese face inside a Noto CJK collection (a plain font: 0)."""
    for index in range(10):
        try:
            if "TC" in ImageFont.truetype(path, 12, index=index).getname()[0].split():
                return index
        except OSError:
            break
    return 0


def render(emotion: str, caption: str, size: int, fonts, shape: str = TILE) -> Image.Image:
    """One emoticon button image, *size* x *size* px, in caption set *caption* (a tile, or round)."""
    latin, cjk = fonts
    words = CAPTIONS[caption]
    text = words[emotion] if words is not None else None
    return render_face(emotion, text, size, latin=latin, cjk=cjk if caption in CJK_CAPTIONS else None,
                       shape=shape)


# The replay button: a dark indigo tile, white ring arrow and label (0..1 units).
REPLAY_TILE = (42, 39, 72, 255)
REPLAY_EDGE = (78, 72, 122, 255)
REPLAY_INK = (255, 255, 255, 255)
REPLAY_RING = (0.5, 0.42, 0.235)          # centre x, centre y, radius
REPLAY_ARC = (-25.0, 268.0)               # clockwise, degrees from 3 o'clock (y down)
REPLAY_STROKE = 0.068
REPLAY_LABEL_Y = 0.845                    # baseline of "REPLAY"
REPLAY_LABEL_SIZE = 0.165
# The round one: the same arrow and label, a little smaller, to sit inside a disc.
REPLAY_ROUND_RING = (0.5, 0.41, 0.205)
REPLAY_ROUND_LABEL_Y = 0.80
REPLAY_ROUND_LABEL_SIZE = 0.135


def render_replay(size: int, fonts, shape: str = TILE) -> Image.Image:
    """The replay button, *size* x *size* px RGBA (transparent outside the tile, or the disc)."""
    big = size * SUPERSAMPLE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    pad, radius = 0.02 * big, 0.2 * big
    edge = 0.018 * big
    is_round = shape == ROUND
    if is_round:
        draw.ellipse([pad, pad, big - pad, big - pad], fill=REPLAY_EDGE)
        draw.ellipse([pad + edge, pad + edge, big - pad - edge, big - pad - edge], fill=REPLAY_TILE)
    else:
        draw.rounded_rectangle([pad, pad, big - pad, big - pad], radius=radius, fill=REPLAY_EDGE)
        draw.rounded_rectangle([pad + edge, pad + edge, big - pad - edge, big - pad - edge],
                               radius=radius - edge, fill=REPLAY_TILE)
    ring, label_y, label_size = ((REPLAY_ROUND_RING, REPLAY_ROUND_LABEL_Y, REPLAY_ROUND_LABEL_SIZE) if is_round
                                 else (REPLAY_RING, REPLAY_LABEL_Y, REPLAY_LABEL_SIZE))
    shrink = ring[2] / REPLAY_RING[2]          # the arrow's weight follows its size

    cx, cy, r = (v * big for v in ring)
    start, end = REPLAY_ARC
    width = REPLAY_STROKE * big * shrink
    # A thick ring is drawn as one arc (a wide polyline of many short segments
    # leaves a saw-toothed edge at this weight), with a round cap at its tail.
    outer = r + width / 2
    draw.arc([cx - outer, cy - outer, cx + outer, cy + outer], start, end,
             fill=REPLAY_INK, width=round(width))
    tail = (cx + r * math.cos(math.radians(start)), cy + r * math.sin(math.radians(start)))
    draw.ellipse([tail[0] - width / 2, tail[1] - width / 2, tail[0] + width / 2, tail[1] + width / 2],
                 fill=REPLAY_INK)
    # Arrowhead at the arc's end, pointing along the clockwise tangent.
    theta = math.radians(end)
    px, py = cx + r * math.cos(theta), cy + r * math.sin(theta)
    tx, ty = -math.sin(theta), math.cos(theta)        # clockwise tangent (y down)
    nx, ny = math.cos(theta), math.sin(theta)         # outward normal
    length, half = 0.14 * big * shrink, 0.105 * big * shrink
    tip = (px + tx * length * 0.75, py + ty * length * 0.75)
    back = (px - tx * length * 0.25, py - ty * length * 0.25)
    draw.polygon([tip, (back[0] + nx * half, back[1] + ny * half),
                  (back[0] - nx * half, back[1] - ny * half)], fill=REPLAY_INK)

    latin = fonts[0]
    font = ImageFont.truetype(latin, label_size * big)
    draw.text((0.5 * big, label_y * big), "REPLAY", font=font, fill=REPLAY_INK, anchor="ms")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--size", type=int, default=512, help="image size in px (default 512)")
    parser.add_argument("--out", default=os.path.join(_REPO, "assets", "images"),
                        help="output folder (default: assets/images)")
    parser.add_argument("--cjk-font", default=None, help="a Noto Sans CJK (or other TC) font file")
    args = parser.parse_args(argv)
    fonts = find_fonts(args.cjk_font)
    for folder, shape in ((args.out, TILE), (os.path.join(args.out, ROUND_DIR), ROUND)):
        os.makedirs(folder, exist_ok=True)
        for caption in CAPTIONS:
            for emotion in EMOTIONS:
                path = os.path.join(folder, f"{caption}{emotion}.png")
                render(emotion, caption, args.size, fonts, shape).save(path, optimize=True)
                print(f"wrote {path}")
        path = os.path.join(folder, "replaybutton.png")
        render_replay(args.size, fonts, shape).save(path, optimize=True)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
