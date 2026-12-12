# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Importing a published database: a renamed copy in Emognition's name format.

A database comes with its own names (RAVDESS: ``01-01-05-01-01-01-01.mp4``),
often spread over subfolders (``Actor_01``...) or still in its zip files.
Rather than teaching every part of Emognition every database's names, this
module turns a download into one folder of Emognition (BIDS-style) names::

    speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.mp4
    speaker-01_emotion-angry_sex-m_intensity-normal_sentence-1_take-1.wav

and nothing else in the app needs to know where the clips came from. The
download is never changed. Beside the copies it writes:

* ``stimuli.tsv`` -- each clip's new name beside its original one(s), its
  sentence and language (so companion data named like the originals, such as
  the RAVDESS landmark tracking, can still be matched);
* ``dataset_description.json`` and ``README.md`` -- the database, its licence,
  how to cite it -- which calibration copies along and session reports quote.

Three choices narrow the copy: spoken, sung or both; only the original five
emotions (without calm, disgusted and surprised); only recordings that have video. A recording's picture and sound are
found by name (RAVDESS: the same six fields after the modality code); the
separate sound file is preferred to a video's own track, which is the original
timing for RAVDESS (its videos' own sound is one frame late).

The steps are pure where they can be: :func:`scan_download` lists files,
:func:`plan_import` decides, :func:`run_import` copies.
"""

from __future__ import annotations

import json
import os
import shutil
import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import BinaryIO

from ..core.databases import StimulusDatabase, database
from ..core.emotions import ORIGINAL_EMOTIONS, Emotion, Sex, emotion_from_word
from ..core.stimuli import AUDIO_EXTENSIONS, VIDEO_EXTENSIONS, is_hidden
from .cremad import DEMOGRAPHICS, parse_cremad_name, read_demographics
from .entities import entities_filename
from .ravdess import AUDIO_ONLY, AUDIO_VIDEO, VIDEO_ONLY, parse_ravdess_name

_MEDIA = tuple(AUDIO_EXTENSIONS) + tuple(VIDEO_EXTENSIONS)
# Where a separate sound file that doesn't line up with its video is moved, so
# the stimulus plays the video's own sound instead (see _set_aside_out_of_step).
SET_ASIDE_DIR = "set_aside"


class ImportCancelled(Exception):
    """The copy was stopped part way: the destination is incomplete (and has no stimuli.tsv)."""


# -- what was downloaded -------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SourceFile:
    """One file of a download: on disk, or inside a zip file."""

    name: str              # the bare file name
    path: str              # the file itself, or the zip that holds it
    member: str = ""       # its name inside that zip ("" for a file on disk)
    size: int = 0

    def open(self) -> BinaryIO:
        """Open it for reading (from the disk, or straight out of its zip)."""
        if not self.member:
            return open(self.path, "rb")
        archive = zipfile.ZipFile(self.path)
        try:
            return _ClosingMember(archive, archive.open(self.member))
        except Exception:
            archive.close()
            raise

    @property
    def where(self) -> str:
        """Where it is, for messages: ``x.zip:Actor_01/y.mp4`` or a path."""
        return f"{os.path.basename(self.path)}:{self.member}" if self.member else self.path


class _ClosingMember:
    """A zip member that closes its zip file when it is closed."""

    def __init__(self, archive: zipfile.ZipFile, member: BinaryIO) -> None:
        self._archive, self._member = archive, member

    def read(self, size: int = -1) -> bytes:
        return self._member.read(size)

    def close(self) -> None:
        self._member.close()
        self._archive.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


@dataclass(frozen=True, slots=True)
class Download:
    """Everything usable found in what the user picked: media files, plus CREMA-D's demographics."""

    files: tuple[SourceFile, ...]
    demographics: str = ""            # VideoDemographics.csv's text, if found


def _skip(member: str) -> bool:
    """macOS's hidden companions (``__MACOSX/``, ``._x``) and anything hidden are never clips."""
    parts = member.replace("\\", "/").split("/")
    return "__MACOSX" in parts or any(is_hidden(part) for part in parts if part)


def _zip_files(path: str) -> tuple[list[SourceFile], str]:
    """The media files inside one zip, and CREMA-D's demographics text if it holds them."""
    files, demographics = [], ""
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir() or _skip(info.filename):
                continue
            name = os.path.basename(info.filename)
            if name.lower().endswith(_MEDIA):
                files.append(SourceFile(name, path, info.filename, info.file_size))
            elif name == DEMOGRAPHICS:
                demographics = archive.read(info).decode("utf-8-sig", "replace")
    return files, demographics


def scan_download(sources: Iterable[str]) -> Download:
    """List the media files in *sources*: folders (searched with their subfolders),
    zip files (read in place, never unpacked), or single files.

    Raises:
        OSError / zipfile.BadZipFile: for a source that can't be read.
    """
    files: list[SourceFile] = []
    demographics = ""
    seen: set[str] = set()

    def add(found: Iterable[SourceFile]) -> None:
        for f in found:          # one copy of each name: a file unpacked from a zip that's also given
            if f.name.lower() not in seen:
                seen.add(f.name.lower())
                files.append(f)

    for source in sources:
        if os.path.isdir(source):
            for root, dirs, names in os.walk(source):
                dirs[:] = sorted(d for d in dirs if not _skip(d))
                for name in sorted(names):
                    path = os.path.join(root, name)
                    if _skip(name):
                        continue
                    if name.lower().endswith(".zip"):
                        found, text = _zip_files(path)
                        add(found)
                        demographics = demographics or text
                    elif name.lower().endswith(_MEDIA):
                        add([SourceFile(name, path, size=os.path.getsize(path))])
                    elif name == DEMOGRAPHICS:
                        with open(path, encoding="utf-8-sig", errors="replace") as fh:
                            demographics = demographics or fh.read()
        elif source.lower().endswith(".zip"):
            found, text = _zip_files(source)
            add(found)
            demographics = demographics or text
        elif os.path.isfile(source):
            add([SourceFile(os.path.basename(source), source, size=os.path.getsize(source))])
        else:
            raise FileNotFoundError(f"{source} doesn't exist")
    return Download(tuple(files), demographics)


def identify(names: Iterable[str]) -> StimulusDatabase | None:
    """Which database these file names come from (the one most of them fit), or None."""
    counts = {"ravdess": 0, "cremad": 0}
    for name in names:
        if parse_ravdess_name(name) is not None:
            counts["ravdess"] += 1
        elif parse_cremad_name(name) is not None:
            counts["cremad"] += 1
    key, best = max(counts.items(), key=lambda kv: kv[1])
    return database(key) if best else None


# -- one recording: its picture and its sound --------------------------------------------

@dataclass(frozen=True, slots=True)
class Recording:
    """One recording of a database, with the file(s) that hold it."""

    key: str                          # the database's own id for it
    entities: tuple[tuple[str, str], ...]     # the parts of its new name
    emotion_word: str
    sung: bool
    sentence: str
    video: SourceFile | None = None   # its picture
    sound: SourceFile | None = None   # a separate sound file; None = the video's own track
    silent_video: bool = False        # the picture is a video-only file: its own track is silent

    @property
    def emotion(self) -> Emotion | None:
        """Emognition's emotion for it (fearful is scared, disgust disgusted); None if it has none."""
        return emotion_from_word(self.emotion_word)

    @property
    def original_five(self) -> bool:
        """True if its emotion is one of the original five (happy, scared, neutral, sad, angry)."""
        return self.emotion in ORIGINAL_EMOTIONS

    def new_name(self, original: SourceFile) -> str:
        """The copy's name: the recording's parts, and *original*'s extension."""
        return entities_filename(dict(self.entities), os.path.splitext(original.name)[1].lower())

    @property
    def files(self) -> list[SourceFile]:
        return [f for f in (self.sound, self.video) if f is not None]


def _ravdess_recordings(files: Sequence[SourceFile]) -> list[Recording]:
    """Group RAVDESS files by recording: picture from 01 (else 02), sound from 03."""
    by_recording: dict[str, dict[int, SourceFile]] = {}
    for f in files:
        name = parse_ravdess_name(f.name)
        if name is not None:
            by_recording.setdefault(name.recording, {})[name.modality] = f
    recordings = []
    for key, versions in sorted(by_recording.items()):
        name = parse_ravdess_name(next(iter(versions.values())).name)
        video = versions.get(AUDIO_VIDEO) or versions.get(VIDEO_ONLY)
        recordings.append(Recording(
            key=key,
            entities=tuple(name.entities().items()),
            emotion_word=name.emotion_word,
            sung=name.sung,
            sentence=name.sentence,
            video=video,
            sound=versions.get(AUDIO_ONLY),
            silent_video=AUDIO_VIDEO not in versions and VIDEO_ONLY in versions,
        ))
    return recordings


def _cremad_recordings(files: Sequence[SourceFile], demographics: str) -> list[Recording]:
    """Group CREMA-D files by name: picture from .flv, sound from .wav; sex from the demographics."""
    sexes = read_demographics(demographics) if demographics else {}
    by_recording: dict[str, dict[str, SourceFile]] = {}
    for f in files:
        name = parse_cremad_name(f.name)
        if name is not None:
            by_recording.setdefault(name.recording, {})[os.path.splitext(f.name)[1].lower()] = f
    recordings = []
    for key, versions in sorted(by_recording.items()):
        name = parse_cremad_name(next(iter(versions.values())).name)
        recordings.append(Recording(
            key=key,
            entities=tuple(name.entities(sexes.get(name.actor, Sex.UNKNOWN)).items()),
            emotion_word=name.emotion_word,
            sung=False,
            sentence=name.sentence,
            video=versions.get(".flv"),
            sound=versions.get(".wav"),
        ))
    return recordings


def recordings_in(download: Download, db: StimulusDatabase) -> list[Recording]:
    """Every recording of *db* in *download*."""
    if db.key == "ravdess":
        return _ravdess_recordings(download.files)
    if db.key == "cremad":
        return _cremad_recordings(download.files, download.demographics)
    raise ValueError(f"Emognition can't import {db.name} yet.")


# -- what to copy -----------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImportChoices:
    """Which recordings to copy."""

    voice: str = "speech"             # "speech", "song" or "both"
    original_five_only: bool = False  # leave out calm, disgusted and surprised
    with_video_only: bool = True      # only recordings that have a picture


@dataclass(frozen=True, slots=True)
class ImportPlan:
    """What :func:`run_import` will copy, and what it leaves out (with why)."""

    database: StimulusDatabase
    recordings: tuple[Recording, ...]
    left_out: tuple[tuple[str, int], ...]      # (reason, how many recordings)
    destination: str
    found: int                                  # recordings found in the download

    @property
    def copies(self) -> list[tuple[SourceFile, str]]:
        """Every file to copy, with its new name."""
        return [(f, r.new_name(f)) for r in self.recordings for f in r.files]

    @property
    def n_bytes(self) -> int:
        return sum(f.size for f, _ in self.copies)

    @property
    def own_track(self) -> int:
        """Recordings whose sound will be their video's own track (no separate file)."""
        return sum(1 for r in self.recordings if r.video is not None and r.sound is None and not r.silent_video)

    def summary(self) -> str:
        """One paragraph for the dialog: what will be copied, what not, and why."""
        n, files = len(self.recordings), len(self.copies)
        videos = sum(1 for r in self.recordings if r.video is not None)
        text = (f"{n} recording{'s' if n != 1 else ''} ({videos} with video): {files} files, "
                f"{self.n_bytes / 1e6:,.0f} MB.")
        if self.left_out:
            text += " Left out: " + ", ".join(f"{count} {why}" for why, count in self.left_out) + "."
        if self.own_track:
            text += (f" {self.own_track} have no separate sound file: their sound will be the video's "
                     "own track" + (", one frame late" if self.database.key == "ravdess" else "")
                     + ". " + (self.database.download or ""))
        return text


def plan_import(download: Download, db: StimulusDatabase, choices: ImportChoices,
                destination: str) -> ImportPlan:
    """Decide what to copy from *download* into *destination* (nothing is written)."""
    kept: list[Recording] = []
    left_out: dict[str, int] = {}

    def leave(reason: str) -> None:
        left_out[reason] = left_out.get(reason, 0) + 1

    found = recordings_in(download, db)
    for rec in found:
        if choices.voice == "speech" and rec.sung:
            leave("sung")
        elif choices.voice == "song" and not rec.sung:
            leave("spoken")
        elif choices.original_five_only and not rec.original_five:
            leave("not one of the original five emotions")
        elif choices.with_video_only and rec.video is None:
            leave("without video")
        elif rec.video is None and rec.sound is None:
            leave("without a usable file")
        else:
            kept.append(rec)
    return ImportPlan(db, tuple(kept), tuple(sorted(left_out.items(), key=lambda kv: -kv[1])),
                      destination, len(found))


def default_destination(sources: Sequence[str], db: StimulusDatabase) -> str:
    """``<folder>_emognition`` beside a chosen folder; ``<DB>_emognition`` beside chosen zips."""
    first = os.path.abspath(sources[0])
    if os.path.isdir(first):
        return os.path.normpath(first) + "_emognition"
    return os.path.join(os.path.dirname(first), f"{db.name}_emognition")


# -- copying ----------------------------------------------------------------------------

def _check_destination(plan: ImportPlan) -> None:
    """Refuse a destination inside the download, or one holding different files of the same names."""
    dest = os.path.normcase(os.path.abspath(plan.destination))
    clashes = []
    for source, new_name in plan.copies:
        folder = os.path.normcase(os.path.abspath(os.path.dirname(source.path)))
        if folder == dest:
            raise ValueError("Choose a destination outside the download: the download is never changed.")
        target = os.path.join(plan.destination, new_name)
        if os.path.exists(target) and os.path.getsize(target) != source.size:
            clashes.append(new_name)
    if clashes:
        raise ValueError(f"{plan.destination} already holds other files of these names: "
                         + ", ".join(clashes[:3]) + (" ..." if len(clashes) > 3 else ""))
    probe = os.path.abspath(plan.destination)
    while not os.path.isdir(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    free = shutil.disk_usage(probe).free
    if plan.n_bytes * 1.05 > free:
        raise ValueError(f"Not enough free disk space: needs about {plan.n_bytes / 1e6:,.0f} MB, "
                         f"{free / 1e6:,.0f} MB free.")


def _copy(source: SourceFile, target: str) -> bool:
    """Copy one file (from disk or a zip) under a temporary name; False if already there."""
    if os.path.exists(target) and os.path.getsize(target) == source.size:
        return False
    part = target + ".part"
    try:
        with source.open() as src, open(part, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return True


def run_import(plan: ImportPlan, *, progress: Callable[[int, int], None] | None = None,
               should_stop: Callable[[], bool] | None = None) -> list[str]:
    """Copy the plan's files into its destination, then write the notices; return the copies' paths.

    Files already there (same name and size) are kept, so a stopped or
    extended import can be run again. Raises ValueError before copying
    anything if the destination isn't suitable, and :class:`ImportCancelled`
    if *should_stop* says so (the notices are then not written).
    """
    _check_destination(plan)
    os.makedirs(plan.destination, exist_ok=True)
    copies = plan.copies
    written = []
    for done, (source, new_name) in enumerate(copies):
        if should_stop is not None and should_stop():
            raise ImportCancelled(f"Stopped after {done} of {len(copies)} files; "
                                  f"{plan.destination} is incomplete.")
        target = os.path.join(plan.destination, new_name)
        _copy(source, target)
        written.append(target)
        if progress is not None:
            progress(done + 1, len(copies))
    moved = _set_aside_out_of_step(plan)
    write_notices(plan, moved)
    where = {os.path.join(plan.destination, name): os.path.join(plan.destination, SET_ASIDE_DIR, name)
             for name in moved}
    return [where.get(path, path) for path in written]


def _set_aside_out_of_step(plan: ImportPlan) -> dict[str, str]:
    """Move each separate sound file that doesn't line up with its video into ``set_aside/``.

    The copies are checked with the rule a session uses
    (:func:`emognition.audio.sync.where_sound_starts`): a sound file and its
    video of different lengths can't be placed one on the other. A database's
    own files can disagree -- one RAVDESS sound file has 67 ms more at its start
    than its video -- and one such pair would stop every session and every
    calibration of the folder. Its sound file is set aside instead (moved, never
    deleted), so the stimulus plays its video's own sound, which the video file
    keeps in step with the picture. A pair that can't be measured, or whose
    picture is a silent video-only file, is left as copied.

    Returns ``{sound file's new name: why}``.
    """
    import soundfile as sf

    from ..audio.sync import where_sound_starts
    from ..video import VideoError, probe

    moved: dict[str, str] = {}
    for rec in plan.recordings:
        if rec.video is None or rec.sound is None or rec.silent_video:
            continue
        sound_name, video_name = rec.new_name(rec.sound), rec.new_name(rec.video)
        sound = os.path.join(plan.destination, sound_name)
        try:
            sound_s = sf.info(sound).duration
            video_s = probe(os.path.join(plan.destination, video_name)).duration
        except (OSError, RuntimeError, VideoError):
            continue
        if where_sound_starts(sound_s, video_s, sound_name=sound_name, video_name=video_name).ok:
            continue
        aside = os.path.join(plan.destination, SET_ASIDE_DIR)
        os.makedirs(aside, exist_ok=True)
        os.replace(sound, os.path.join(aside, sound_name))
        moved[sound_name] = (f"{rec.sound.name} lasts {sound_s:.3f} s but its video {rec.video.name} "
                             f"{video_s:.3f} s, so where it belongs in the video is unknown")
    return moved


def set_aside_in(destination: str) -> list[str]:
    """The sound files an import set aside in *destination* (names), if any."""
    try:
        return sorted(os.listdir(os.path.join(destination, SET_ASIDE_DIR)))
    except OSError:
        return []


# -- what travels with the copies ---------------------------------------------------------

def dataset_description(db: StimulusDatabase) -> dict:
    """``dataset_description.json`` for an imported copy of *db* (BIDS's fields, not a BIDS dataset)."""
    from .. import __version__

    record = {
        "Name": f"{db.name} (renamed for Emognition)",
        "License": db.spdx or db.licence,
        "Authors": list(db.authors),
        "HowToAcknowledge": db.citation,
        "ReferencesAndLinks": [link for link in (db.url, db.doi_url) if link],
        "SourceDatasets": [{"URL": db.url, **({"DOI": f"doi:{db.doi}"} if db.doi else {})}],
        "GeneratedBy": [{
            "Name": "Emognition",
            "Version": __version__,
            "Description": "Copied unchanged and renamed by Emognition's database importer; "
                           "stimuli.tsv lists every file's original name.",
        }],
    }
    return {key: value for key, value in record.items() if value}


def readme(plan: ImportPlan, set_aside: dict[str, str] | None = None) -> str:
    """``README.md`` for an imported copy: what it is, its licence, what was changed, how to cite."""
    from .. import __version__

    db = plan.database
    lines = [
        f"# {db.name} clips, renamed for Emognition",
        "",
        f"These files are copied unchanged from **{db.full_name} ({db.name})**"
        + (f" by {', '.join(db.authors)}" if db.authors else "") + f", {db.url}"
        + (f" (DOI {db.doi})" if db.doi else "") + ".",
        "",
        f"**Licence:** {db.licence} They are not covered by Emognition's licence.",
        "",
        f"**Changes:** {len(plan.recordings)} of the {plan.found} recordings found were copied into "
        "one folder and renamed to Emognition's BIDS-style names; the contents of every file are "
        "unchanged. `stimuli.tsv` gives each file's original name (`source_file`, `source_video`).",
        "",
    ]
    if set_aside:
        lines += [f"**Set aside:** {len(set_aside)} separate sound file{'s' if len(set_aside) != 1 else ''} "
                  f"did not line up with {'their videos' if len(set_aside) != 1 else 'its video'} and "
                  f"{'were' if len(set_aside) != 1 else 'was'} moved to `{SET_ASIDE_DIR}/`; "
                  f"{'those stimuli play their' if len(set_aside) != 1 else 'that stimulus plays its'} "
                  "video's own sound instead.", ""]
        lines += [f"- `{name}`: {why}." for name, why in sorted(set_aside.items())] + [""]
    if db.citation:
        lines += [f"**Cite:** {db.citation}", ""]
    lines += [f"Imported with Emognition {__version__} on {date.today().isoformat()}.", ""]
    return "\n".join(lines)


def write_notices(plan: ImportPlan, set_aside: dict[str, str] | None = None) -> None:
    """Write README.md, dataset_description.json and the stimulus manifest beside the copies.

    *set_aside* names the sound files moved to ``set_aside/`` (and why).
    """
    from .manifest import build_manifest, merge_manifest, read_manifest_tsv, write_data_dictionary, write_manifest
    from .pairing import pairing_key

    dest = plan.destination
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(readme(plan, set_aside))
    with open(os.path.join(dest, "dataset_description.json"), "w", encoding="utf-8") as fh:
        json.dump(dataset_description(plan.database), fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    by_stem = {pairing_key(rec.new_name(rec.files[0])): rec for rec in plan.recordings}
    records = build_manifest(dest)
    for record in records:
        rec = by_stem.get(pairing_key(record.filename))
        if rec is None:
            continue
        record.word = rec.sentence
        record.language = record.language or "en"
        record.source_file = rec.sound.name if rec.sound is not None else ""
        record.source_video = rec.video.name if rec.video is not None else ""
        if rec.silent_video:
            record.notes = "The picture is the video-only version: its own sound track is silent."
        moved = (set_aside or {}).get(rec.new_name(rec.sound)) if rec.sound is not None else None
        if moved:
            record.source_file = ""
            record.notes = (f"The sound is the video's own track: the separate sound file was set aside "
                            f"in {SET_ASIDE_DIR}/ ({moved}).")
    manifest = os.path.join(dest, "stimuli.tsv")
    if os.path.exists(manifest):
        try:
            records = merge_manifest(records, read_manifest_tsv(manifest))
        except (OSError, ValueError):
            pass                       # an unreadable manifest is replaced
    write_manifest(records, manifest)
    write_data_dictionary(os.path.join(dest, "stimuli.json"))


__all__ = [
    "Download",
    "ImportCancelled",
    "ImportChoices",
    "ImportPlan",
    "Recording",
    "SourceFile",
    "dataset_description",
    "default_destination",
    "identify",
    "plan_import",
    "readme",
    "recordings_in",
    "run_import",
    "scan_download",
    "set_aside_in",
    "write_notices",
]
