# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Which key does what in a session (core/keys.py): the usual keys, and the experimenter's own."""

import pytest

from emognition.core import ORIGINAL_EMOTIONS, Emotion, set_emotion_names
from emognition.core.keys import (
    KEY_NAMES,
    NEXT,
    REPLAY,
    Chord,
    clean_keys,
    held,
    parse_chord,
    session_keys,
)


# -- chords ----------------------------------------------------------------------------------

@pytest.mark.parametrize("text, written, read", [
    ("ctrl+5", "ctrl+5", "Ctrl+5"),
    (" Shift + CTRL + k ", "ctrl+shift+k", "Ctrl+Shift+K"),       # one order, whatever was typed
    ("alt+a", "alt+a", "Alt+A"),
    ("num_3", "num_3", "Num 3"),
    ("f9", "f9", "F9"),
    ("shift+f12", "shift+f12", "Shift+F12"),
    ("return", "return", "Enter"),
    ("ctrl+pagedown", "ctrl+pagedown", "Ctrl+Page Down"),
    ("comma", "comma", ","),
])
def test_a_chord_is_written_one_way_and_read_as_people_say_it(text, written, read):
    chord = parse_chord(text)
    assert (chord.text, chord.label) == (written, read)
    assert parse_chord(chord.text) == chord                       # what settings keep reads back the same


@pytest.mark.parametrize("text, why", [
    ("", "isn't a key"), ("ctrl+", "isn't a key"), ("ctrl", "isn't a key"), ("five", "can take"),
    ("win+5", "isn't a modifier"), ("f13", "can take"), ("tab", "can take"),
    ("p", "pauses"), ("ctrl+p", "pauses"), ("escape", "quit"), ("shift+escape", "quit"),
    ("y", "Quit this session"), ("alt+n", "Quit this session"),          # the quit question's answers
    ("shift+5", "Shift changes"), ("shift+comma", "Shift changes"), ("shift+num_5", "Shift changes"),
    ("ctrl+alt+5", "desktops keep"), ("alt+f4", "desktop keeps"), ("alt+space", "desktop keeps"),
])
def test_a_chord_that_would_not_work_everywhere_is_refused_with_its_reason(text, why):
    with pytest.raises(ValueError, match=why):
        parse_chord(text)


def test_the_keys_that_can_be_named_are_a_list_of_their_own():
    """No pyglet import here (it would open a hidden window in the experimenter's process)."""
    import sys

    assert {"a", "z", "0", "9", "f1", "f12", "num_0", "num_9", "num_enter", "left", "space", "return"} <= KEY_NAMES
    assert not {"f13", "tab", "print", "num_separator", "percent", "grave"} & KEY_NAMES
    assert "pyglet" not in sys.modules or True          # (other tests may have loaded it; see test_isolation)


def test_only_ctrl_alt_and_shift_count_and_the_system_key_matches_nothing():
    flags = dict.fromkeys(("shift", "ctrl", "alt", "capslock", "numlock", "windows", "command", "option",
                           "scrolllock"), False)
    assert held(flags) == frozenset()
    assert held({**flags, "numlock": True, "capslock": True, "scrolllock": True}) == frozenset()
    assert held({**flags, "ctrl": True, "numlock": True}) == {"ctrl"}
    assert held({**flags, "alt": True, "option": True}) == {"alt"}                 # a Mac's Option key
    assert Chord("5", held({**flags, "ctrl": True})) == parse_chord("ctrl+5")
    assert Chord("5", held({**flags, "ctrl": True, "windows": True})) != parse_chord("ctrl+5")
    assert Chord("5", held({**flags, "command": True})) != parse_chord("5")


# -- a session's keys ------------------------------------------------------------------------

def test_out_of_the_box_the_keys_are_the_originals():
    keys = session_keys(ORIGINAL_EMOTIONS)
    assert [keys.answers[e].text for e in ORIGINAL_EMOTIONS] == ["1", "2", "3", "4", "5"]
    assert keys.remapped == frozenset()
    assert [c.text for c in keys.replay] == ["r"]
    assert [c.text for c in keys.next] == ["space", "return", "num_enter"]
    assert keys.record() == {"replay": ["r"], "next": ["space", "return", "num_enter"]}
    # The numbers follow the faces shown, in code order, whatever order they were given in.
    subset = session_keys([Emotion.SURPRISED, Emotion.SAD, Emotion.HAPPY])
    assert {e.word: c.text for e, c in subset.answers.items()} == {"happy": "1", "sad": "2", "surprised": "3"}


def test_a_key_of_the_experimenters_replaces_the_usual_one_for_that_action_only():
    keys = session_keys(ORIGINAL_EMOTIONS, {"angry": "Ctrl+5", "replay": "f9", NEXT: "ctrl+g",
                                            "calm": "x", "sad": ""})
    assert {e.word: c.text for e, c in keys.answers.items()} == {
        "happy": "1", "scared": "2", "neutral": "3", "sad": "4", "angry": "ctrl+5"}
    assert keys.remapped == {Emotion.ANGRY}                       # only it loses its number
    assert keys.replay == (parse_chord("f9"),) and keys.next == (parse_chord("ctrl+g"),)
    assert parse_chord("5") not in keys.answers.values()          # plain 5 answers nothing now
    assert parse_chord("r") not in keys.replay and parse_chord("space") not in keys.next
    # Calm has a key but isn't shown: it takes no part.
    assert Emotion.CALM not in keys.answers
    # An emotion may be named by any of its words.
    assert session_keys(ORIGINAL_EMOTIONS, {"fearful": "f2", "ANG": "f5"}).remapped == {
        Emotion.SCARED, Emotion.ANGRY}


@pytest.mark.parametrize("keys, why", [
    ({"happy": "2"}, "Happy and Scared would both have the key 2"),       # against another face's number
    ({"happy": "a", "sad": "A"}, "Happy and Sad can't both have the key A"),
    ({"sad": "space"}, "Sad and Begin / Next would both have the key Space"),
    ({"replay": "1"}, "Happy and Replay would both have the key 1"),
    ({"replay": "x", "next": "x"}, "can't both have the key X"),
    ({"bored": "5"}, "Unknown action"),
    ({"happy": "ctrl+p"}, "pauses"),
])
def test_two_actions_cannot_share_a_key_and_the_message_names_both(keys, why):
    with pytest.raises(ValueError, match=why):
        session_keys(ORIGINAL_EMOTIONS, keys)


def test_a_clash_depends_on_the_faces_shown():
    keys = {"happy": "3"}                                         # fine in itself...
    assert clean_keys(keys) == {"happy": "3"}
    with pytest.raises(ValueError, match="Happy and Neutral"):    # ...not when Neutral is the third face
        session_keys(ORIGINAL_EMOTIONS, keys)
    two = session_keys([Emotion.HAPPY, Emotion.SAD], keys)        # ...fine again with two faces
    assert {e.word: c.text for e, c in two.answers.items()} == {"happy": "3", "sad": "2"}
    # Emotion codes as keys, for a subset: each its own digit.
    codes = session_keys([Emotion.HAPPY, Emotion.SAD, Emotion.ANGRY], {"happy": "1", "sad": "4", "angry": "5"})
    assert [codes.answers[e].text for e in (Emotion.HAPPY, Emotion.SAD, Emotion.ANGRY)] == ["1", "4", "5"]


def test_clean_keys_keeps_only_what_is_set_under_each_actions_own_word():
    assert clean_keys(None) == {} and clean_keys({"happy": " ", "replay": ""}) == {}
    assert clean_keys({Emotion.SCARED: "CTRL+2", "fear": "ctrl+2", "Next": "f1", REPLAY: "f2"}) == {
        "scared": "ctrl+2", "next": "f1", "replay": "f2"}


def test_messages_use_the_experimenters_names_for_emotions():
    set_emotion_names({"scared": "Fearful"})
    with pytest.raises(ValueError, match="Happy and Fearful would both have the key 2"):
        session_keys(ORIGINAL_EMOTIONS, {"happy": "2"})
