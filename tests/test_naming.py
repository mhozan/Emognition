# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Tests for the BIDS-inspired naming + manifest (filenames only, no audio)."""

import os

from emognition.core import Emotion, Sex
from emognition.naming import (
    build_manifest,
    canonical_rename_plan,
    parse_any,
    parse_canonical,
    read_manifest_tsv,
    scan_stimuli,
    StimulusRecord,
    to_canonical_filename,
    validate_against_folder,
    write_data_dictionary,
    write_manifest,
)


def _touch(folder, name):
    open(os.path.join(folder, name), "w").close()


# -- entities: canonical + legacy -----------------------------------------

def test_parse_canonical_full_entities():
    stim = parse_canonical("speaker-01_emotion-happy_sex-f_lang-en.wav")
    assert stim is not None
    assert stim.emotion is Emotion.HAPPY
    assert stim.sex is Sex.FEMALE
    assert stim.recording_id == "01"          # from the speaker entity


def test_parse_canonical_accepts_legacy_tag_and_unknown_sex():
    stim = parse_canonical("emotion-hap_sex-u.wav")   # 3-letter tag + unknown sex
    assert stim.emotion is Emotion.HAPPY
    assert stim.sex is Sex.UNKNOWN


def test_parse_canonical_requires_emotion_and_sex():
    assert parse_canonical("speaker-01_lang-en.wav") is None


def test_scan_stimuli_handles_canonical_and_legacy(tmp_path):
    _touch(tmp_path, "01_ang_f.wav")                       # legacy
    _touch(tmp_path, "speaker-02_emotion-happy_sex-m.wav")  # canonical (calibrated)
    _touch(tmp_path, "notes.wav")                           # unrecognized -> skipped
    found = scan_stimuli(str(tmp_path))
    assert len(found) == 2
    assert {s.emotion for s in found} == {Emotion.ANGRY, Emotion.HAPPY}


def test_parse_any_falls_back_to_legacy():
    stim = parse_any("01_ang_f.wav")          # legacy name, no entities
    assert stim is not None
    assert stim.emotion is Emotion.ANGRY and stim.sex is Sex.FEMALE
    assert stim.recording_id == "01"


def test_to_canonical_filename():
    name = to_canonical_filename(Emotion.ANGRY, Sex.FEMALE, speaker="03", language="en")
    assert name == "speaker-03_emotion-angry_sex-f_lang-en.wav"


# -- manifest --------------------------------------------------------------

def test_build_manifest_marks_unrecognized(tmp_path):
    _touch(tmp_path, "01_ang_f.wav")                       # legacy ok
    _touch(tmp_path, "speaker-02_emotion-happy_sex-m.wav")  # canonical ok
    _touch(tmp_path, "notes.wav")                           # unrecognized
    records = build_manifest(str(tmp_path))
    by_name = {r.filename: r for r in records}

    assert by_name["01_ang_f.wav"].emotion == "angry"
    assert by_name["speaker-02_emotion-happy_sex-m.wav"].speaker == "02"
    assert by_name["speaker-02_emotion-happy_sex-m.wav"].recognized
    assert not by_name["notes.wav"].recognized
    assert by_name["notes.wav"].include is False


def test_manifest_tsv_round_trip(tmp_path):
    _touch(tmp_path, "01_ang_f.wav")
    records = build_manifest(str(tmp_path))
    records[0].word = "hello"
    records[0].notes = "kept"
    path = write_manifest(records, str(tmp_path / "stimuli.tsv"))
    back = read_manifest_tsv(path)
    assert back[0].filename == "01_ang_f.wav"
    assert back[0].emotion == "angry" and back[0].sex == "f"
    assert back[0].word == "hello" and back[0].notes == "kept"


def test_validate_against_folder_flags_mismatches(tmp_path):
    _touch(tmp_path, "01_ang_f.wav")
    _touch(tmp_path, "02_hap_m.wav")
    records = build_manifest(str(tmp_path))
    os.remove(os.path.join(tmp_path, "02_hap_m.wav"))   # listed but now missing
    _touch(tmp_path, "03_sad_f.wav")                    # present but not listed
    missing, extra = validate_against_folder(records, str(tmp_path))
    assert missing == ["02_hap_m.wav"]
    assert extra == ["03_sad_f.wav"]


def test_canonical_rename_plan_only_changes_legacy(tmp_path):
    _touch(tmp_path, "01_ang_f.wav")                       # legacy -> needs rename
    _touch(tmp_path, "emotion-happy_sex-m.wav")            # already canonical
    records = build_manifest(str(tmp_path))
    plan = dict(canonical_rename_plan(records))
    # legacy '01_ang_f.wav': recording_id '01' becomes speaker entity
    assert plan["01_ang_f.wav"] == "speaker-01_emotion-angry_sex-f.wav"
    assert "emotion-happy_sex-m.wav" not in plan           # unchanged


def test_write_data_dictionary(tmp_path):
    path = write_data_dictionary(str(tmp_path / "stimuli.json"))
    import json
    spec = json.load(open(path, encoding="utf-8"))
    assert spec["sex"]["Levels"] == {"f": "Female", "m": "Male", "u": "Unknown"}
    assert "happy" in spec["emotion"]["Levels"]


# --- rename / manifest safety (Phase 3) -----------------------------------------

def _touch(folder, *names):
    for name in names:
        (folder / name).write_bytes(b"")


def test_legacy_prefixes_with_underscores_survive_renaming(tmp_path):
    from emognition.naming import apply_rename_plan, build_manifest, canonical_rename_plan, parse_any

    _touch(tmp_path, "subjectA_recording12_hap_f.wav", "subjectA_recording13_hap_f.wav")
    result = apply_rename_plan(str(tmp_path), canonical_rename_plan(build_manifest(str(tmp_path))))
    assert len(result.applied) == 2 and not result.skipped          # no collision
    ids = sorted(parse_any(str(tmp_path / new)).recording_id for _old, new in result.applied)
    assert ids == ["subjectA-recording12", "subjectA-recording13"]
    assert canonical_rename_plan(build_manifest(str(tmp_path))) == []   # idempotent


def test_take_and_unknown_entities_are_kept():
    from emognition.naming import StimulusRecord
    from emognition.naming.manifest import canonical_filename_for

    for name in ("speaker-01_emotion-happy_sex-f_take-2.wav",
                 "speaker-01_emotion-happy_sex-f_session-b.wav"):
        rec = StimulusRecord(filename=name, speaker="01", emotion="happy", sex="f")
        assert canonical_filename_for(rec) == name


def test_rename_reports_collisions_missing_and_unsafe_names(tmp_path):
    from emognition.naming import apply_rename_plan

    _touch(tmp_path, "a.wav", "taken.wav")
    result = apply_rename_plan(str(tmp_path), [
        ("a.wav", "taken.wav"),              # would overwrite
        ("gone.wav", "x.wav"),               # source missing
        ("../outside.wav", "y.wav"),         # not a bare name
        ("a.wav", "sub/z.wav"),              # not a bare name
    ])
    reasons = [why for _o, _n, why in result.skipped]
    assert result.applied == [] and len(reasons) == 4
    assert "already exists" in reasons[0] and "not found" in reasons[1]
    assert (tmp_path / "a.wav").exists() and (tmp_path / "taken.wav").exists()
    assert "Skipped 4" in result.summary()


def test_case_only_rename(tmp_path):
    from emognition.naming import apply_rename_plan

    _touch(tmp_path, "Clip_hap_f.wav")
    result = apply_rename_plan(str(tmp_path), [("Clip_hap_f.wav", "clip_hap_f.wav")])
    assert result.applied == [("Clip_hap_f.wav", "clip_hap_f.wav")]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["clip_hap_f.wav"]


def test_merge_keeps_hand_entered_columns_and_follows_renames():
    from emognition.naming import StimulusRecord, merge_manifest

    old = [StimulusRecord(filename="01_hap_f.wav", word="banana", notes="noisy", include=False)]
    fresh = [StimulusRecord(filename="speaker-01_emotion-happy_sex-f.wav", speaker="01",
                            emotion="happy", sex="f")]
    (merged,) = merge_manifest(fresh, old, renamed=[("01_hap_f.wav", "speaker-01_emotion-happy_sex-f.wav")])
    assert (merged.word, merged.notes, merged.include) == ("banana", "noisy", False)
    assert merged.emotion == "happy"                                   # parsed fields stay fresh


def test_manifest_reader_forgives_excel_edits(tmp_path):
    from emognition.naming import read_manifest_tsv

    path = tmp_path / "stimuli.tsv"
    text = "filename\temotion\tsex\tloudness_lufs\tnotes\n01_hap_f.wav\thappy\tf\t-23,5\n02_sad_m.wav\n"
    path.write_bytes(text.encode("utf-8-sig"))                         # BOM + short rows + comma
    first, second = read_manifest_tsv(str(path))
    assert first.filename == "01_hap_f.wav" and first.loudness_lufs == -23.5
    assert second.filename == "02_sad_m.wav" and second.notes == ""


def test_hidden_files_are_never_stimuli(tmp_path):
    """macOS leaves ``._name`` companions on USB sticks and shares: names without sound."""
    from emognition.audio.analysis import wav_files
    from emognition.core import scan_audio_dir
    from emognition.naming import build_manifest

    _touch(tmp_path, "01_ang_f.wav", "._01_ang_f.wav",
           "speaker-02_emotion-sad_sex-m.wav", "._speaker-02_emotion-sad_sex-m.wav", ".hidden_hap_m.wav")
    kept = ["01_ang_f.wav", "speaker-02_emotion-sad_sex-m.wav"]
    assert [s.filename for s in scan_stimuli(str(tmp_path))] == kept
    assert [s.filename for s in scan_audio_dir(str(tmp_path))] == ["01_ang_f.wav"]
    assert [r.filename for r in build_manifest(str(tmp_path))] == kept
    assert [os.path.basename(p) for p in wav_files(str(tmp_path))] == kept
    assert validate_against_folder(build_manifest(str(tmp_path)), str(tmp_path)) == ([], [])


# --- names for audiovisual stimuli and imported databases ---------------------------

def test_a_video_is_named_as_its_sound_would_be():
    from emognition.core.stimuli import is_audio_name, is_media_name, is_video_name

    for name in ("01_ang_f.mp4", "01_ANG_F.MOV", "subjectA_take2_hap_m.mkv"):
        stim = parse_any(name)
        assert stim is not None and is_video_name(name) and not is_audio_name(name)
    assert parse_any("01_ang_f.mp4").recording_id == "01"
    assert parse_any("speaker-01_emotion-angry_sex-m.mp4").emotion is Emotion.ANGRY
    assert parse_any("01_ang_f.txt") is None                 # not a stimulus file at all
    assert is_audio_name("a.WAV") and is_media_name("a.flv") and not is_media_name("a.csv")


def test_fearful_is_scared_and_other_emotions_are_named_not_unrecognized(tmp_path):
    from emognition.naming import describe_name

    assert parse_any("speaker-01_emotion-fearful_sex-f.wav").emotion is Emotion.SCARED
    assert parse_any("emotion-fear_sex-m.wav").emotion is Emotion.SCARED
    # The databases' words for the three newer emotions are read too.
    assert parse_any("speaker-01_emotion-calm_sex-f.wav").emotion is Emotion.CALM
    assert parse_any("speaker-01_emotion-disgust_sex-f.wav").emotion is Emotion.DISGUSTED
    assert parse_any("speaker-01_emotion-surprise_sex-f.wav").emotion is Emotion.SURPRISED
    assert parse_any("speaker-01_emotion-surprised_sex-f.wav").emotion is Emotion.SURPRISED
    contempt = describe_name("speaker-01_emotion-contempt_sex-f.wav")
    assert contempt is not None and not contempt.usable and contempt.emotion_word == "contempt"
    assert parse_any("speaker-01_emotion-contempt_sex-f.wav") is None   # never a trial
    assert describe_name("01_hap_m.wav").scheme == "legacy"
    assert describe_name("notes.wav") is None

    _touch(tmp_path, "speaker-01_emotion-contempt_sex-f.wav", "speaker-01_emotion-sad_sex-f.wav", "notes.wav")
    by_name = {r.filename: r for r in build_manifest(str(tmp_path))}
    assert by_name["speaker-01_emotion-sad_sex-f.wav"].status == "ok"
    other = by_name["speaker-01_emotion-contempt_sex-f.wav"]
    assert other.status == "not one of Emognition's emotions (contempt)"
    assert not other.recognized and not other.include and "contempt" in other.notes
    assert by_name["notes.wav"].status == "UNRECOGNIZED"
    # ...and a rename leaves a clip it can't use alone.
    assert canonical_rename_plan(build_manifest(str(tmp_path))) == []


def test_sentence_take_and_voice_have_a_fixed_place_in_the_name():
    name = to_canonical_filename(Emotion.ANGRY, Sex.MALE, speaker="01", intensity="normal",
                                 sentence="1", take="1", extension=".mp4")
    assert name == "speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.mp4"
    sung = to_canonical_filename(Emotion.SAD, Sex.FEMALE, speaker="02", sentence="2", take="1",
                                 voice="song", extra={"session": "b"})
    assert sung == "speaker-02_emotion-sad_sex-f_sentence-2_take-1_voice-song_session-b.wav"
    # A name written in another order is put in this one, keeping every part.
    rec = StimulusRecord(filename="voice-song_take-1_sentence-2_emotion-sad_sex-f_speaker-02.wav",
                         speaker="02", emotion="sad", sex="f")
    assert canonical_rename_plan([rec]) == [
        (rec.filename, "speaker-02_emotion-sad_sex-f_sentence-2_take-1_voice-song.wav")]


# --- a video and its sound: one stimulus ---------------------------------------------

def test_files_of_one_name_are_one_stimulus(tmp_path):
    from emognition.naming import group_files, scan_folder

    _touch(tmp_path,
           "01_ang_f.wav", "01_ang_f.mp4",            # a sound file and its video
           "02_hap_m.mp4",                            # a video with its own sound
           "03_sad_f.wav",                            # sound alone, as always
           "04_neu_m.MP4", "04_NEU_M.wav",            # letter case doesn't matter
           "05_sca_f.mp4", "05_sca_f.mov",            # two videos: only one is the picture
           "._01_ang_f.mp4", "notes.txt")
    groups = {g.name: g for g in scan_folder(str(tmp_path))}
    assert list(groups) == ["01_ang_f.wav", "02_hap_m.mp4", "03_sad_f.wav", "04_NEU_M.wav", "05_sca_f.mp4"]
    assert groups["01_ang_f.wav"].video == "01_ang_f.mp4"
    assert groups["02_hap_m.mp4"].sound == "" and groups["02_hap_m.mp4"].video == "02_hap_m.mp4"
    assert groups["03_sad_f.wav"].video == ""
    assert groups["04_NEU_M.wav"].video == "04_neu_m.MP4"
    assert groups["05_sca_f.mp4"].extras == ("05_sca_f.mov",)        # .mp4 before .mov
    assert group_files(["b_hap_f.wav", "a_hap_f.wav"])[0].name == "a_hap_f.wav"

    stimuli = scan_stimuli(str(tmp_path))
    assert [(s.filename, s.video_filename) for s in stimuli] == [
        ("01_ang_f.wav", "01_ang_f.mp4"), ("02_hap_m.mp4", "02_hap_m.mp4"), ("03_sad_f.wav", ""),
        ("04_NEU_M.wav", "04_neu_m.MP4"), ("05_sca_f.mp4", "05_sca_f.mp4")]
    assert stimuli[0].has_video and not stimuli[2].has_video
    assert stimuli[0].video == str(tmp_path / "01_ang_f.mp4")
    # Sound files alone: exactly the list sessions have always shuffled from.
    assert [s.filename for s in scan_stimuli(str(tmp_path), extensions=(".wav",))] == [
        "01_ang_f.wav", "03_sad_f.wav", "04_NEU_M.wav"]


def test_the_manifest_has_one_row_per_stimulus_and_names_its_video(tmp_path):
    _touch(tmp_path, "01_ang_f.wav", "01_ang_f.mp4", "02_hap_m.mp4", "05_sca_f.mp4", "05_sca_f.mov")
    recs = build_manifest(str(tmp_path))
    assert [(r.filename, r.video) for r in recs] == [
        ("01_ang_f.wav", "01_ang_f.mp4"), ("02_hap_m.mp4", "02_hap_m.mp4"), ("05_sca_f.mp4", "05_sca_f.mp4")]
    assert "05_sca_f.mov" in recs[2].notes
    path = write_manifest(recs, str(tmp_path / "stimuli.tsv"))
    assert [(r.filename, r.video) for r in read_manifest_tsv(path)] == [(r.filename, r.video) for r in recs]
    missing, extra = validate_against_folder(recs, str(tmp_path))
    assert missing == [] and extra == ["05_sca_f.mov"]               # the unused twin is reported


def test_a_pair_is_renamed_together_or_not_at_all(tmp_path, monkeypatch):
    from emognition.naming import apply_rename_plan, manifest

    _touch(tmp_path, "01_ang_f.wav", "01_ang_f.mp4", "02_hap_m.wav", "02_hap_m.mp4")
    plan = canonical_rename_plan(build_manifest(str(tmp_path)))
    assert plan == [
        ("01_ang_f.wav", "speaker-01_emotion-angry_sex-f.wav"),
        ("01_ang_f.mp4", "speaker-01_emotion-angry_sex-f.mp4"),
        ("02_hap_m.wav", "speaker-02_emotion-happy_sex-m.wav"),
        ("02_hap_m.mp4", "speaker-02_emotion-happy_sex-m.mp4")]

    # The first pair's video can't take its new name: its sound file stays put too.
    _touch(tmp_path, "speaker-01_emotion-angry_sex-f.mp4")
    result = apply_rename_plan(str(tmp_path), plan)
    assert result.applied == plan[2:]
    assert [(old, why) for old, _new, why in result.skipped] == [
        ("01_ang_f.wav", "its other file could not be renamed"),
        ("01_ang_f.mp4", "speaker-01_emotion-angry_sex-f.mp4 already exists")]
    assert (tmp_path / "01_ang_f.wav").exists() and (tmp_path / "01_ang_f.mp4").exists()

    # A rename that fails half way puts the first file back.
    _touch(tmp_path, "03_sad_f.wav", "03_sad_f.mp4")
    real = os.rename

    def failing(src, dst):
        if str(dst).endswith("emotion-sad_sex-f.mp4"):
            raise OSError("in use")
        real(src, dst)

    monkeypatch.setattr(manifest.os, "rename", failing)
    result = apply_rename_plan(str(tmp_path), [
        ("03_sad_f.wav", "speaker-03_emotion-sad_sex-f.wav"), ("03_sad_f.mp4", "speaker-03_emotion-sad_sex-f.mp4")])
    assert result.applied == []
    assert [why for _o, _n, why in result.skipped] == ["put back: its other file could not be renamed", "in use"]
    assert (tmp_path / "03_sad_f.wav").exists() and not (tmp_path / "speaker-03_emotion-sad_sex-f.wav").exists()


def test_a_manifest_row_survives_its_sound_moving_out_of_the_video(tmp_path):
    from emognition.naming import merge_manifest

    old = [StimulusRecord(filename="x_hap_f.mp4", video="x_hap_f.mp4", emotion="happy", sex="f",
                          word="Kids are talking by the door", source_video="01-01-03-01-01-01-02.mp4")]
    _touch(tmp_path, "x_hap_f.mp4", "x_hap_f.wav")              # calibration wrote the sound file
    merged = merge_manifest(build_manifest(str(tmp_path)), old)
    assert [(r.filename, r.video, r.word, r.source_video) for r in merged] == [
        ("x_hap_f.wav", "x_hap_f.mp4", "Kids are talking by the door", "01-01-03-01-01-01-02.mp4")]
