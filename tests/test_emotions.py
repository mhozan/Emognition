# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The eight emotions: codes that never move, words that name them, names a lab may give them."""

import csv

import pytest

from emognition.core import (
    EMOTIONS_IN_ORDER,
    ORIGINAL_EMOTIONS,
    Emotion,
    Response,
    Sex,
    Stimulus,
    clean_emotion_names,
    confusion_matrix,
    emotion_from_word,
    emotion_names,
    emotions_scored,
    parse_stimulus_filename,
    set_emotion_names,
    summarize,
)
from emognition.core.emotions import MAX_NAME_LENGTH


def _resp(true: Emotion, chosen: "Emotion | None") -> Response:
    stim = Stimulus(path=f"x_{true.tag}_f.wav", emotion=true, sex=Sex.FEMALE)
    return Response(stim, chosen, 1.5 if chosen else None, 0.5 if chosen else None)


# -- codes and words ---------------------------------------------------------------------

def test_the_original_five_keep_their_codes_and_three_follow():
    """A decade of reports wrote 1..5 for these five: they may never move."""
    assert [(int(e), e.name) for e in EMOTIONS_IN_ORDER] == [
        (1, "HAPPY"), (2, "SCARED"), (3, "NEUTRAL"), (4, "SAD"), (5, "ANGRY"),
        (6, "CALM"), (7, "DISGUSTED"), (8, "SURPRISED")]
    assert ORIGINAL_EMOTIONS == EMOTIONS_IN_ORDER[:5]
    assert [e.tag for e in EMOTIONS_IN_ORDER] == ["hap", "sca", "neu", "sad", "ang", "cal", "dis", "sur"]


def test_an_emotion_is_named_by_its_word_its_tag_or_a_databases_word():
    assert emotion_from_word("Happy") is Emotion.HAPPY and emotion_from_word(" ANG ") is Emotion.ANGRY
    assert emotion_from_word("fearful") is emotion_from_word("fear") is Emotion.SCARED
    assert emotion_from_word("disgust") is Emotion.DISGUSTED and emotion_from_word("surprise") is Emotion.SURPRISED
    assert emotion_from_word("contempt") is None and emotion_from_word("") is None


@pytest.mark.parametrize("name, emotion", [("01_cal_f.wav", Emotion.CALM), ("01_DIS_M.mp4", Emotion.DISGUSTED),
                                           ("a_b_sur_u.wav", Emotion.SURPRISED)])
def test_legacy_names_read_the_three_newer_tags(name, emotion):
    stim = parse_stimulus_filename(name)
    assert stim is not None and stim.emotion is emotion


# -- the tables a session's reports show ---------------------------------------------------

def test_a_session_of_the_original_five_keeps_the_originals_five_by_five():
    responses = [_resp(Emotion.HAPPY, Emotion.HAPPY), _resp(Emotion.SAD, Emotion.ANGRY), _resp(Emotion.SAD, None)]
    assert emotions_scored(responses) == ORIGINAL_EMOTIONS
    matrix = confusion_matrix(responses)
    assert len(matrix) == 5 and all(len(row) == 5 for row in matrix)
    assert matrix[0][0] == 1 and matrix[3][4] == 1 and sum(map(sum, matrix)) == 2
    summary = summarize(responses)
    assert summary.emotion_order == ORIGINAL_EMOTIONS and set(summary.per_emotion) == set(ORIGINAL_EMOTIONS)


def test_a_newer_emotion_joins_the_tables_when_it_is_played_or_chosen():
    responses = [_resp(Emotion.HAPPY, Emotion.SURPRISED), _resp(Emotion.CALM, Emotion.CALM)]
    order = emotions_scored(responses)
    assert order == (*ORIGINAL_EMOTIONS, Emotion.CALM, Emotion.SURPRISED)      # code order; disgusted took no part
    summary = summarize(responses)
    assert summary.emotion_order == order and len(summary.confusion) == 7
    assert summary.confusion[0][6] == 1 and summary.confusion[5][5] == 1
    assert summary.per_emotion[Emotion.CALM].n_correct == 1
    assert set(summary.unbiased_hit_rate) == set(order)


# -- names ---------------------------------------------------------------------------------

def test_a_name_replaces_the_built_in_one_wherever_people_read_it():
    assert Emotion.SCARED.label == "Scared" and emotion_names() == {}
    in_force = set_emotion_names({"scared": "  Fearful ", Emotion.ANGRY: "Mad", "calm": "Calm", "sad": ""})
    assert in_force == {Emotion.SCARED: "Fearful", Emotion.ANGRY: "Mad"}       # built-in or blank: not a rename
    assert (Emotion.SCARED.label, Emotion.ANGRY.label, Emotion.CALM.label) == ("Fearful", "Mad", "Calm")
    # ...and nothing a file or a data set relies on moves.
    assert (Emotion.SCARED.word, Emotion.SCARED.tag, int(Emotion.SCARED)) == ("scared", "sca", 2)
    assert Emotion.SCARED.default_label == "Scared"
    set_emotion_names(None)
    assert Emotion.SCARED.label == "Scared"


@pytest.mark.parametrize("names, why", [
    ({"scared": "Sad"}, "can't both be called"),                 # another emotion's built-in name
    ({"calm": "mad", "angry": "Mad"}, "can't both be called"),   # two the same, whatever the case
    ({"scared": "x" * (MAX_NAME_LENGTH + 1)}, "too long"),
    ({"bored": "Bored"}, "Unknown emotion"),
])
def test_a_name_that_would_confuse_is_refused_and_changes_nothing(names, why):
    set_emotion_names({"scared": "Fearful"})
    with pytest.raises(ValueError, match=why):
        set_emotion_names(names)
    assert emotion_names() == {Emotion.SCARED: "Fearful"}
    with pytest.raises(ValueError, match=why):
        clean_emotion_names(names)


def test_two_emotions_may_swap_names_only_if_they_end_up_different():
    assert clean_emotion_names({"scared": "Afraid", "sad": "Unhappy"}) == {
        Emotion.SCARED: "Afraid", Emotion.SAD: "Unhappy"}
    with pytest.raises(ValueError):
        clean_emotion_names({"happy": "Sad"})                    # Sad is still called Sad
    assert clean_emotion_names({"happy": "Sad", "sad": "Blue"}) == {Emotion.HAPPY: "Sad", Emotion.SAD: "Blue"}


def test_a_name_typed_with_a_separate_accent_is_kept_as_the_one_letter_it_reads_as():
    """(A caption is drawn letter by letter: left as two characters, the accent would stand beside its letter.)"""
    assert clean_emotion_names({"calm": "Sere\u0301n"}) == {Emotion.CALM: "Ser\u00e9n"}
    with pytest.raises(ValueError, match="both be called"):          # the two spellings are one name
        clean_emotion_names({"calm": "Sere\u0301n", "sad": "Ser\u00e9n"})


def test_reports_say_the_labs_word_and_keep_the_code(tmp_path):
    from emognition.reports import render_html_report, write_csv_report, write_excel_report
    from openpyxl import load_workbook

    set_emotion_names({"scared": "Fearful"})
    responses = [_resp(Emotion.SCARED, Emotion.SCARED), _resp(Emotion.HAPPY, Emotion.SCARED)]
    html = render_html_report(responses)
    assert "Fearful" in html and "Scared" not in html
    trials, summary = write_csv_report(responses, str(tmp_path / "r.csv"))
    rows = list(csv.DictReader(open(trials, newline="", encoding="utf-8")))
    assert (rows[0]["true_emotion"], rows[0]["true_code"], rows[1]["chosen_emotion"], rows[1]["chosen_code"]) == (
        "Fearful", "2", "Fearful", "2")
    assert "Fearful" in open(summary, encoding="utf-8").read()
    legend = load_workbook(write_excel_report(responses, str(tmp_path / "r.xlsx")))["Pressed Keys"]
    assert [legend.cell(row=r, column=11).value for r in range(2, 7)] == [
        "1: Happy", "2: Fearful", "3: Neutral", "4: Sad", "5: Angry"]
    assert legend.cell(row=7, column=11).value is None           # no newer emotion took part: no line for one
