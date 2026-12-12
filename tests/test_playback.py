# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""How a session presents its stimuli, and what one trial plays."""

from emognition.core.playback import Modality, Playback


def test_the_three_ways_to_present_a_stimulus():
    assert [m.value for m in Modality] == ["audio", "av", "video"]
    assert [m.label for m in Modality] == ["Audio only", "Audiovisual", "Video only"]   # the field's own terms
    assert Modality.AV.has_picture and Modality.AV.has_sound
    assert not Modality.AUDIO.has_picture and not Modality.VIDEO.has_sound


def test_a_playback_with_and_without_a_picture():
    assert not Playback(sound="x.wav", duration_s=1.2).has_video
    assert Playback(sound="x.wav", video="x.mp4", video_start_s=0.91, duration_s=1.7).has_video
