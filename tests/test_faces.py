# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The emoticon faces (imaging/faces.py): one drawing for the bundled pictures and a renamed face."""

import os

import pytest
from PIL import Image, ImageChops

from emognition.core import EMOTIONS_IN_ORDER, Emotion, set_emotion_names
from emognition.imaging.faces import (
    BADGE_PAD,
    CAPTIONS,
    FACE_NAMES,
    FACES,
    LATIN_SIZE,
    ROUND,
    ROUND_LATIN_SIZE,
    ROUND_MIN_LATIN_SIZE,
    CaptionError,
    caption_problem,
    latin_caption_size,
    render_face,
    undrawable,
    with_key_badge,
)
from emognition.ui.assets import Caption, emoticon_image, emoticon_path


def _same(a: Image.Image, b: Image.Image) -> bool:
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None


def _difference(a: Image.Image, b: Image.Image) -> str:
    """"" if the two pictures are the same; else how they differ, and with what the text was set."""
    from PIL import __version__, features

    difference = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L")
    box = difference.getbbox()
    if box is None:
        return ""
    values = list(difference.getdata())
    return (f"{sum(1 for v in values if v)} pixels differ, by up to {max(values)} of 255, within {box} "
            f"(Pillow {__version__}, raqm {features.check('raqm')} {features.version('raqm')}, "
            f"FreeType {features.version('freetype2')}, HarfBuzz {features.version('harfbuzz')})")


def test_every_emotion_has_a_face_and_a_word_in_every_caption_set():
    assert FACE_NAMES == tuple(e.word for e in EMOTIONS_IN_ORDER) and set(FACES) == set(FACE_NAMES)
    for prefix, words in CAPTIONS.items():
        if words is not None:
            assert set(words) == set(FACE_NAMES), prefix
            assert len(set(words.values())) == len(FACE_NAMES), prefix       # no two faces share a word
    assert {c.value for c in Caption} == set(CAPTIONS)


@pytest.mark.parametrize("emotion", list(Emotion))
def test_the_bundled_pictures_are_what_the_drawing_draws(emotion):
    """So a face drawn for a renamed emotion sits among the bundled ones without a seam."""
    with Image.open(emoticon_path(emotion, Caption.NONE)) as bundled:
        assert not _difference(render_face(emotion.word), bundled)
    with Image.open(emoticon_path(emotion, Caption.ENGLISH)) as bundled:
        assert not _difference(render_face(emotion.word, CAPTIONS["0"][emotion.word]), bundled)
    with Image.open(emoticon_path(emotion, Caption.SPANISH)) as bundled:
        assert not _difference(render_face(emotion.word, CAPTIONS["3"][emotion.word]), bundled)


def test_a_caption_is_set_the_same_way_on_every_computer(monkeypatch):
    """Pillow's finer text layout (Raqm) is there on some computers only -- most Linux desktops, not
    its Windows and macOS builds -- and spaces letters differently: a caption must not depend on it.
    (Found when these tests first ran on Windows and macOS: every bundled caption differed.)"""
    from PIL import ImageFont

    from emognition.imaging import faces

    asked = set()
    truetype = ImageFont.truetype

    def spy(*args, **kwargs):
        asked.add(kwargs.get("layout_engine"))
        return truetype(*args, **kwargs)

    monkeypatch.setattr(ImageFont, "truetype", spy)
    faces._font.cache_clear()
    try:
        tile = render_face("scared", "fearful")
        render_face("scared", "fearful", shape=ROUND)
        with_key_badge(tile, "1")
    finally:
        faces._font.cache_clear()
    assert asked == {ImageFont.Layout.BASIC}


def test_a_letter_and_its_accent_are_drawn_as_one_character():
    """Typed as two (e + a combining accent), a name would otherwise get its accent beside the letter."""
    assert not _difference(render_face("calm", "sere\u0301n"), render_face("calm", "ser\u00e9n"))
    assert not _difference(render_face("calm", "sere\u0301n", shape=ROUND), render_face("calm", "ser\u00e9n", shape=ROUND))


def test_the_eight_faces_are_all_different():
    faces = [render_face(word, size=128) for word in FACE_NAMES]
    for i, a in enumerate(faces):
        for b in faces[i + 1:]:
            assert not _same(a, b)


def test_a_longer_word_is_set_smaller_and_a_far_too_long_one_refused():
    assert latin_caption_size("asustado") == LATIN_SIZE                     # the bundled words fit as they are
    assert latin_caption_size("sorprendido") == LATIN_SIZE
    smaller = latin_caption_size("extremely surprised")
    assert 7.5 <= smaller < LATIN_SIZE
    with pytest.raises(CaptionError, match="too long"):
        latin_caption_size("a name nobody could read under a small face")
    assert render_face("surprised", "extremely surprised", 128).size == (128, 128)


def test_letters_the_caption_type_lacks_are_named_not_drawn_as_boxes():
    assert undrawable("grossed out é ñ я ω") == ""                          # Latin, Cyrillic, Greek
    assert undrawable("害怕 ok") == "害怕"
    with pytest.raises(CaptionError, match="害"):
        render_face("scared", "害怕", 64)


def test_a_renamed_emotion_gets_its_name_under_its_face_in_english_only():
    assert emoticon_image(Emotion.SCARED, Caption.ENGLISH) == emoticon_path(Emotion.SCARED, Caption.ENGLISH)
    set_emotion_names({"scared": "Fearful"})
    drawn = emoticon_image(Emotion.SCARED, Caption.ENGLISH)
    assert _same(drawn, render_face("scared", "fearful"))                   # lower case, like the bundled words
    with Image.open(emoticon_path(Emotion.SCARED, Caption.ENGLISH)) as bundled:
        assert not _same(drawn, bundled)
    # No caption, or another language's own word: the bundled picture, whatever the name.
    for caption in (Caption.NONE, Caption.SPANISH, Caption.MANDARIN):
        assert emoticon_image(Emotion.SCARED, caption) == emoticon_path(Emotion.SCARED, caption)
    assert emoticon_image(Emotion.HAPPY, Caption.ENGLISH) == emoticon_path(Emotion.HAPPY, Caption.ENGLISH)


def test_the_key_badge_sits_on_a_canvas_with_the_face_in_its_middle():
    with Image.open(emoticon_path(Emotion.HAPPY, Caption.NONE)) as tile:
        tile = tile.convert("RGB")
    badged = emoticon_image(Emotion.HAPPY, Caption.NONE, key="1")
    side, pad = tile.size[0], round(tile.size[0] * BADGE_PAD)
    assert badged.mode == "RGBA" and badged.size == (side + 2 * pad, side + 2 * pad)
    assert badged.getpixel((2, badged.size[1] - 2))[3] == 0                 # the margin is transparent
    assert badged.getpixel((pad + side // 2, pad + side - 4)) == (255, 255, 255, 255)   # the tile, untouched
    # The face itself is unchanged away from the badge's corner.
    inner = badged.crop((pad + side // 4, pad + side // 4, pad + side, pad + side))
    assert _same(inner, tile.crop((side // 4, side // 4, side, side)))
    # ...and the corner carries the badge: dark, opaque, reaching past the tile.
    assert badged.getpixel((pad - 8, pad + 6))[3] == 255
    assert _same(with_key_badge(tile, "1"), badged) and not _same(with_key_badge(tile, "2"), badged)


# -- the round button (the circle of faces) ---------------------------------------------------

@pytest.mark.parametrize("emotion", list(Emotion))
def test_the_bundled_round_buttons_are_what_the_drawing_draws(emotion):
    for caption, prefix in ((Caption.NONE, None), (Caption.ENGLISH, "0"), (Caption.SPANISH, "3")):
        text = CAPTIONS[prefix][emotion.word] if prefix else None
        with Image.open(emoticon_path(emotion, caption, shape="round")) as bundled:
            drawn = render_face(emotion.word, text, shape=ROUND)
            assert bundled.mode == drawn.mode == "RGBA" and bundled.size == drawn.size
            assert ImageChops.difference(bundled, drawn).getbbox() is None       # alpha too


def test_a_round_button_is_a_white_disc_clear_outside_it():
    button = render_face("happy", "happy", 256, shape=ROUND)
    assert button.getpixel((2, 2))[3] == 0 and button.getpixel((253, 253))[3] == 0      # the corners
    assert button.getpixel((128, 20)) == (255, 255, 255, 255)                          # the disc
    assert button.getpixel((128, 128))[3] == 255
    # The same face as on the tile: only where it stands differs.
    assert not _same(button, render_face("sad", "happy", 256, shape=ROUND))
    assert _same(render_face("happy", None, 256, shape=ROUND), render_face("happy", "", 256, shape=ROUND))


def test_a_word_follows_the_round_buttons_rim_where_it_has_more_room_than_under_the_tile():
    for word in ("asustado", "sorprendido", "disgusted", "grossed out"):
        assert latin_caption_size(word, shape=ROUND) == ROUND_LATIN_SIZE              # the full size
    # A long name is set smaller in both shapes, and still fits both...
    assert latin_caption_size("extremely surprised") < LATIN_SIZE
    assert ROUND_MIN_LATIN_SIZE <= latin_caption_size("extremely surprised", shape=ROUND) < ROUND_LATIN_SIZE
    assert render_face("surprised", "extremely surprised", 128, shape=ROUND).size == (128, 128)
    # ...until it would be too small to read. A name must fit both shapes: the
    # experimenter may switch layouts.
    with pytest.raises(CaptionError, match="too long"):
        latin_caption_size("W" * 24, shape=ROUND)
    assert caption_problem("fearful") == "" and caption_problem("extremely surprised") == ""
    assert "too long" in caption_problem("W" * 24)
    assert "has no" in caption_problem("害怕")


def _ink(image, box):
    """The bounding box of the dark strokes inside *box* of an RGBA button (seen on white), or None."""
    on_white = Image.alpha_composite(Image.new("RGBA", image.size, (255, 255, 255, 255)), image.convert("RGBA"))
    dark = on_white.crop(box).convert("L").point(lambda v: 255 if v < 90 else 0)
    found = dark.getbbox()
    if found is None:
        return None
    left, top, right, bottom = found
    return left + box[0], top + box[1], right + box[0], bottom + box[1]


@pytest.mark.parametrize("caption", [None, "happy", "sorprendido"])
def test_the_face_is_in_the_middle_of_its_round_button_caption_or_not(caption):
    """The face doesn't move up to make room for a word: the word goes round the rim."""
    size = 512
    button = render_face("neutral", caption, size, shape=ROUND)
    # The face circle's outline, looked for clear of the rim's lettering (the
    # upper three quarters, and the middle rows for its width).
    left, top, right, _ = _ink(button, (0, 0, size, size * 3 // 4))
    assert abs((left + right) / 2 - size / 2) <= 2                    # centred left to right...
    radius = (right - left) / 2
    assert abs((top + radius) - size / 2) <= 2                        # ...and top to bottom
    assert radius == pytest.approx((36.0 if caption is None else 30.5) / 100 * size, abs=4)


def test_a_round_buttons_word_is_centred_at_six_o_clock_inside_the_disc():
    size = 512
    plain, worded = (render_face("neutral", c, size, shape=ROUND) for c in (None, "neutral"))
    band = (0, int(size * 0.875), size, size)                         # below both faces: the rim's band
    assert _ink(plain, band) is None                                  # nothing there without a word
    left, _top, right, bottom = _ink(worded, band)
    assert abs((left + right) / 2 - size / 2) <= 8                    # as much to the left as to the right
    assert bottom < size * 0.985                                      # inside the disc's edge
    # A longer word reaches further round the rim: up its left side, where a short one leaves it bare.
    side = (0, int(size * 0.72), int(size * 0.24), size)
    assert _ink(worded, side) is None
    assert _ink(render_face("neutral", "sorprendido", size, shape=ROUND), side) is not None


def test_a_renamed_emotion_gets_its_name_in_the_round_button_too():
    set_emotion_names({"scared": "Fearful"})
    drawn = emoticon_image(Emotion.SCARED, Caption.ENGLISH, shape="round")
    assert drawn.mode == "RGBA" and _same(drawn, render_face("scared", "fearful", shape=ROUND))
    assert emoticon_image(Emotion.HAPPY, Caption.ENGLISH, shape="round") == emoticon_path(
        Emotion.HAPPY, Caption.ENGLISH, shape="round")
    assert emoticon_path(Emotion.HAPPY, Caption.ENGLISH, shape="round").endswith(
        os.path.join("images", "round", "0happy.png"))


def test_the_round_buttons_key_badge_sits_on_its_rim():
    with Image.open(emoticon_path(Emotion.HAPPY, Caption.NONE, shape="round")) as im:
        button = im.convert("RGBA")
    badged = emoticon_image(Emotion.HAPPY, Caption.NONE, key="3", shape="round")
    side, pad = button.size[0], round(button.size[0] * BADGE_PAD)
    assert badged.size == (side + 2 * pad, side + 2 * pad)
    assert badged.getpixel((2, 2))[3] == 0                                    # the canvas's corner: clear
    assert badged.getpixel((pad + side // 2, pad + side // 2))[3] == 255      # the button, in the middle
    # Up and to the left of the centre, on the rim: the badge (dark, opaque).
    reach = round(0.49 * side * 0.94 / 2 ** 0.5)
    centre = pad + side // 2 - reach                    # the badge's centre (where its number is)
    r, g, b, a = badged.getpixel((centre - 28, centre - 28))      # its ground, beside the number
    assert a == 255 and max(r, g, b) < 100
    assert badged.getpixel((centre, centre))[3] == 255
    # ...and the opposite side of the rim has none.
    assert badged.getpixel((pad + side // 2 + reach + 28, pad + side // 2 + reach + 28))[3] == 0


def test_the_replay_button_comes_round_as_well():
    from emognition.ui.assets import replay_button_path

    with Image.open(replay_button_path("round")) as im:
        assert im.mode == "RGBA" and im.size[0] == im.size[1] >= 256
        assert im.getpixel((3, 3))[3] == 0 and im.getpixel((im.size[0] // 2, 20))[3] == 255
    assert replay_button_path() != replay_button_path("round")
