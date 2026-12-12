# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Tests for the participant-window geometry helpers (ui/geometry.py, no PsychoPy)."""

import math

import pytest

from emognition.ui.geometry import fit_within, rounded_rect_vertices, star_vertices


def test_rounded_rect_spans_exactly_its_box():
    verts = rounded_rect_vertices(0.4, 0.14, 0.05, segments=8)
    xs, ys = [v[0] for v in verts], [v[1] for v in verts]
    assert len(verts) == 4 * 9
    assert math.isclose(max(xs), 0.2) and math.isclose(min(xs), -0.2)
    assert math.isclose(max(ys), 0.07) and math.isclose(min(ys), -0.07)


def test_rounded_rect_runs_counter_clockwise():
    verts = rounded_rect_vertices(2.0, 1.0, 0.3)
    area2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(verts, verts[1:] + verts[:1]))
    assert area2 > 0                       # positive signed area = counter-clockwise


def test_rounded_rect_radius_is_clamped():
    pill = rounded_rect_vertices(1.0, 0.2, 5.0)       # radius capped at half the height
    assert math.isclose(max(v[1] for v in pill), 0.1)
    square = rounded_rect_vertices(1.0, 1.0, 0.0)
    assert len(square) == 4


@pytest.mark.parametrize("size, box, expected", [
    ((2560, 1600), (1920, 1200), (1920, 1200)),   # Retina framebuffer -> capped
    ((1280, 800), (1920, 1200), (1280, 800)),     # never enlarged
    ((3840, 2160), (1920, 1200), (1920, 1080)),   # 4K: limited by width
])
def test_fit_within(size, box, expected):
    assert fit_within(size, box) == expected


def test_fit_within_rejects_empty_sizes():
    with pytest.raises(ValueError):
        fit_within((0, 100), (10, 10))


def test_star_points_up_alternates_radii_and_runs_counter_clockwise():
    verts = star_vertices(1.0, 0.4)
    assert len(verts) == 10 and verts[0] == pytest.approx((0.0, 1.0))
    radii = [math.hypot(x, y) for x, y in verts]
    assert radii[0::2] == pytest.approx([1.0] * 5) and radii[1::2] == pytest.approx([0.4] * 5)
    area2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(verts, verts[1:] + verts[:1]))
    assert area2 > 0


def test_a_video_fills_its_box_but_is_never_decoded_larger_than_it_is():
    from emognition.ui.geometry import VIDEO_BOX_SIZE, video_place

    size, pixels = video_place(16 / 9, 1080, (1280, 720))
    assert size == pytest.approx((0.86, 0.86 * 9 / 16)) and pixels == (928, 522)
    assert video_place(16 / 9, 2160, (1280, 720))[1] == (1280, 720)          # a 4K screen: the source's own size
    tall, _ = video_place(9 / 16, 1080, (720, 1280))
    assert tall[1] == pytest.approx(VIDEO_BOX_SIZE[1]) and tall[0] < VIDEO_BOX_SIZE[0]


# -- the faces on a circle (core/layout.py's ring) ---------------------------------------

WIDTHS = [0.8, 16 / 18, 4 / 6]          # half the screen's width: 16:10 (the session's own window), 16:9, 4:3


@pytest.mark.parametrize("half_width", WIDTHS)
@pytest.mark.parametrize("n", range(1, 9))
def test_every_face_on_the_ring_is_equally_far_from_its_centre(n, half_width):
    from emognition.ui.geometry import RING_FACE, RING_RADIUS, ring_centre, ring_positions

    centre = ring_centre(half_width)
    places = ring_positions(n, centre)
    assert len(places) == n
    for x, y in places:
        assert math.isclose(math.hypot(x - centre[0], y - centre[1]), RING_RADIUS)
    # 1 is at 12 o'clock, 2 the next one clockwise (to its right).
    assert math.isclose(places[0][0], centre[0]) and places[0][1] > centre[1]
    if n >= 3:
        assert places[1][0] > places[0][0]
    for i, (x, y) in enumerate(places):
        # On the screen (1 high), clear of its right edge...
        assert x + RING_FACE / 2 < half_width and abs(y) + RING_FACE / 2 < 0.5
        # ...and no two round faces touch.
        for other in places[i + 1:]:
            assert math.hypot(x - other[0], y - other[1]) > RING_FACE + 0.01


@pytest.mark.parametrize("half_width", WIDTHS)
def test_the_stage_keeps_clear_of_the_ring_and_of_the_screens_edge(half_width):
    from emognition.ui.geometry import RING_FACE, RING_RADIUS, ring_centre, ring_stage

    (x, y), (width, height) = ring_stage(half_width)
    ring_left = ring_centre(half_width)[0] - RING_RADIUS - RING_FACE / 2
    assert x + width / 2 < ring_left and x - width / 2 > -half_width
    assert y == ring_centre(half_width)[1]                      # a video is level with the circle
    assert width <= 0.86 and height == 0.66


def test_a_video_is_as_large_beside_the_ring_as_beside_the_column_where_the_screen_has_room():
    from emognition.ui.geometry import VIDEO_BOX_SIZE, ring_stage, video_place

    for half_width in (0.8, 16 / 18):
        _centre, box = ring_stage(half_width)
        assert box == VIDEO_BOX_SIZE
    centre, box = ring_stage(4 / 6)                             # a 4:3 screen: as wide as fits
    assert 0.6 < box[0] < 0.86
    size, _pixels = video_place(16 / 9, 1080, (1280, 720), centre=centre, box=box)
    assert math.isclose(size[0], box[0]) and math.isclose(size[0] / size[1], 16 / 9)


def test_the_column_is_the_originals_up_to_five_faces_and_shrinks_beyond():
    from emognition.ui.geometry import column_layout

    for n in range(1, 6):
        assert column_layout(n) == (0.16, 0.18)
    size, spacing = column_layout(8)
    assert math.isclose(8 * spacing, 0.90) and math.isclose(size / spacing, 0.16 / 0.18)
    assert column_layout(3, 0.2) == (0.2, 0.18)                   # a caller's own size, as before
