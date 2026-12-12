# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Drawing the emoticon faces the participant answers with (Pillow only).

The faces are the original Emognition artwork -- a 100 x 100 px bitmap set that
looked soft and jagged once scaled up to a modern screen -- redrawn as geometry,
so they're crisp at any size. Every stroke of the original five was measured
from the bitmaps: the grey frame, the face circle, each face's own eye
positions, the mouths (arcs, a line, an ellipse) and the eyebrows. Two small
tidy-ups: the frowns, which were hand-drawn about 9 degrees askew, are
symmetric, and every stroke has the same weight. Drawn 4x larger, then shrunk
with a Lanczos filter: smooth edges.

**Calm, disgusted and surprised** (the emotions RAVDESS adds to the original
five) are new drawings in the same hand -- the same frame, face circle and
stroke -- told apart by the features the others don't use: closed eyes and a
slight smile; eyes squeezed shut over a crooked mouth; raised brows, wide eyes
and an open mouth.

Each face comes in two shapes: the original's **square tile** (a grey frame
round the face, its word under the frame), for the original's column of faces;
and a **round button** (the face in the middle of a white disc, its word
following the disc's lower rim, as on a coin), for the circle of faces, where
round buttons sit better than squares.

Two users, one drawing:

* ``scripts/generate_buttons.py`` writes the bundled PNGs (``assets/images``,
  and ``assets/images/round``): every face, in both shapes, without a caption
  and with its English, Spanish and Chinese word;
* a session draws a face afresh when the experimenter has **renamed** its
  emotion (Calibration > Emotions): the name goes under the face exactly where
  the bundled word would be, in the same type.

The type is **Noto Sans Bold**, which ships with PsychoPy (SIL Open Font
License); Chinese captions need Noto Sans CJK, which the generator finds on the
system and only the rendered PNGs carry.
"""

from __future__ import annotations

import importlib.util
import math
import os
import sys
import unicodedata
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

# A button's two shapes (see the module docstring).
TILE, ROUND = "tile", "round"

# The eight faces, in report-code order (core/emotions.py): the file names' words.
FACE_NAMES: tuple[str, ...] = (
    "happy", "scared", "neutral", "sad", "angry", "calm", "disgusted", "surprised")

# Caption sets: file prefix (= emognition.ui.assets.Caption) -> the word under each
# face (None: no caption). 0 English, 1 Chinese (Traditional, as in the original),
# 2 none (the original default), 3 Spanish (Latin-American usage).
CAPTIONS: dict[str, dict[str, str] | None] = {
    "0": {"happy": "happy", "scared": "scared", "neutral": "neutral", "sad": "sad", "angry": "angry",
          "calm": "calm", "disgusted": "disgusted", "surprised": "surprised"},
    # The original called neutral 平靜 ("calm, even"); it keeps that word, and calm
    # is 放鬆 ("relaxed"), so the two stay apart.
    "1": {"happy": "高興", "scared": "害怕", "neutral": "平靜", "sad": "傷心", "angry": "生氣",
          "calm": "放鬆", "disgusted": "厭惡", "surprised": "驚訝"},
    "2": None,
    "3": {"happy": "feliz", "scared": "asustado", "neutral": "neutral", "sad": "triste",
          "angry": "enojado", "calm": "tranquilo", "disgusted": "asqueado", "surprised": "sorprendido"},
}
CJK_CAPTIONS = frozenset({"1"})

# --- Geometry, in the original's 100 x 100 units (measured from the bitmaps) ---------

FRAME = (12.99, 8.73, 81.59, 76.51)      # the frame's centre line: left, top, right, bottom
FACE = (47.38, 42.76, 29.49)             # centre x, centre y, radius
STROKE = 1.0                             # every line
EYE_RADIUS = 2.37

# Per face: eye centres, how an eye is drawn (default: a dot), optional eyebrows
# and the mouth. Angles are degrees clockwise from 3 o'clock (y points down).
#   eye:    ("arc", r, from_deg, to_deg)   a closed lid
#           ("ring", r)                    a wide-open eye
#           ("chevron", half_w, half_h)    squeezed shut:  > <  (points to the nose)
#   brows:  ((x0, y0), (x1, y1))           a straight brow
#           ("arc", cx, cy, r, from, to)   a raised, arched one
#   mouth:  ("arc", cx, cy, r, from_deg, to_deg)
#           ("line", (x0, y0), (x1, y1))
#           ("ellipse", cx, cy, rx, ry)
#           ("wave", x0, x1, y, amplitude, periods)
FACES: dict[str, dict] = {
    "happy": {
        "eyes": ((37.32, 32.67), (55.32, 32.67)),
        "mouth": ("arc", 46.71, 45.93, 10.63, 11.1, 168.9),
    },
    "scared": {
        "eyes": ((37.90, 34.18), (55.90, 34.19)),
        "brows": (((34.22, 30.45), (39.75, 26.51)), ((53.05, 26.73), (58.83, 31.41))),
        "mouth": ("ellipse", 47.67, 57.70, 2.76, 3.72),
    },
    "neutral": {
        "eyes": ((36.66, 32.67), (54.66, 32.67)),
        "mouth": ("line", (38.50, 56.00), (56.50, 56.00)),
    },
    "sad": {
        "eyes": ((37.35, 33.38), (55.35, 33.38)),
        "mouth": ("arc", 48.55, 57.07, 10.53, -171.5, -8.5),
    },
    "angry": {
        "eyes": ((36.65, 35.34), (54.65, 35.34)),
        "brows": (((34.69, 26.94), (41.07, 32.12)), ((50.71, 31.13), (56.42, 27.04))),
        "mouth": ("arc", 47.25, 59.11, 10.37, -171.4, -8.6),
    },
    # Eyes closed, a slight smile: at rest.
    "calm": {
        "eyes": ((37.38, 31.20), (55.38, 31.20)),
        "eye": ("arc", 4.30, 15.0, 165.0),
        "mouth": ("arc", 47.38, 37.60, 19.50, 64.0, 116.0),
    },
    # Eyes squeezed shut, the mouth pulled crooked: "yuck".
    "disgusted": {
        "eyes": ((37.60, 33.60), (55.60, 33.60)),
        "eye": ("chevron", 3.40, 3.00),
        "mouth": ("wave", 37.60, 57.20, 57.20, 2.30, 1.5),
    },
    # Brows raised, eyes wide, mouth open (scared's brows slant and its mouth is small).
    "surprised": {
        "eyes": ((37.38, 35.60), (55.38, 35.60)),
        "eye": ("ring", 3.50),
        "brows": (("arc", 37.38, 35.20, 10.20, 234.0, 306.0), ("arc", 55.38, 35.20, 10.20, 234.0, 306.0)),
        "mouth": ("ellipse", 47.38, 59.00, 5.00, 6.40),
    },
}

# --- Colours and type ---------------------------------------------------------------

PAPER = (255, 255, 255)
INK = (0, 0, 0)                          # the face strokes
FRAME_GREY = (150, 150, 150)
TEXT = (28, 28, 28)                      # captions: near-black reads a touch softer
LATIN_SIZE = 13.0                        # one size for every Latin word ("asustado" is widest)
LATIN_BASELINE = 92.3
CJK_SIZE = 13.0
CJK_MIDDLE = 89.2                        # the glyphs' visual centre line
CAPTION_X = (FRAME[0] + FRAME[2]) / 2    # centred under the frame
# A longer word than the bundled ones is set smaller, to stay this far inside the
# tile's edges; below MIN_LATIN_SIZE it would be too small to read on screen.
CAPTION_MARGIN = 2.5
MIN_LATIN_SIZE = 7.5

# The round button, in the same 100 x 100 units: a white disc with a thin grey
# edge (the tile's frame, gone round), the face in its middle -- always: with a
# word the face is a little smaller, to leave a band along the rim for it.
ROUND_DISC = (50.0, 50.0, 49.0)              # centre x, centre y, radius
ROUND_FACE = (50.0, 50.0, 36.0)              # the face circle with no word...
ROUND_FACE_WORDED = (50.0, 50.0, 30.5)       # ...and with one round the rim under it
# The word follows the inside of the lower rim, centred at 6 o'clock, its
# letters' feet on a circle of this radius and their tops towards the middle.
ROUND_LATIN_SIZE = 11.0
ROUND_BASELINE_RADIUS = 42.6
ROUND_CJK_SIZE = 11.0
ROUND_CJK_RADIUS = 38.9                      # the circle through the middle of the glyphs
ROUND_CAPTION_ARC = 150.0                    # degrees of the rim a word may take
ROUND_MIN_LATIN_SIZE = 7.0
_X_HEIGHT = 0.54                             # Noto Sans Bold's small letters, as a share of the type size

SUPERSAMPLE = 4
DEFAULT_SIZE = 512


class CaptionError(ValueError):
    """A caption that can't be drawn under a face: says why, for the experimenter."""


# --- fonts ----------------------------------------------------------------------------

def latin_font_path() -> str:
    """Noto Sans Bold, the captions' type: the copy PsychoPy ships with.

    Found without importing PsychoPy (this package must stay importable with no
    display); in a frozen build it is under the bundle's ``psychopy/assets``.

    Raises:
        FileNotFoundError: if it isn't there (a broken install or bundle).
    """
    candidates = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidates.append(os.path.join(base, "psychopy"))
    spec = importlib.util.find_spec("psychopy")
    if spec is not None and spec.origin:
        candidates.append(os.path.dirname(spec.origin))
    for folder in candidates:
        path = os.path.join(folder, "assets", "fonts", "NotoSans-Bold.ttf")
        if os.path.exists(path):
            return path
    raise FileNotFoundError("Noto Sans Bold (psychopy/assets/fonts/NotoSans-Bold.ttf) not found")


@lru_cache(maxsize=32)
def _font(path: str, size: float, index: int = 0) -> ImageFont.FreeTypeFont:
    """The caption type at *size*, laid out the plain way: one glyph after the other.

    Pillow has a finer layout engine too (Raqm: kerning and shaping by
    HarfBuzz), and uses it when the computer happens to have the libraries --
    most Linux desktops do, Pillow's Windows and macOS builds don't. Left to
    that, a caption drawn here (a renamed emotion's) and the bundled pictures
    would be spaced differently from one computer to the next. So every caption
    is set with the basic engine, everywhere: the same word is the same picture
    on every computer (``tests/test_faces.py`` holds the bundled ones to it).
    The price is kerning; it also means a name is drawn letter by letter, so
    :func:`render_face` joins a letter and its accent into one character first.
    """
    return ImageFont.truetype(path, size, index=index, layout_engine=ImageFont.Layout.BASIC)


def undrawable(text: str, font_path: str | None = None) -> str:
    """The characters of *text* the caption font has no glyph for ("" if it has them all).

    A font draws every character it lacks as the same "missing" box, so a
    character is missing when it draws exactly as one no font has (U+FFFF).
    """
    font = _font(font_path or latin_font_path(), 40)
    missing = font.getmask("￿")
    blank = bytes(missing), missing.size
    lacking = []
    for ch in dict.fromkeys(text):
        if ch.isspace():
            continue
        mask = font.getmask(ch)
        if (bytes(mask), mask.size) == blank:
            lacking.append(ch)
    return "".join(lacking)


# --- drawing --------------------------------------------------------------------------

def _stroke(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float) -> None:
    """A polyline with round joins and round ends (PIL's own ends are square)."""
    draw.line(points, fill=INK, width=round(width), joint="curve")
    r = width / 2.0
    for x, y in (points[0], points[-1]):
        draw.ellipse([x - r, y - r, x + r, y + r], fill=INK)


def _arc_points(cx: float, cy: float, r: float, start: float, end: float, n: int = 240):
    return [(cx + r * math.cos(math.radians(start + (end - start) * i / n)),
             cy + r * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1)]


def _wave_points(x0: float, x1: float, y: float, amplitude: float, periods: float, n: int = 240):
    return [(x0 + (x1 - x0) * i / n, y - amplitude * math.sin(2 * math.pi * periods * i / n))
            for i in range(n + 1)]


def draw_face(draw: ImageDraw.ImageDraw, emotion: str, k: float, *,
              place: tuple[float, float, float] | None = None, frame: bool = True) -> None:
    """The face and features of *emotion*, at *k* pixels per unit.

    As measured from the original (inside its grey *frame*), or -- for the round
    button -- with the face circle at *place* (centre x, centre y, radius, in
    units): every feature, and the stroke, moves and scales with it.
    """
    if place is None:
        scale, dx, dy = 1.0, 0.0, 0.0
    else:
        scale = place[2] / FACE[2]
        dx, dy = place[0] - FACE[0] * scale, place[1] - FACE[1] * scale

    def X(x: float) -> float:
        return (x * scale + dx) * k

    def Y(y: float) -> float:
        return (y * scale + dy) * k

    def L(length: float) -> float:
        return length * scale * k

    def P(point: tuple[float, float]) -> tuple[float, float]:
        return X(point[0]), Y(point[1])

    w = L(STROKE)
    if frame:
        x0, y0, x1, y1 = X(FRAME[0]), Y(FRAME[1]), X(FRAME[2]), Y(FRAME[3])
        draw.rectangle([x0 - w / 2, y0 - w / 2, x1 + w / 2, y1 + w / 2], outline=FRAME_GREY, width=round(w))
    cx, cy, r = X(FACE[0]), Y(FACE[1]), L(FACE[2])
    draw.ellipse([cx - r - w / 2, cy - r - w / 2, cx + r + w / 2, cy + r + w / 2], outline=INK, width=round(w))
    face = FACES[emotion]
    er = L(EYE_RADIUS)
    style = face.get("eye")
    for side, (ex, ey) in zip((-1, 1), face["eyes"]):       # -1: the left eye, +1: the right
        if style is None:                   # the original's eyes: dots
            draw.ellipse([X(ex) - er, Y(ey) - er, X(ex) + er, Y(ey) + er], fill=INK)
        elif style[0] == "arc":             # a closed lid
            _kind, radius, start, end = style
            _stroke(draw, _arc_points(X(ex), Y(ey), L(radius), start, end), w)
        elif style[0] == "ring":            # wide open
            radius = L(style[1])
            draw.ellipse([X(ex) - radius - w / 2, Y(ey) - radius - w / 2,
                          X(ex) + radius + w / 2, Y(ey) + radius + w / 2], outline=INK, width=round(w))
        else:                               # chevron: squeezed shut, pointing to the nose
            _kind, half_w, half_h = style
            tip, back = ex - side * half_w, ex + side * half_w
            _stroke(draw, [P((back, ey - half_h)), P((tip, ey)), P((back, ey + half_h))], w)
    for brow in face.get("brows", ()):
        if brow[0] == "arc":
            bx, by, br, start, end = brow[1:]
            _stroke(draw, _arc_points(X(bx), Y(by), L(br), start, end), w)
        else:
            a, b = brow
            _stroke(draw, [P(a), P(b)], w)
    kind, *spec = face["mouth"]
    if kind == "arc":
        mx, my, mr, start, end = spec
        _stroke(draw, _arc_points(X(mx), Y(my), L(mr), start, end), w)
    elif kind == "line":
        a, b = spec
        _stroke(draw, [P(a), P(b)], w)
    elif kind == "wave":
        wx0, wx1, wy, amplitude, periods = spec
        _stroke(draw, [P(point) for point in _wave_points(wx0, wx1, wy, amplitude, periods)], w)
    else:  # ellipse
        mx, my, rx, ry = spec
        draw.ellipse([X(mx) - L(rx) - w / 2, Y(my) - L(ry) - w / 2,
                      X(mx) + L(rx) + w / 2, Y(my) + L(ry) + w / 2], outline=INK, width=round(w))


def latin_caption_size(text: str, font_path: str | None = None, *, shape: str = TILE) -> float:
    """The type size (units of 100) *text* is set at: the bundled words' size, or smaller to fit.

    Under the square tile's frame, or (``shape=ROUND``) along the round
    button's rim, which has more room.

    Raises:
        CaptionError: if it would have to be too small to read.
    """
    path = font_path or latin_font_path()
    if shape == ROUND:      # along the rim: as long as its share of the circle
        full, smallest = ROUND_LATIN_SIZE, ROUND_MIN_LATIN_SIZE
        room = math.radians(ROUND_CAPTION_ARC) * _rim_spacing_radius(full)
    else:
        full, smallest = LATIN_SIZE, MIN_LATIN_SIZE
        room = 2 * (min(CAPTION_X, 100.0 - CAPTION_X) - CAPTION_MARGIN)
    width = _font(path, full * 16).getlength(text) / 16.0      # in units, at the full size
    if width <= room:
        return full
    size = full * room / width
    if size < smallest:
        raise CaptionError(f"\"{text}\" is too long to fit under a face.")
    return size


def caption_problem(text: str) -> str:
    """Why *text* can't be a face's word, in either shape ("" if it can): for the experimenter."""
    lacking = undrawable(text)
    if lacking:
        return (f"\"{text}\" can't be written under a face: the caption type has no "
                f"\"{lacking}\" (it has Latin, Greek and Cyrillic letters).")
    try:
        latin_caption_size(text)
        latin_caption_size(text, shape=ROUND)
    except CaptionError as exc:
        return str(exc)
    return ""


def draw_caption(draw: ImageDraw.ImageDraw, text: str, k: float, *, latin: str | None = None,
                 cjk: tuple[str, int] | None = None) -> None:
    """*text* centred under the tile's frame: Latin on a common baseline, CJK on its visual centre.

    *cjk* -- (font file, face index) -- sets the caption in that font instead of
    the Latin one (the generator's Chinese set).
    """
    if cjk is not None:
        font = _font(cjk[0], CJK_SIZE * k, cjk[1])
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font, anchor="ls")
        y = CJK_MIDDLE * k - (top + bottom) / 2.0
        draw.text((CAPTION_X * k - (left + right) / 2.0, y), text, font=font, fill=TEXT, anchor="ls")
    else:
        path = latin or latin_font_path()
        font = _font(path, latin_caption_size(text, path) * k)
        draw.text((CAPTION_X * k, LATIN_BASELINE * k), text, font=font, fill=TEXT, anchor="ms")


def _rim_spacing_radius(size: float) -> float:
    """The circle a rim caption's letters are spaced along: through the middle of its small letters.

    Spaced along their feet the letters' tops (nearer the centre, where the
    circle is shorter) would crowd; along their middle the word reads evenly.
    """
    return ROUND_BASELINE_RADIUS - _X_HEIGHT * size / 2.0


def draw_caption_on_rim(image: Image.Image, text: str, k: float, *, latin: str | None = None,
                        cjk: tuple[str, int] | None = None) -> None:
    """*text* along the inside of the round button's lower rim, centred at 6 o'clock.

    Each letter is drawn upright on a small layer of its own, turned to stand on
    the circle (its top towards the middle) and laid in place; the letters keep
    the spacing the font gives them (kerning included), measured along the
    circle. *image* is the button being drawn (RGBA, at *k* pixels per unit).
    """
    if cjk is not None:
        size = ROUND_CJK_SIZE
        font = _font(cjk[0], size * k, cjk[1])
        radius, spacing, anchor = ROUND_CJK_RADIUS, ROUND_CJK_RADIUS, "mm"      # glyphs centred on the circle
    else:
        path = latin or latin_font_path()
        size = latin_caption_size(text, path, shape=ROUND)
        font = _font(path, size * k)
        radius, spacing, anchor = ROUND_BASELINE_RADIUS, _rim_spacing_radius(size), "ms"   # feet on the circle
    cx, cy = ROUND_DISC[0] * k, ROUND_DISC[1] * k
    total = font.getlength(text)
    box = 2 * round(1.5 * size * k)                    # room for any letter, however it is turned
    for i, letter in enumerate(text):
        if letter.isspace():
            continue
        # Where the letter's middle falls along the word, as an angle from 6 o'clock (to the right: positive).
        along = (font.getlength(text[:i]) + font.getlength(text[:i + 1])) / 2.0 - total / 2.0
        angle = along / (spacing * k)
        layer = Image.new("RGBA", (box, box), (*TEXT, 0))
        ImageDraw.Draw(layer).text((box / 2, box / 2), letter, font=font, fill=(*TEXT, 255), anchor=anchor)
        layer = layer.rotate(math.degrees(angle), resample=Image.Resampling.BICUBIC)
        x, y = cx + radius * k * math.sin(angle), cy + radius * k * math.cos(angle)
        image.alpha_composite(layer, (round(x - box / 2), round(y - box / 2)))


def render_face(emotion: str, caption: str | None = None, size: int = DEFAULT_SIZE, *,
                latin: str | None = None, cjk: tuple[str, int] | None = None,
                shape: str = TILE) -> Image.Image:
    """One emoticon button image, *size* x *size* px: the face, and *caption* under it.

    The original's square tile (RGB, white), or -- ``shape=ROUND`` -- the round
    button (RGBA: a white disc, clear outside it).

    Raises:
        KeyError: for an emotion that has no face.
        CaptionError: for a caption that can't be drawn (too long, or -- in the
            Latin type -- characters the font lacks).
    """
    if caption:
        caption = unicodedata.normalize("NFC", caption)        # "e" + accent -> "é": one glyph, as it is drawn
    if caption and cjk is None:
        lacking = undrawable(caption, latin)
        if lacking:
            raise CaptionError(f"The caption type has no \"{lacking}\": use Latin, Greek or Cyrillic letters.")
    big = size * SUPERSAMPLE
    k = big / 100.0
    if shape == ROUND:
        image = Image.new("RGBA", (big, big), (*PAPER, 0))     # clear, but white: no dark fringe when shrunk
        draw = ImageDraw.Draw(image)
        cx, cy, r = (v * k for v in ROUND_DISC)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*PAPER, 255), outline=(*FRAME_GREY, 255),
                     width=round(STROKE * k))
        draw_face(draw, emotion, k, place=ROUND_FACE_WORDED if caption else ROUND_FACE, frame=False)
        if caption:
            draw_caption_on_rim(image, caption, k, latin=latin, cjk=cjk)
    else:
        image = Image.new("RGB", (big, big), PAPER)
        draw = ImageDraw.Draw(image)
        draw_face(draw, emotion, k)
        if caption:
            draw_caption(draw, caption, k, latin=latin, cjk=cjk)
    return image.resize((size, size), Image.Resampling.LANCZOS)


# --- the key badge (ring layout) ------------------------------------------------------
#
# In the original's column the answer key is a large number to the left of each
# face. On a circle there is no free side, so the number sits on a small round
# badge at the button's top left. The badge reaches past the button, so the
# picture is the button on a transparent canvas a little larger than itself.
BADGE_PAD = 0.125                 # transparent margin all round, as a share of the tile's side
BADGE_RADIUS = 0.105              # the badge's radius, likewise
BADGE_INSET = 0.03                # its centre, in from the tile's corner
BADGE_ON_RIM = 0.94               # ...or, on a round button, this far out along the disc's radius
BADGE_FILL = (42, 39, 72, 255)    # the replay button's indigo
BADGE_EDGE = (255, 255, 255, 255)
BADGE_TEXT = (255, 255, 255, 255)


def with_key_badge(tile: Image.Image, text: str, *, latin: str | None = None,
                   shape: str = TILE) -> Image.Image:
    """*tile* (a face) on a transparent canvas, a round badge showing *text* at its top left.

    On a square tile's corner; on a round button's rim (``shape=ROUND``). The
    canvas is ``1 + 2 * BADGE_PAD`` times the tile's side, the tile in its
    middle -- so a picture drawn ``1 + 2 * BADGE_PAD`` times the face's size on
    screen shows the face at its size, exactly centred.
    """
    side = tile.size[0]
    pad = round(side * BADGE_PAD)
    canvas = Image.new("RGBA", (side + 2 * pad, side + 2 * pad), (0, 0, 0, 0))
    face = tile.convert("RGBA")
    canvas.paste(face, (pad, pad), face if shape == ROUND else None)
    # The badge is drawn larger and shrunk, like the faces: a smooth edge.
    k = SUPERSAMPLE
    r = BADGE_RADIUS * side * k
    box = round(2 * r + 4 * k)
    badge = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    draw = ImageDraw.Draw(badge)
    c = box / 2.0
    draw.ellipse([c - r, c - r, c + r, c + r], fill=BADGE_EDGE)
    rim = 0.012 * side * k
    draw.ellipse([c - r + rim, c - r + rim, c + r - rim, c + r - rim], fill=BADGE_FILL)
    font = _font(latin or latin_font_path(), 1.25 * r)
    draw.text((c, c), text, font=font, fill=BADGE_TEXT, anchor="mm")
    badge = badge.resize((box // k, box // k), Image.Resampling.LANCZOS)
    if shape == ROUND:        # on the disc's rim, up and to the left of its centre
        reach = ROUND_DISC[2] / 100.0 * side * BADGE_ON_RIM / math.sqrt(2.0)
        centre = pad + side / 2.0 - reach
    else:            # just inside the tile's corner
        centre = pad + side * BADGE_INSET
    corner = round(centre - badge.size[0] / 2.0)
    canvas.alpha_composite(badge, (corner, corner))
    return canvas
