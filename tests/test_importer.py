# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Importing a downloaded database into a folder of Emognition names.

The downloads here are made up: files named as RAVDESS and CREMA-D name them,
holding a few bytes each (names are all the importer reads), in zip files and
folders laid out as the real downloads are.
"""

from __future__ import annotations

import dataclasses
import json
import os
import zipfile

import pytest

from emognition.core import Emotion, Sex
from emognition.naming import build_manifest, read_manifest_tsv, scan_stimuli
from emognition.naming.cremad import parse_cremad_name, read_demographics
from emognition.naming.importer import (
    ImportCancelled,
    ImportChoices,
    default_destination,
    identify,
    plan_import,
    run_import,
    scan_download,
)
from emognition.naming.ravdess import parse_ravdess_name


def _zip(path, members: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return str(path)


def _bytes(name: str) -> bytes:
    return f"content of {name}".encode()


# The original five emotions only: the import as it was before calm, disgusted and surprised.
FIVE = ImportChoices(original_five_only=True)


@pytest.fixture
def ravdess(tmp_path):
    """Actor 1's video zip (spoken), the audio zip (actors 1 and 3), as downloaded."""
    video = {
        "Actor_01/01-01-05-01-01-01-01.mp4": None,      # angry, with its video-only twin
        "Actor_01/02-01-05-01-01-01-01.mp4": None,
        "Actor_01/01-01-06-02-02-01-01.mp4": None,      # fearful, strong -> "scared"
        "Actor_01/02-01-06-02-02-01-01.mp4": None,
        "Actor_01/01-01-02-01-01-01-01.mp4": None,      # calm: not one of the original five
        "Actor_01/02-01-03-01-01-02-01.mp4": None,      # happy, take 2: only the video-only file
        "Actor_01/01-01-04-01-01-01-01.mp4": None,      # sad: no separate sound file
        "__MACOSX/Actor_01/._01-01-05-01-01-01-01.mp4": None,
    }
    audio = {
        "Actor_01/03-01-05-01-01-01-01.wav": None,
        "Actor_01/03-01-06-02-02-01-01.wav": None,
        "Actor_01/03-01-02-01-01-01-01.wav": None,
        "Actor_01/03-01-03-01-01-02-01.wav": None,
        "Actor_03/03-01-05-01-01-01-03.wav": None,      # actor 3: sound only
    }
    song = {"Actor_01/01-02-03-01-01-01-01.mp4": None, "Actor_01/03-02-03-01-01-01-01.wav": None}
    folder = tmp_path / "RAVDESS"
    folder.mkdir()
    _zip(folder / "Video_Speech_Actor_01.zip", {k: _bytes(k) for k in video})
    _zip(folder / "Audio_Speech_Actors_01-24.zip", {k: _bytes(k) for k in audio})
    _zip(folder / "Video_Song_Actor_01.zip", {k: _bytes(k) for k in song})
    return folder


# -- names ------------------------------------------------------------------------------

def test_ravdess_names_say_their_seven_fields():
    name = parse_ravdess_name("01-01-06-02-02-01-12.mp4")
    assert (name.modality, name.emotion_word, name.intensity, name.statement, name.actor) == (1, "fearful", 2, 2, 12)
    assert name.sex is Sex.FEMALE and parse_ravdess_name("03-01-05-01-01-01-01.wav").sex is Sex.MALE
    assert name.recording == "01-06-02-02-01-12" == parse_ravdess_name("03-01-06-02-02-01-12.wav").recording
    assert name.sentence == "Dogs are sitting by the door" and not name.sung
    assert dict(name.entities()) == {"speaker": "12", "emotion": "fearful", "sex": "f", "intensity": "strong",
                                     "sentence": "2", "take": "1"}
    assert parse_ravdess_name("01-02-03-01-01-01-01.mp4").entities()["voice"] == "song"
    for bad in ("01-01-05-01-01-01-25.mp4", "01-01-09-01-01-01-01.mp4", "01-01-01-02-01-01-01.mp4",
                "04-01-05-01-01-01-01.mp4", "01-01-05-01-01-01-01.avi", "01_ang_f.wav"):
        assert parse_ravdess_name(bad) is None, bad


def test_cremad_names_and_demographics():
    name = parse_cremad_name("1058_IEO_SAD_HI.flv")
    assert (name.actor, name.sentence, name.emotion_word) == ("1058", "It's eleven o'clock", "sad")
    assert name.entities(Sex.MALE) == {"speaker": "1058", "emotion": "sad", "sex": "m", "intensity": "high",
                                       "sentence": "ieo"}
    assert "intensity" not in parse_cremad_name("1001_DFA_NEU_XX.wav").entities(Sex.FEMALE)
    assert parse_cremad_name("1001_XYZ_NEU_XX.wav") is None and parse_cremad_name("0999_IEO_SAD_HI.flv") is None
    sexes = read_demographics("ActorID,Age,Sex,Race,Ethnicity\n1001,51,Male,Caucasian,Not Hispanic\n"
                              "1002,21,Female,Caucasian,Not Hispanic\n")
    assert sexes == {"1001": Sex.MALE, "1002": Sex.FEMALE}


def test_a_download_is_recognised_by_most_of_its_names():
    assert identify(["01-01-05-01-01-01-01.mp4", "03-01-05-01-01-01-01.wav", "notes.txt"]).key == "ravdess"
    assert identify(["1001_DFA_ANG_XX.flv", "1001_DFA_ANG_XX.wav"]).key == "cremad"
    assert identify(["speaker-01_emotion-sad_sex-f.wav", "01_ang_f.wav"]) is None


# -- reading a download ------------------------------------------------------------------

def test_zips_are_read_in_place_and_macos_companions_left_out(ravdess):
    download = scan_download([str(ravdess)])
    names = {f.name for f in download.files}
    assert len(names) == len(download.files) == 14
    assert "._01-01-05-01-01-01-01.mp4" not in names
    member = next(f for f in download.files if f.name == "03-01-05-01-01-01-01.wav")
    assert member.member == "Actor_01/03-01-05-01-01-01-01.wav" and member.where.startswith("Audio_Speech")
    with member.open() as fh:
        assert fh.read() == _bytes(member.member)


def test_an_unpacked_folder_reads_the_same_and_a_file_given_twice_counts_once(ravdess, tmp_path):
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(ravdess / "Audio_Speech_Actors_01-24.zip") as archive:
        archive.extractall(unpacked)
    download = scan_download([str(unpacked), str(ravdess / "Audio_Speech_Actors_01-24.zip")])
    assert sorted(f.name for f in download.files) == sorted(
        n.split("/")[1] for n in zipfile.ZipFile(ravdess / "Audio_Speech_Actors_01-24.zip").namelist())
    assert all(not f.member for f in download.files)          # the unpacked copy was found first


# -- deciding what to copy ---------------------------------------------------------------

def test_each_recording_takes_its_picture_and_its_sound_by_name(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    plan = plan_import(download, identify(f.name for f in download.files), FIVE, str(tmp_path / "out"))
    by_key = {r.key: r for r in plan.recordings}
    angry = by_key["01-05-01-01-01-01"]
    assert angry.video.name == "01-01-05-01-01-01-01.mp4" and angry.sound.name == "03-01-05-01-01-01-01.wav"
    happy = by_key["01-03-01-01-02-01"]                       # only the video-only file: its sound is silent
    assert happy.silent_video and happy.video.name.startswith("02-") and happy.sound.name.startswith("03-")
    sad = by_key["01-04-01-01-01-01"]
    assert sad.sound is None and plan.own_track == 1           # the video's own sound
    assert set(by_key) == {"01-05-01-01-01-01", "01-06-02-02-01-01", "01-03-01-01-02-01", "01-04-01-01-01-01"}
    assert dict(plan.left_out) == {"not one of the original five emotions": 1, "sung": 1, "without video": 1}
    assert "1 have no separate sound file" in plan.summary() and "one frame late" in plan.summary()
    copies = {src.name: new for src, new in plan.copies}
    assert copies["03-01-05-01-01-01-01.wav"] == "speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.wav"
    assert "02-01-05-01-01-01-01.mp4" not in copies                       # the silent twin isn't needed
    fearful = [new for _src, new in plan.copies if "strong" in new]
    assert fearful == ["speaker-01_emotion-scared_sex-m_intensity-strong_sentence-2_take-1.wav",
                       "speaker-01_emotion-scared_sex-m_intensity-strong_sentence-2_take-1.mp4"]


def test_every_emotion_is_copied_unless_only_the_original_five_are_asked_for(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    plan = plan_import(download, identify(f.name for f in download.files), ImportChoices(), str(tmp_path / "out"))
    calm = next(r for r in plan.recordings if r.key == "01-02-01-01-01-01")
    assert calm.emotion is Emotion.CALM and not calm.original_five
    assert dict(plan.left_out) == {"sung": 1, "without video": 1}
    assert "speaker-01_emotion-calm_sex-m_intensity-normal_sentence-1_take-1.mp4" in [new for _s, new in plan.copies]
    run_import(plan)
    assert Emotion.CALM in {s.emotion for s in scan_stimuli(str(tmp_path / "out"))}     # a session can play it


def test_the_choices_widen_or_narrow_the_copy(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    db = identify(f.name for f in download.files)
    everything = plan_import(download, db, ImportChoices(voice="both", with_video_only=False),
                             str(tmp_path / "out"))
    assert len(everything.recordings) == everything.found == 7 and not everything.left_out
    sound_only = next(r for r in everything.recordings if r.key.endswith("-03"))
    assert sound_only.video is None
    assert [new for src, new in everything.copies if src is sound_only.sound] == [
        "speaker-03_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.wav"]
    songs = plan_import(download, db, ImportChoices(voice="song"), str(tmp_path / "out"))
    assert [r.key for r in songs.recordings] == ["02-03-01-01-01-01"]
    assert "voice-song" in songs.copies[0][1]


def test_the_default_destination_is_beside_the_download(ravdess):
    db = identify(["01-01-05-01-01-01-01.mp4"])
    assert default_destination([str(ravdess)], db) == str(ravdess) + "_emognition"
    assert default_destination([str(ravdess / "Video_Speech_Actor_01.zip")], db) == str(ravdess / "RAVDESS_emognition")


# -- copying --------------------------------------------------------------------------------

def test_the_copy_has_emognition_names_original_bytes_and_its_notices(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    plan = plan_import(download, identify(f.name for f in download.files), FIVE, str(tmp_path / "out"))
    reported = []
    written = run_import(plan, progress=lambda done, total: reported.append((done, total)))
    out = tmp_path / "out"
    assert len(written) == 7 and reported[-1] == (7, 7)
    angry = out / "speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.mp4"
    assert angry.read_bytes() == _bytes("Actor_01/01-01-05-01-01-01-01.mp4")    # copied unchanged

    stimuli = scan_stimuli(str(out))                         # Emognition reads the copy as is
    assert [(s.emotion, s.sex, s.has_video) for s in stimuli] == [
        (Emotion.ANGRY, Sex.MALE, True), (Emotion.HAPPY, Sex.MALE, True),
        (Emotion.SAD, Sex.MALE, True), (Emotion.SCARED, Sex.MALE, True)]

    rows = {r.filename: r for r in read_manifest_tsv(str(out / "stimuli.tsv"))}
    row = rows["speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.wav"]
    assert (row.source_file, row.source_video) == ("03-01-05-01-01-01-01.wav", "01-01-05-01-01-01-01.mp4")
    assert row.word == "Kids are talking by the door" and row.language == "en" and row.video.endswith(".mp4")
    assert "silent" in rows["speaker-01_emotion-happy_sex-m_intensity-normal_sentence-1_take-2.wav"].notes
    description = json.loads((out / "dataset_description.json").read_text())
    assert description["License"] == "CC-BY-NC-SA-4.0" and "Livingstone" in description["HowToAcknowledge"]
    assert "doi:10.5281/zenodo.1188976" == description["SourceDatasets"][0]["DOI"]
    readme = (out / "README.md").read_text()
    assert "not covered by Emognition's licence" in readme and "4 of the 7 recordings" in readme
    assert "stimuli.json" in os.listdir(out)

    again = run_import(plan)                                  # run again: nothing breaks, nothing changes
    assert again == written and angry.read_bytes() == _bytes("Actor_01/01-01-05-01-01-01-01.mp4")
    assert len(build_manifest(str(out))) == 4


def test_cremad_takes_the_speakers_sex_from_its_demographics(tmp_path):
    src = tmp_path / "CREMA-D"
    (src / "VideoFlash").mkdir(parents=True)
    (src / "AudioWAV").mkdir()
    for name in ("1001_DFA_ANG_XX", "1002_IEO_FEA_HI"):
        (src / "VideoFlash" / f"{name}.flv").write_bytes(_bytes(name))
        (src / "AudioWAV" / f"{name}.wav").write_bytes(_bytes(name))
    (src / "VideoDemographics.csv").write_text("ActorID,Age,Sex,Race,Ethnicity\n1001,51,Male,x,y\n1002,21,Female,x,y\n")
    download = scan_download([str(src)])
    db = identify(f.name for f in download.files)
    plan = plan_import(download, db, ImportChoices(), str(tmp_path / "out"))
    assert db.key == "cremad" and [new for _src, new in plan.copies] == [
        "speaker-1001_emotion-angry_sex-m_sentence-dfa.wav", "speaker-1001_emotion-angry_sex-m_sentence-dfa.flv",
        "speaker-1002_emotion-scared_sex-f_intensity-high_sentence-ieo.wav",
        "speaker-1002_emotion-scared_sex-f_intensity-high_sentence-ieo.flv"]
    run_import(plan)
    assert [s.sex for s in scan_stimuli(str(tmp_path / "out"))] == [Sex.MALE, Sex.FEMALE]


def test_the_download_is_never_written_into_or_over(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    db = identify(f.name for f in download.files)
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(ravdess / "Video_Speech_Actor_01.zip") as archive:
        archive.extractall(unpacked)
    inside = plan_import(scan_download([str(unpacked)]), db, ImportChoices(with_video_only=False),
                         str(unpacked / "Actor_01"))
    with pytest.raises(ValueError, match="outside the download"):
        run_import(inside)
    plan = plan_import(download, db, ImportChoices(), str(tmp_path / "out"))
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / plan.copies[0][1]).write_bytes(b"something else")
    with pytest.raises(ValueError, match="already holds other files of these names"):
        run_import(plan)


def test_an_import_can_be_stopped(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    plan = plan_import(download, identify(f.name for f in download.files), FIVE, str(tmp_path / "out"))
    asked = []
    with pytest.raises(ImportCancelled, match="Stopped after 2 of 7 files"):
        run_import(plan, should_stop=lambda: asked.append(1) or len(asked) > 2)
    assert not (tmp_path / "out" / "stimuli.tsv").exists()
    assert not any(name.endswith(".part") for name in os.listdir(tmp_path / "out"))


def test_the_command_line_imports_too(ravdess, tmp_path, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "import_database", os.path.join(os.path.dirname(__file__), os.pardir, "scripts", "import_database.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.main([str(ravdess), "--to", str(tmp_path / "cli"), "--yes"]) == 0
    assert "Copied 9 files" in capsys.readouterr().out                # every emotion, calm included
    assert script.main([str(ravdess), "--to", str(tmp_path / "five"), "--original-five", "--yes"]) == 0
    assert "Copied 7 files" in capsys.readouterr().out
    assert script.main([str(tmp_path / "cli")]) == 1                  # Emognition names: not a database


def test_plans_are_values(ravdess, tmp_path):
    download = scan_download([str(ravdess)])
    plan = plan_import(download, identify(f.name for f in download.files), FIVE, str(tmp_path / "out"))
    smaller = dataclasses.replace(plan, recordings=plan.recordings[:1])
    assert len(smaller.copies) == 2 and len(plan.copies) == 7


def test_a_sound_file_out_of_step_with_its_video_is_set_aside(tmp_path):
    """Real clips this time: one pair lines up, the other's sound has 0.2 s more than its video."""
    import numpy as np
    import soundfile as sf

    from emognition.audio.preprocess import folder_sources
    from emognition.naming.importer import SET_ASIDE_DIR, set_aside_in
    from emognition.naming.manifest import read_manifest_tsv
    from emognition.video.synth import grey_frames, write_clip

    rate, fps = 48000, 25
    sound = (0.1 * np.sin(np.arange(rate) * 2 * np.pi * 220 / rate)).astype(np.float32)     # 1.0 s
    src = tmp_path / "RAVDESS" / "Actor_01"
    src.mkdir(parents=True)
    for code, extra in (("05", 0.0), ("04", 0.2)):                                         # angry, sad
        write_clip(str(src / f"01-01-{code}-01-01-01-01.mp4"), grey_frames(fps), fps, audio=sound)
        padded = np.concatenate([np.zeros(int(extra * rate), np.float32), sound])
        sf.write(src / f"03-01-{code}-01-01-01-01.wav", padded, rate, subtype="PCM_16")
    download = scan_download([str(tmp_path / "RAVDESS")])
    plan = plan_import(download, identify([f.name for f in download.files]), ImportChoices(), str(tmp_path / "out"))
    written = run_import(plan)
    out = tmp_path / "out"
    sad = "speaker-01_emotion-sad_sex-m_intensity-normal_sentence-1_take-1"
    assert set_aside_in(str(out)) == [f"{sad}.wav"]
    assert str(out / SET_ASIDE_DIR / f"{sad}.wav") in written                    # moved, not deleted
    assert all(not s.problem for s in folder_sources(str(out)))                  # the folder is ready
    assert "**Set aside:** 1 separate sound file" in (out / "README.md").read_text()
    notes = {r.filename: r for r in read_manifest_tsv(str(out / "stimuli.tsv"))}
    assert notes[f"{sad}.mp4"].source_file == "" and SET_ASIDE_DIR in notes[f"{sad}.mp4"].notes
