# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Tests for asset-path resolution (pure logic, no display needed).

Note: importing emognition.ui.assets does NOT import PsychoPy -- assets.py only
touches the Emotion enum and the filesystem -- so this stays a fast, headless test.
"""

import os

import pytest
from PIL import Image

from emognition.core import Emotion
from emognition.core.backgrounds import list_pictures
from emognition.imaging import DEFAULT_MAX_LUMA, mean_luminance
from emognition.ui.assets import (
    Caption,
    audio_dir,
    background_folders,
    backgrounds_dir,
    emoticon_path,
    user_backgrounds_dir,
)

# Where the experiment draws text/buttons on a 1920x1080 frame (see
# scripts/generate_backgrounds.py): these areas must stay dark enough for white text.
_TEXT_REGIONS = [(1270, 90, 1650, 990), (470, 400, 1130, 580)]


@pytest.mark.parametrize("caption, prefix", [
    (Caption.ENGLISH, "0"),
    (Caption.MANDARIN, "1"),
    (Caption.NONE, "2"),
    (Caption.SPANISH, "3"),
])
def test_emoticon_filenames_follow_prefix_convention(caption, prefix):
    path = emoticon_path(Emotion.HAPPY, caption)
    assert os.path.basename(path) == f"{prefix}happy.png"


@pytest.mark.parametrize("emotion", list(Emotion))
def test_every_emoticon_file_exists(emotion):
    # All five faces must exist in the default (no-caption) style.
    assert os.path.exists(emoticon_path(emotion, Caption.NONE))


def test_audio_dir_has_ten_reference_clips():
    wavs = [f for f in os.listdir(audio_dir()) if f.endswith(".wav")]
    assert len(wavs) == 10


def test_the_audiovisual_samples_are_sixteen_ready_pairs_with_their_credit():
    """Sixteen RAVDESS recordings (2 actors x 8 emotions), each a video and its sound, in step."""
    import json

    from emognition.audio.preprocess import folder_sources
    from emognition.core import Sex
    from emognition.core.databases import read_dataset_description, source_line
    from emognition.naming import scan_stimuli
    from emognition.ui.assets import audiovisual_dir, resolve_stimulus_dir
    from emognition.config import BUNDLED_AUDIOVISUAL

    folder = audiovisual_dir()
    assert resolve_stimulus_dir(BUNDLED_AUDIOVISUAL) == folder
    stimuli = scan_stimuli(folder)
    assert len(stimuli) == 16 and all(s.has_video and s.filename.endswith(".wav") for s in stimuli)
    assert sorted((s.emotion, s.sex) for s in stimuli) == sorted(
        (e, sex) for e in Emotion for sex in (Sex.MALE, Sex.FEMALE))
    assert all(not s.problem and not s.sound_in_video for s in folder_sources(folder))
    readme = open(os.path.join(folder, "README.md"), encoding="utf-8").read()
    for credit in ("Livingstone", "Russo", "10.5281/zenodo.1188976", "CC BY-NC-SA 4.0",
                   "re-encoded", "byte-for-byte"):
        assert credit in readme
    # Each file's original RAVDESS name is in files.tsv, which ships (stimuli.tsv is never committed).
    import csv
    rows = list(csv.DictReader(open(os.path.join(folder, "files.tsv"), encoding="utf-8"), delimiter="\t"))
    assert len(rows) == 16 and all(r["source_video"].startswith("01-01-") and r["source_file"].startswith("03-01-")
                                   for r in rows)
    assert "files.tsv" in readme and "stimuli.tsv" not in readme
    description = read_dataset_description(folder)
    assert description["License"] == "CC-BY-NC-SA-4.0" and "RAVDESS" in source_line(description)
    assert json.loads(open(os.path.join(folder, "dataset_description.json"), encoding="utf-8").read())


def test_bundled_backgrounds_are_present():
    import re

    names = [os.path.basename(p) for p in list_pictures(backgrounds_dir())]
    assert len(names) == 30 and names[:5] == [
        "01-starry-night.jpg", "02-under-the-sea.jpg", "03-rolling-hills.jpg",
        "04-soft-bubbles.jpg", "05-classic-purple.jpg",
    ]
    assert all(re.fullmatch(rf"{i:02d}-[a-z-]+\.jpg", n) for i, n in enumerate(names, start=1))


@pytest.mark.parametrize("path", list_pictures(backgrounds_dir()))
def test_bundled_background_is_calm_enough_for_white_text(path):
    with Image.open(path) as img:
        assert img.size == (1920, 1080) and img.mode == "RGB"
        assert mean_luminance(img) <= DEFAULT_MAX_LUMA
        for box in _TEXT_REGIONS:
            assert mean_luminance(img.crop(box)) <= DEFAULT_MAX_LUMA


def test_background_folders_are_bundled_then_user():
    bundled, user = background_folders()
    assert bundled == backgrounds_dir()
    assert user == user_backgrounds_dir() and user.endswith(os.path.join(".emognition", "backgrounds"))



@pytest.mark.parametrize("caption", list(Caption))
@pytest.mark.parametrize("emotion", list(Emotion))
def test_every_emoticon_is_a_sharp_opaque_square(caption, emotion):
    """512 px, drawn by scripts/generate_buttons.py: crisp at any screen size."""
    from PIL import Image

    with Image.open(emoticon_path(emotion, caption)) as im:
        assert im.size[0] == im.size[1] >= 256
        assert im.convert("RGBA").getpixel((0, 0)) == (255, 255, 255, 255)   # white tile



@pytest.mark.parametrize("caption", list(Caption))
@pytest.mark.parametrize("emotion", list(Emotion))
def test_every_emoticon_also_comes_as_a_round_button(caption, emotion):
    """For the circle of faces: a white disc, clear outside it (drawn by scripts/generate_buttons.py)."""
    from PIL import Image

    path = emoticon_path(emotion, caption, shape="round")
    assert os.path.basename(os.path.dirname(path)) == "round"
    with Image.open(path) as im:
        assert im.mode == "RGBA" and im.size[0] == im.size[1] >= 256
        assert im.getpixel((1, 1))[3] == 0                                  # outside the disc
        assert im.getpixel((im.size[0] // 2, im.size[1] // 12)) == (255, 255, 255, 255)   # on it


def test_replay_button_is_a_sharp_tile_with_clear_corners():
    from PIL import Image

    from emognition.ui.assets import replay_button_path

    with Image.open(replay_button_path()) as im:
        rgba = im.convert("RGBA")
        assert rgba.size[0] == rgba.size[1] >= 256
        assert rgba.getpixel((0, 0))[3] == 0                     # rounded tile: clear corner
        assert rgba.getpixel((rgba.size[0] // 2, rgba.size[1] // 20))[3] == 255
