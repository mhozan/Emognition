# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Small pure-geometry helpers for the participant window (no PsychoPy import).

Kept apart from the drawing code so the arithmetic is testable headless, and so
shapes are computed once (PsychoPy tessellates a ShapeStim when its vertices are
set; reusing precomputed vertices keeps that out of the frame loop).
"""

from __future__ import annotations

import math


def rounded_rect_vertices(
    width: float,
    height: float,
    radius: float,
    *,
    segments: int = 8,
) -> list[tuple[float, float]]:
    """Outline of a *width* x *height* rectangle with rounded corners, centred on 0.

    Vertices run counter-clockwise starting at the top-right corner; each corner
    arc uses ``segments`` steps. The radius is clamped so it never exceeds half
    of either side (a pill shape at most).
    """
    half_w, half_h = width / 2.0, height / 2.0
    r = max(0.0, min(radius, half_w, half_h))
    if r == 0.0:
        return [(half_w, half_h), (-half_w, half_h), (-half_w, -half_h), (half_w, -half_h)]
    corners = [                       # (arc centre x, arc centre y, start angle in degrees)
        (half_w - r, half_h - r, 0.0),
        (-half_w + r, half_h - r, 90.0),
        (-half_w + r, -half_h + r, 180.0),
        (half_w - r, -half_h + r, 270.0),
    ]
    vertices: list[tuple[float, float]] = []
    for cx, cy, start in corners:
        for step in range(segments + 1):
            angle = math.radians(start + 90.0 * step / segments)
            vertices.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    return vertices


def star_vertices(outer: float, inner: float | None = None, points: int = 5) -> list[tuple[float, float]]:
    """Outline of a *points*-pointed star centred on 0, its first tip straight up.

    Alternates tips (radius *outer*) and notches (radius *inner*, by default the
    classic 0.38 of the outer radius), counter-clockwise: ``2 * points`` vertices.
    """
    inner = outer * 0.38 if inner is None else inner
    vertices = []
    for k in range(2 * points):
        radius = outer if k % 2 == 0 else inner
        angle = math.pi / 2 + math.pi * k / points
        vertices.append((radius * math.cos(angle), radius * math.sin(angle)))
    return vertices


def fit_within(size: tuple[float, float], box: tuple[float, float]) -> tuple[int, int]:
    """Scale *size* down (never up) to fit inside *box*, keeping its aspect ratio.

    Used to cap background textures: calm pictures don't need 4K/Retina detail,
    and a smaller texture decodes and uploads faster (the GPU scales it smoothly).
    """
    w, h = float(size[0]), float(size[1])
    if w <= 0 or h <= 0:
        raise ValueError(f"size must be positive, got {size}")
    scale = min(1.0, box[0] / w, box[1] / h)
    return max(1, round(w * scale)), max(1, round(h * scale))


# Where a trial's video goes, in 'height' units: the free area left of the emotion
# faces, between the stars/LED above and the replay button below. It is where the
# prompt usually stands; the prompt makes way while a clip plays.
VIDEO_BOX_CENTRE = (-0.19, 0.03)
VIDEO_BOX_SIZE = (0.86, 0.66)


def video_place(aspect: float, pixels_per_unit: float, source: tuple[int, int],
                *, centre: tuple[float, float] = VIDEO_BOX_CENTRE,
                box: tuple[float, float] = VIDEO_BOX_SIZE) -> tuple[tuple[float, float], tuple[int, int]]:
    """Where a video of *aspect* (width/height) is shown, and at how many pixels.

    Returns ``(size in units, size in pixels)``: as large as the box allows,
    keeping the aspect; the pixel size is even and never larger than the
    *source* (a small clip is decoded at its own size and scaled up by the GPU).
    """
    width, height = box
    if width / height > aspect:
        width = height * aspect
    else:
        height = width / aspect
    px_w, px_h = width * pixels_per_unit, height * pixels_per_unit
    if px_w > source[0] or px_h > source[1]:
        px_w, px_h = fit_within((px_w, px_h), source)
    return (width, height), (max(2, int(px_w) // 2 * 2), max(2, int(px_h) // 2 * 2))


# -- the faces on a circle ---------------------------------------------------------------
#
# The ring layout (core/layout.py): the faces on a circle at the right of the
# screen, every one the same distance from its centre, where the pointer is put
# when the answer opens. What a trial shows -- the prompt, a video -- keeps the
# rest of the screen, to the ring's left (the "stage"), as it does beside the
# original's column. In 'height' units the screen is 1 high and ``2 *
# half_width`` wide (1.6 for the session's own 1280 x 800 window).
RING_RADIUS = 0.225           # the circle's centre to each face's centre
RING_FACE = 0.15              # a face's diameter (they are round)
RING_Y = 0.03                 # the circle's centre, level with a video's
RING_MARGIN = 0.03            # kept clear at the screen's edge, and between the ring and the stage
STAGE_WIDTH = 0.86            # the most a video is given (as beside the column)
STAGE_HEIGHT = 0.66


def ring_centre(half_width: float) -> tuple[float, float]:
    """The circle's centre: as far right as leaves the faces clear of the screen's edge."""
    return half_width - RING_MARGIN - RING_RADIUS - RING_FACE / 2.0, RING_Y


def ring_positions(n: int, centre: tuple[float, float],
                   radius: float = RING_RADIUS) -> list[tuple[float, float]]:
    """Where *n* faces go on the circle round *centre*: the first at 12 o'clock, then clockwise.

    Like a clock face, so the key numbers read round in order; every position
    is exactly *radius* from *centre*.
    """
    if n <= 0:
        return []
    return [(centre[0] + radius * math.sin(2 * math.pi * i / n),
             centre[1] + radius * math.cos(2 * math.pi * i / n)) for i in range(n)]


def ring_stage(half_width: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """(centre, size) of the stage: what is left of the screen to the ring's left.

    Never wider than a video is given beside the column, so a clip is the same
    size in both layouts wherever the screen has room (16:10 and wider); on a
    narrower screen it is as wide as fits.
    """
    left = -half_width + RING_MARGIN
    right = ring_centre(half_width)[0] - RING_RADIUS - RING_FACE / 2.0 - RING_MARGIN
    width = max(0.2, min(STAGE_WIDTH, right - left))
    return ((left + right) / 2.0, RING_Y), (width, STAGE_HEIGHT)


def column_layout(n: int, size: float = 0.16, spacing: float = 0.18,
                  room: float = 0.90) -> tuple[float, float]:
    """(face size, spacing) for *n* faces in the original's column.

    Up to five faces it is the original's own (0.16 high, 0.18 apart); more are
    drawn smaller, in proportion, so the column still fits the screen's height.
    """
    if n * spacing <= room:
        return size, spacing
    scale = room / (n * spacing)
    return size * scale, spacing * scale
