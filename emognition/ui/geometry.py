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
