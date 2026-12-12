# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The stimulus manifest: ``stimuli.tsv`` (data) + ``stimuli.json`` (specs).

This is the source of truth for the corpus. ``stimuli.tsv`` has one row per
stimulus -- a sound file, a video, or the two together (see :mod:`.pairing`) --
and is edited in Excel; ``stimuli.json`` is the BIDS-style *data dictionary*
documenting every column (its meaning and allowed values), so the table is
self-describing and validatable.

Processing-status columns (``clipped``/``trimmed``/``normalized``/
``loudness_lufs``) are written by the calibration pipeline, so the manifest also
records what was done to each clip.
"""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass

from ..core.emotions import Emotion
from ..core.stimuli import MEDIA_EXTENSIONS, is_hidden
from ..io.spreadsheet import neutralize, restore
from .entities import (
    _EMOTION_VALUES,
    _SEX_VALUES,
    describe_name,
    parse_canonical,
    parse_entities,
    to_canonical_filename,
)
from .pairing import MediaGroup, pairing_key, scan_folder

# Entities that map onto manifest columns (everything else is carried verbatim).
_COLUMN_ENTITIES = frozenset({"speaker", "emotion", "sex", "lang", "intensity"})
# Entities with a fixed place in a canonical name but no column of their own.
_NAME_ONLY_ENTITIES = ("sentence", "take", "voice")

MANIFEST_COLUMNS: tuple[str, ...] = (
    "filename", "video", "recording_id", "speaker", "emotion", "sex", "language",
    "intensity", "word", "clipped", "trimmed", "normalized", "loudness_lufs",
    "include", "notes", "source_file", "source_video",
)

# BIDS-style data dictionary: every column's meaning and allowed values ("specs").
DATA_DICTIONARY: dict[str, dict] = {
    "filename": {"Description": "The file that names the stimulus and carries its sound: "
                                "a sound file, or a video whose sound is its own track."},
    "video": {"Description": "The stimulus's video file (its picture); empty for an "
                             "audio-only stimulus."},
    "recording_id": {"Description": "Free-form recording identifier (legacy prefix "
                                    "or the speaker entity)."},
    "speaker": {"Description": "Speaker/actor identifier."},
    "emotion": {"Description": "Intended emotion of the recording.",
                "Levels": {e.word: e.default_label for e in Emotion}},
    "sex": {"Description": "Speaker sex.",
            "Levels": {"f": "Female", "m": "Male", "u": "Unknown"}},
    "language": {"Description": "Spoken language (e.g. en, zh)."},
    "intensity": {"Description": "Emotion intensity.",
                  "Levels": {"low": "low", "med": "medium", "high": "high",
                             "normal": "normal", "strong": "strong"}},
    "word": {"Description": "Spoken word or sentence (transcript)."},
    "clipped": {"Description": "Peak clipping detected in the audio.", "Type": "boolean"},
    "trimmed": {"Description": "Leading/trailing silence has been trimmed.", "Type": "boolean"},
    "normalized": {"Description": "Loudness has been normalized.", "Type": "boolean"},
    "loudness_lufs": {"Description": "Measured integrated loudness.", "Units": "LUFS"},
    "include": {"Description": "Whether to include this clip in the experiment.",
                "Type": "boolean"},
    "notes": {"Description": "Free-text notes (e.g. why excluded)."},
    "source_file": {"Description": "The name this stimulus's sound file had in the database "
                                   "it was imported from."},
    "source_video": {"Description": "The name this stimulus's video had in the database it "
                                    "was imported from."},
}


def _b_out(value: bool | None) -> str:
    return "" if value is None else ("yes" if value else "no")


def _float_in(text: str) -> float | None:
    try:
        return float(text.replace(",", ".")) if text else None
    except ValueError:
        return None


def _b_in(text: str) -> bool | None:
    t = text.strip().lower()
    if t in ("yes", "true", "1"):
        return True
    if t in ("no", "false", "0"):
        return False
    return None


@dataclass(slots=True)
class StimulusRecord:
    """One row of the manifest (one stimulus: its file or files + its metadata)."""

    filename: str
    video: str = ""             # the picture; "" for an audio-only stimulus
    recording_id: str = ""
    speaker: str = ""
    emotion: str = ""           # full word, e.g. "happy" (empty if unrecognized)
    sex: str = ""               # "f"/"m"/"u"
    language: str = ""
    intensity: str = ""
    word: str = ""
    clipped: bool | None = None
    trimmed: bool | None = None
    normalized: bool | None = None
    loudness_lufs: float | None = None
    include: bool = True
    notes: str = ""
    source_file: str = ""       # the sound file's name in the database it came from
    source_video: str = ""      # ...and the video's

    @property
    def recognized(self) -> bool:
        """True if the file is usable as a stimulus: one of Emognition's emotions, a known sex."""
        return self.emotion.lower() in _EMOTION_VALUES and self.sex.lower() in _SEX_VALUES

    @property
    def status(self) -> str:
        """Why the file is, or isn't, a stimulus -- in the experimenter's words.

        A correct name with another emotion ("contempt") is told apart from a
        name that can't be read at all: the first needs no fixing.
        """
        if self.recognized:
            return "ok"
        if self.emotion and self.sex:
            return f"not one of Emognition's emotions ({self.emotion})"
        return "UNRECOGNIZED"

    def to_row(self) -> dict[str, str]:
        loud = "" if self.loudness_lufs is None else f"{self.loudness_lufs:.2f}"
        return {
            "filename": self.filename, "video": self.video, "recording_id": self.recording_id,
            "speaker": self.speaker, "emotion": self.emotion, "sex": self.sex,
            "language": self.language, "intensity": self.intensity, "word": self.word,
            "clipped": _b_out(self.clipped), "trimmed": _b_out(self.trimmed),
            "normalized": _b_out(self.normalized), "loudness_lufs": loud,
            "include": _b_out(self.include), "notes": self.notes,
            "source_file": self.source_file, "source_video": self.source_video,
        }

    @classmethod
    def from_row(cls, row: dict[str, str | None]) -> "StimulusRecord":
        """Build a record from a TSV row, forgiving hand edits.

        Short rows (missing cells come back as ``None``), surrounding spaces and a
        decimal comma (``-23,5``, as some spreadsheets save) are all accepted; an
        unreadable loudness value is treated as unknown rather than crashing.
        """
        def cell(key: str) -> str:
            return (row.get(key) or "").strip()

        return cls(
            filename=cell("filename"),
            video=cell("video"),
            recording_id=cell("recording_id"),
            speaker=cell("speaker"),
            emotion=cell("emotion"),
            sex=cell("sex"),
            language=cell("language"),
            intensity=cell("intensity"),
            word=cell("word"),
            clipped=_b_in(cell("clipped")),
            trimmed=_b_in(cell("trimmed")),
            normalized=_b_in(cell("normalized")),
            loudness_lufs=_float_in(cell("loudness_lufs")),
            include=_b_in(cell("include")) is not False,  # default include
            notes=cell("notes"),
            source_file=cell("source_file"),
            source_video=cell("source_video"),
        )


def _record_from_filename(directory: str, name: str) -> StimulusRecord:
    """Build a record by parsing one filename (canonical or legacy)."""
    info = describe_name(os.path.join(directory, name))
    if info is None:
        return StimulusRecord(
            filename=name, include=False,
            notes="UNRECOGNIZED name; rename to <id>_<EMO>_<SEX>.wav to include.",
        )
    if "speaker" in info.entities:
        speaker = info.entities["speaker"]
    elif info.scheme == "legacy":
        # Legacy name: keep its prefix as the speaker id so the canonical rename
        # stays unique (e.g. "01_ang_f.wav" -> "speaker-01_emotion-angry_sex-f.wav").
        speaker = info.recording_id
    else:
        speaker = ""  # canonical name that simply omits a speaker entity
    record = StimulusRecord(
        filename=name,
        recording_id=info.recording_id,
        speaker=speaker,
        emotion=info.emotion.name.lower() if info.emotion is not None else info.emotion_word,
        sex=info.sex.tag,
        language=info.entities.get("lang", ""),
        intensity=info.entities.get("intensity", ""),
    )
    if not info.usable:      # a correct name, an emotion Emognition doesn't test
        record.include = False
        record.notes = f"Not one of Emognition's emotions ({info.emotion_word})."
    return record


def _record_from_group(directory: str, group: MediaGroup) -> StimulusRecord:
    """One stimulus's record: what its name says, plus which file is its picture."""
    record = _record_from_filename(directory, group.name)
    record.video = group.video
    if group.extras:      # e.g. x.mov beside x.mp4: only one can be the picture
        spare = "Not used (another file of this name is): " + ", ".join(group.extras) + "."
        record.notes = f"{record.notes} {spare}".strip()
    return record


def build_manifest(directory: str, *,
                   extensions: tuple[str, ...] = MEDIA_EXTENSIONS) -> list[StimulusRecord]:
    """Bootstrap a manifest from the file names in *directory*: one record per stimulus."""
    return [_record_from_group(directory, group)
            for group in scan_folder(directory, extensions=extensions)]


def write_manifest(records: Sequence[StimulusRecord], path: str) -> str:
    """Write records to a TSV manifest; return the path."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(MANIFEST_COLUMNS), delimiter="\t")
        writer.writeheader()
        for rec in records:
            # The TSV is meant to be edited in a spreadsheet: keep file names inert.
            writer.writerow({k: neutralize(v) for k, v in rec.to_row().items()})
    return path


def read_manifest_tsv(path: str) -> list[StimulusRecord]:
    """Read a TSV manifest back into records.

    ``utf-8-sig`` because Excel adds a byte-order mark when it saves UTF-8: read
    as plain UTF-8, the BOM became part of the first header ("\ufefffilename")
    and every filename came back empty.
    """
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [
            StimulusRecord.from_row({k: restore(v) if isinstance(v, str) else v for k, v in row.items()})
            for row in csv.DictReader(fh, delimiter="\t")
        ]


def write_data_dictionary(path: str) -> str:
    """Write the JSON data dictionary (column specs); return the path."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(DATA_DICTIONARY, fh, indent=2)
        fh.write("\n")
    return path


def validate_against_folder(
    records: Sequence[StimulusRecord], directory: str,
    *, extensions: tuple[str, ...] = MEDIA_EXTENSIONS,
) -> tuple[list[str], list[str]]:
    """Reconcile manifest vs disk. Returns (missing_files, files_not_in_manifest)."""
    exts = tuple(e.lower() for e in extensions)
    on_disk = {f for f in os.listdir(directory)
               if f.lower().endswith(exts) and not is_hidden(f)}
    in_manifest = {name for r in records for name in (r.filename, r.video) if name}
    missing = sorted(in_manifest - on_disk)       # listed but not present
    extra = sorted(on_disk - in_manifest)          # present but not listed
    return missing, extra


def canonical_filename_for(record: StimulusRecord) -> str | None:
    """The canonical BIDS-style name for a record, or None if unrecognized."""
    emotion = _EMOTION_VALUES.get(record.emotion.lower())
    sex = _SEX_VALUES.get(record.sex.lower())
    if emotion is None or sex is None:
        return None
    ext = os.path.splitext(record.filename)[1] or ".wav"
    # A canonical name may carry entities the record has no column for (take-2,
    # session-b, ...): keep them, or two takes would collapse onto one name.
    placed: dict[str, str] = {}      # sentence / take / voice: a fixed place in the name
    extra: dict[str, str] = {}       # anything else: after the known ones, in their order
    if parse_canonical(record.filename) is not None:
        for key, value in parse_entities(record.filename).items():
            if key in _NAME_ONLY_ENTITIES:
                placed[key] = value
            elif key not in _COLUMN_ENTITIES:
                extra[key] = value
    return to_canonical_filename(
        emotion, sex,
        speaker=record.speaker or None,
        language=record.language or None,
        intensity=record.intensity or None,
        sentence=placed.get("sentence"),
        take=placed.get("take"),
        voice=placed.get("voice"),
        extra=extra,
        extension=ext,
    )


def canonical_rename_plan(records: Sequence[StimulusRecord]) -> list[tuple[str, str]]:
    """Return (old_name, new_name) pairs to convert recognized files to canonical.

    Files already in canonical form (or unrecognized) are skipped. A stimulus's
    video gets the same new name as its sound file, so the two stay a pair.
    """
    plan: list[tuple[str, str]] = []
    for rec in records:
        canonical = canonical_filename_for(rec)
        if not canonical:
            continue
        if canonical != rec.filename:
            plan.append((rec.filename, canonical))
        if rec.video and rec.video != rec.filename:
            new_video = os.path.splitext(canonical)[0] + os.path.splitext(rec.video)[1]
            if new_video != rec.video:
                plan.append((rec.video, new_video))
    return plan


@dataclass(frozen=True, slots=True)
class RenameResult:
    """What a rename pass did: the pairs renamed, and every skip with its reason."""

    applied: list[tuple[str, str]]
    skipped: list[tuple[str, str, str]]      # (old, new, reason)

    def summary(self) -> str:
        text = f"Renamed {len(self.applied)} file(s)."
        if self.skipped:
            reasons = "; ".join(f"{old}: {why}" for old, _new, why in self.skipped[:5])
            more = f" (+{len(self.skipped) - 5} more)" if len(self.skipped) > 5 else ""
            text += f" Skipped {len(self.skipped)}: {reasons}{more}"
        return text


def _bare_name(name: str) -> bool:
    """True for a plain file name (no folder parts, not '.'/'..')."""
    return bool(name) and name not in (".", "..") and os.path.basename(name) == name \
        and not any(sep and sep in name for sep in (os.sep, os.altsep, "/", "\\"))


def _case_only(directory: str, old: str, new: str) -> bool:
    """True if *new* is *old* in other letter case (or the very same file)."""
    if old == new:
        return False
    if os.path.normcase(old) == os.path.normcase(new):
        return True
    src, dst = os.path.join(directory, old), os.path.join(directory, new)
    return os.path.exists(dst) and os.path.samefile(src, dst)


def _rename_problem(directory: str, old: str, new: str) -> str | None:
    """Why *old* can't be renamed to *new* inside *directory*, or ``None`` if it can."""
    if not (_bare_name(old) and _bare_name(new)):
        return "not a plain file name"
    if not os.path.exists(os.path.join(directory, old)):
        return "file not found"
    if os.path.exists(os.path.join(directory, new)) and not _case_only(directory, old, new):
        return f"{new} already exists"
    return None


def _rename(directory: str, old: str, new: str) -> None:
    """Rename one file. A change of letter case only goes through a temporary name."""
    src, dst = os.path.join(directory, old), os.path.join(directory, new)
    if _case_only(directory, old, new):
        tmp = src + ".renaming"
        os.rename(src, tmp)
        os.rename(tmp, dst)
    else:
        os.rename(src, dst)


def _by_stimulus(plan: Sequence[tuple[str, str]]) -> list[list[int]]:
    """The plan's renames grouped by stimulus, as positions in *plan*.

    A sound file and its video share a name, so they share a group.
    """
    groups: dict[str, list[int]] = {}
    for index, (old, _new) in enumerate(plan):
        groups.setdefault(pairing_key(old), []).append(index)
    return list(groups.values())


def _rename_together(directory: str, renames: Sequence[tuple[str, str]]) -> list[str | None]:
    """Rename one stimulus's files, all or none.

    Returns one entry per rename, in order: ``None`` if the file was renamed,
    else the reason it wasn't.
    """
    problems = [_rename_problem(directory, old, new) for old, new in renames]
    if any(problems):     # nothing is touched; the healthy file says why it stayed too
        return [why or "its other file could not be renamed" for why in problems]
    done: list[tuple[str, str]] = []
    for position, (old, new) in enumerate(renames):
        try:
            _rename(directory, old, new)
        except OSError as exc:
            reasons: list[str | None] = [str(exc)] * len(renames)
            for back, (was, now) in reversed(list(enumerate(done))):   # put the pair back together
                try:
                    _rename(directory, now, was)
                    reasons[back] = "put back: its other file could not be renamed"
                except OSError as undo:
                    reasons[back] = f"renamed, but its other file was not ({undo})"
            reasons[position] = str(exc)
            return reasons
        done.append((old, new))
    return [None] * len(renames)


def apply_rename_plan(directory: str, plan: Sequence[tuple[str, str]]) -> RenameResult:
    """Apply a rename plan inside *directory*; never overwrite, never leave it.

    * Only bare file names are accepted -- a plan read from an edited manifest
      can't move files in or out of the folder.
    * An existing target is never overwritten (reported as a collision).
    * A change of letter case only (``A.wav`` -> ``a.wav``) goes through a
      temporary name, because on Windows/macOS the target "already exists".
    * A stimulus's files (a sound file and its video share a name) are renamed
      together or not at all: half a pair under a new name would be a second,
      wrong stimulus.
    * One failing rename doesn't stop the rest; everything is reported, in the
      plan's order.
    """
    reasons: dict[int, str | None] = {}
    for positions in _by_stimulus(plan):
        outcome = _rename_together(directory, [plan[i] for i in positions])
        reasons.update(zip(positions, outcome))
    applied = [pair for i, pair in enumerate(plan) if reasons[i] is None]
    skipped = [(old, new, reasons[i]) for i, (old, new) in enumerate(plan) if reasons[i] is not None]
    return RenameResult(applied=applied, skipped=skipped)


def merge_manifest(
    fresh: Sequence[StimulusRecord],
    existing: Sequence[StimulusRecord],
    *,
    renamed: Sequence[tuple[str, str]] = (),
) -> list[StimulusRecord]:
    """Combine freshly parsed records with an existing (hand-edited) manifest.

    Fields that come from the file name (emotion, sex, speaker, ...) are taken
    from *fresh*; what people typed (word, notes, include, processing flags,
    loudness) and where the files came from is kept from *existing* --
    rebuilding stimuli.tsv used to wipe it. *renamed* (old, new) pairs let a row
    follow its file to a new name. Rows are matched by the stimulus's name
    without its extension, so a row also survives its sound moving from the
    video's own track (``x.mp4``) to a separate file (``x.wav``).
    """
    new_name = dict(renamed)
    kept = {pairing_key(new_name.get(r.filename, r.filename)): r for r in existing}
    merged: list[StimulusRecord] = []
    for rec in fresh:
        old = kept.get(pairing_key(rec.filename))
        if old is not None:
            rec.word, rec.notes, rec.include = old.word, old.notes, old.include
            rec.clipped, rec.trimmed, rec.normalized = old.clipped, old.trimmed, old.normalized
            rec.loudness_lufs = old.loudness_lufs
            rec.language = rec.language or old.language
            rec.intensity = rec.intensity or old.intensity
            rec.source_file = rec.source_file or old.source_file
            rec.source_video = rec.source_video or old.source_video
        merged.append(rec)
    return merged
