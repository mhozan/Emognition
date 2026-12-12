# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Batch preprocessing: plan first, then apply.

The two-step shape is deliberate. :func:`plan_batch` only *reads* the files and
returns a :class:`BatchPlan` describing what *would* change per clip (how much
silence would be trimmed or added, what loudness gain would be applied). The Calibration
UI shows that for confirmation -- so a set that's already clean (tiny trims, near-
zero gain; see :meth:`BatchPlan.is_minor`) can be skipped. Only :func:`apply_plan`
writes anything, and it writes to a *new* folder; originals are never touched.

**Three adjustments, each its own choice:** the silence before the speech, the
silence after it, and the level. A lab may want the levels equalised but every
clip's lead-in left as recorded (it can be part of the stimulus's timing), or
the reverse; whatever is left out is simply not done, and ``calibration.json``
says which were. The two silences are set separately too: each has its own
margin (a face may want a longer lead-in than the voice needs after its last
word).

**A silence is set, not just trimmed.** Trimming and padding are two sides of
one coin: a side that is chosen ends up with exactly its margin, so a longer
silence is cut down to it and a shorter one is padded up to it, with digital
silence. That is what makes the margin mean something: the reaction time from
the end of the file then counts from the same moment after the last word for
every clip, the one recorded with half a second to spare and the one cut 20 ms
after it. (:func:`.endpoints.silence_bounds` is that one range;
:func:`.endpoints.take` reads it.)

**Audiovisual stimuli.** A stimulus with a picture is calibrated through its
sound (a separate sound file, or the video's own track), and the video is
**copied unchanged** -- never re-encoded, never cut. Trimming a sound shortens
it, so ``calibration.json`` records where the calibrated sound's first sample
falls in its video (``video_start_s``); the player shows only that stretch of
picture, and the two stay together. For the same reason a stimulus with a
picture is trimmed but **never padded**: a video has no frames to show before
its first or after its last, so there is nothing to put under added silence.
Its shorter silence is left as it is (:meth:`BatchPlan.short_of_margin_ms`
says by how much). A pair whose lengths disagree with nothing to explain them
is refused (see :mod:`.sync`), because calibrating it would only hide the
problem.

The calibrated folder is complete and movable: the sound files, the videos,
the record, and the source folder's notices (README, licence, citation, the
stimulus manifest) travel together.
"""

from __future__ import annotations

import json
import math
import os
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import soundfile as sf

from ..core.stimuli import is_audio_name
from .endpoints import detect_endpoints, silence_bounds, take
from .loudness import (
    DEFAULT_CEILING_DB,
    DEFAULT_TARGET_DB,
    NormalizationMethod,
    apply_gain,
    measure,
)
from .source import read_audio
from .sync import SoundRecord, where_sound_starts

# The margin of silence around the detected speech: what a longer silence is cut
# down to and a shorter one padded up to. One shared default for the Calibration
# window and scripts/calibrate_audio.py: offset reaction times are measured from
# the end of the *file*, so different margins would shift them.
DEFAULT_PAD_S = 0.10

# Written next to the calibrated clips so a methods section can say exactly what
# was done to the stimuli.
SIDECAR_NAME = "calibration.json"
SIDECAR_FORMAT = "emognition-calibration"
SIDECAR_VERSION = 2

# Files that say what a stimulus set is and who may use it how; they travel to
# the calibrated copy (matched by name, letter case ignored).
NOTICE_PREFIXES = ("readme", "license", "licence", "citation", "notice", "copying")
NOTICE_NAMES = ("dataset_description.json", "stimuli.tsv", "stimuli.json")

# A sound taken from a video's track is written at this precision.
EXTRACTED_SUBTYPE = "PCM_16"
_BYTES_PER_SAMPLE = {"PCM_U8": 1, "PCM_S8": 1, "PCM_16": 2, "PCM_24": 3, "PCM_32": 4,
                     "FLOAT": 4, "DOUBLE": 8}


class CalibrationCancelled(Exception):
    """Apply was stopped part way; the output folder is incomplete (and has no record)."""


@dataclass(frozen=True, slots=True)
class ClipSource:
    """One stimulus to calibrate: where its sound is, and its picture if any."""

    sound: str                 # read the sound from here: a sound file, or the video itself
    video: str = ""            # the stimulus's picture; "" for audio only
    start_s: float = 0.0       # where *sound*'s first sample falls in *video* (see sync.py)
    problem: str = ""          # why its sound can't be placed in its video; Apply refuses

    @property
    def sound_in_video(self) -> bool:
        """True when the sound is the video's own track (no separate sound file)."""
        return bool(self.video) and os.path.normcase(self.sound) == os.path.normcase(self.video)

    @property
    def out_name(self) -> str:
        """The calibrated sound file's name: the source's own, or the video's with ``.wav``."""
        name = os.path.basename(self.sound)
        return name if is_audio_name(name) else os.path.splitext(name)[0] + ".wav"


@dataclass(frozen=True, slots=True)
class ClipPlan:
    """What preprocessing would do to one clip (no audio written yet)."""

    path: str
    filename: str
    rate: int
    orig_duration: float
    onset_s: float
    offset_s: float
    pad_s: float
    new_duration: float
    lead_trim_s: float       # silence removed from the start
    tail_trim_s: float       # silence removed from the end
    measured_db: float       # loudness of the clip as it would be written (method units)
    gain_db: float           # gain that would be applied to hit the target
    will_limit: bool         # True if peak-ceiling would cap the gain (clip-safe)
    peak_db: float = 0.0     # sample peak of the clip as written, dBFS, before any gain
    out_name: str = ""       # the calibrated sound file's name ("" = *filename*)
    channels: int = 1
    video: str = ""          # the stimulus's picture, copied unchanged ("" = none)
    video_start_s: float = 0.0       # where the calibrated sound starts in that video
    video_duration_s: float = 0.0
    sound_in_video: bool = False     # the sound came from the video's own track
    source_start_s: float = 0.0      # where the source sound started in the video
    problem: str = ""                # Apply refuses while any clip has one
    pad_end_s: float | None = None   # the margin after the speech (None = pad_s, as before it)
    lead_pad_s: float = 0.0          # silence added at the start (a clip with less than its margin)
    tail_pad_s: float = 0.0          # silence added at the end

    @property
    def pad_after_s(self) -> float:
        """The margin of silence after the speech (*pad_s* is the one before it)."""
        return self.pad_s if self.pad_end_s is None else self.pad_end_s

    @property
    def trim_ms(self) -> float:
        """Total silence that would be removed, in milliseconds."""
        return (self.lead_trim_s + self.tail_trim_s) * 1000.0

    @property
    def added_ms(self) -> float:
        """Total silence that would be added, in milliseconds."""
        return (self.lead_pad_s + self.tail_pad_s) * 1000.0

    @property
    def lead_after_s(self) -> float:
        """The silence before the speech as the clip would be written."""
        return self.onset_s - self.lead_trim_s + self.lead_pad_s

    @property
    def tail_after_s(self) -> float:
        """The silence after the speech as the clip would be written."""
        return self.orig_duration - self.offset_s - self.tail_trim_s + self.tail_pad_s

    @property
    def written_name(self) -> str:
        return self.out_name or self.filename


@dataclass(frozen=True, slots=True)
class BatchPlan:
    """The full plan for a folder of clips, plus the settings used."""

    clips: list[ClipPlan]
    method: NormalizationMethod
    target_db: float
    ceiling_db: float
    pad_s: float
    out_dir: str
    trim_start: bool = True      # set the silence before the speech (trimmed, or padded, to pad_s)
    trim_end: bool = True        # set the silence after it
    normalize: bool = True       # bring every clip to the target level
    pad_end_s: float | None = None   # the margin after the speech (None = pad_s, as before it)

    @property
    def pad_after_s(self) -> float:
        """The margin of silence after the speech (*pad_s* is the one before it)."""
        return self.pad_s if self.pad_end_s is None else self.pad_end_s

    @property
    def trim(self) -> bool:
        """True if either end's silence is set (trimmed where longer, padded where shorter)."""
        return self.trim_start or self.trim_end

    def gain_applied_db(self, clip: ClipPlan) -> float:
        """The gain *clip* really gets: the planned gain, or less where the ceiling caps it."""
        return min(clip.gain_db, self.ceiling_db - clip.peak_db) if clip.will_limit else clip.gain_db

    @property
    def max_trim_ms(self) -> float:
        return max((c.trim_ms for c in self.clips), default=0.0)

    @property
    def max_added_ms(self) -> float:
        """The most silence any clip would be given, in milliseconds."""
        return max((c.added_ms for c in self.clips), default=0.0)

    def short_of_margin_ms(self, clip: ClipPlan) -> tuple[float, float]:
        """How far *clip*'s silences would stay under the margins set: ``(before, after)``, in ms.

        ``(0, 0)`` for every sound file -- a shorter silence is padded up to its
        margin. Only a stimulus with a picture can be left short: its video has
        no frames to show under added silence, so it is trimmed and never padded.
        """
        if _can_pad(clip.video):
            return 0.0, 0.0
        before = (self.pad_s - clip.lead_after_s) * 1000.0 if self.trim_start else 0.0
        after = (self.pad_after_s - clip.tail_after_s) * 1000.0 if self.trim_end else 0.0
        return max(0.0, before), max(0.0, after)

    @property
    def max_abs_gain_db(self) -> float:
        return max((abs(c.gain_db) for c in self.clips), default=0.0)

    @property
    def loudness_spread_db(self) -> float:
        """Range of measured loudness across clips (how uneven the set is)."""
        vals = [c.measured_db for c in self.clips]
        return (max(vals) - min(vals)) if vals else 0.0

    @property
    def problems(self) -> list[str]:
        """Every clip's objection to being written (empty when Apply may go ahead)."""
        return [c.problem for c in self.clips if c.problem]

    @property
    def n_videos(self) -> int:
        return sum(1 for c in self.clips if c.video)

    def is_minor(self, *, min_trim_ms: float = 30.0, min_gain_db: float = 1.0) -> bool:
        """True if every change is tiny -- the experimenter can safely skip.

        Lets the confirmation step say "these files look already calibrated".
        Silence that would be added counts as silence that would be cut does.
        """
        return (self.max_trim_ms < min_trim_ms and self.max_added_ms < min_trim_ms
                and self.max_abs_gain_db < min_gain_db)


# -- what a folder holds ---------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CalibratedClip:
    """One clip as a folder's calibration.json describes it."""

    file: str
    duration_s: float
    video: str = ""
    video_start_s: float = 0.0
    video_duration_s: float = 0.0

    @property
    def record(self) -> SoundRecord:
        return SoundRecord(self.duration_s, self.video_start_s, self.video_duration_s)


def read_calibration(folder: str) -> dict[str, CalibratedClip]:
    """The clips *folder*'s calibration.json describes, by sound file name (case-folded).

    Empty if there is no record or it can't be read: a folder is then simply
    uncalibrated, never an error.
    """
    try:
        with open(os.path.join(folder, SIDECAR_NAME), encoding="utf-8") as fh:
            record = json.load(fh)
        clips = {}
        for entry in record.get("clips", []):
            clip = CalibratedClip(
                file=str(entry["file"]),
                duration_s=float(entry["duration_s"]),
                video=str(entry.get("video", "")),
                video_start_s=float(entry.get("video_start_s", 0.0)),
                video_duration_s=float(entry.get("video_duration_s", 0.0)),
            )
            clips[clip.file.casefold()] = clip
        return clips
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _sound_duration(path: str) -> float:
    """A sound file's length in seconds, from its header."""
    info = sf.info(path)
    return info.frames / info.samplerate if info.samplerate else 0.0


def folder_sources(folder: str) -> list[ClipSource]:
    """One :class:`ClipSource` per stimulus in *folder*, in file-name order.

    A sound file alone is calibrated as always; a video takes its sound from the
    sound file of the same name, else from its own track. Each separate sound
    file is placed in its video by the one rule (:func:`.sync.where_sound_starts`),
    using the folder's calibration.json when it has one. Files whose names
    Emognition can't read are calibrated too (as before): calibrating needs no
    emotion. Raises OSError if the folder can't be listed.
    """
    from ..naming.pairing import scan_folder

    records = read_calibration(folder)
    sources: list[ClipSource] = []
    for group in scan_folder(folder):
        sound = os.path.join(folder, group.sound or group.video)
        if not group.video:
            sources.append(ClipSource(sound))
            continue
        video = os.path.join(folder, group.video)
        if not group.sound:
            sources.append(ClipSource(video, video))
            continue
        sources.append(_paired_source(sound, video, records.get(group.sound.casefold())))
    return sources


def _paired_source(sound: str, video: str, calibrated: CalibratedClip | None) -> ClipSource:
    """A separate sound file and its video, placed by the sync rule."""
    from ..video import VideoError, probe

    sound_name, video_name = os.path.basename(sound), os.path.basename(video)
    try:
        video_duration = probe(video).duration
        sound_duration = _sound_duration(sound)
    except (VideoError, OSError, RuntimeError) as exc:
        return ClipSource(sound, video, problem=f"Cannot compare {sound_name} with {video_name}: {exc}")
    record = None
    if calibrated is not None and calibrated.video.casefold() == video_name.casefold():
        record = calibrated.record
    placement = where_sound_starts(sound_duration, video_duration, record=record,
                                   sound_name=sound_name, video_name=video_name)
    return ClipSource(sound, video, placement.start_s, placement.problem)


# -- planning -------------------------------------------------------------------------

def _lead_s(onset_s: float, pad_s: float) -> float:
    """The silence trimming takes from a clip's start: all but *pad_s* of it."""
    return max(0.0, onset_s - pad_s)


def _tail_s(duration_s: float, offset_s: float, pad_s: float) -> float:
    """...and from its end."""
    return max(0.0, duration_s - (offset_s + pad_s))


def _added_s(first: int, last: int, n: int, rate: int) -> tuple[float, float]:
    """The silence a range from :func:`.endpoints.silence_bounds` adds to a recording of *n* samples.

    ``(before, after)`` in seconds, and in whole samples: what reaches outside
    the recording is what is added, so a clip that needs none is given exactly
    0.0 (no residue of floating-point arithmetic to be mistaken for a change).
    """
    return max(0, -first) / rate, max(0, last - n) / rate


def _can_pad(video: str) -> bool:
    """A sound file can be given silence; a stimulus with a picture can't (no frames to show under it)."""
    return not video


def plan_batch(
    paths: Sequence[str | ClipSource],
    out_dir: str,
    *,
    method: NormalizationMethod = NormalizationMethod.RMS,
    target_db: float | None = None,
    threshold_db: float = -40.0,
    pad_s: float = DEFAULT_PAD_S,
    pad_end_s: float | None = None,
    trim: bool = True,
    trim_start: bool | None = None,
    trim_end: bool | None = None,
    normalize: bool = True,
    ceiling_db: float = DEFAULT_CEILING_DB,
    progress: Callable[[int, int], None] | None = None,
) -> BatchPlan:
    """Analyse every clip and return what preprocessing *would* do (no writes).

    *paths* are sound files, or :class:`ClipSource` for stimuli with a picture
    (see :func:`folder_sources`). *trim* is for both ends; *trim_start* and
    *trim_end* say otherwise for one of them. *pad_s* is the margin of silence
    before the speech, *pad_end_s* the one after it (the same, unless given):
    a side that is chosen gets exactly its margin -- a longer silence is
    trimmed, a shorter one padded (a stimulus with a picture is only trimmed).
    A side that isn't chosen is left as recorded, and the loudness is measured
    on the clip as it would be written. With *normalize* False the level
    is measured (for the charts) and left as it is: no gain, no limiting.
    *progress*, if given, is told ``(done, total)`` after each clip.
    """
    if target_db is None:
        target_db = DEFAULT_TARGET_DB[method]
    trim_start = trim if trim_start is None else trim_start
    trim_end = trim if trim_end is None else trim_end

    sources = [s if isinstance(s, ClipSource) else ClipSource(s) for s in paths]
    clips: list[ClipPlan] = []
    for source in sources:
        clips.append(_plan_clip(source, method=method, target_db=target_db, threshold_db=threshold_db,
                                pad_s=pad_s, pad_end_s=pad_end_s, trim_start=trim_start, trim_end=trim_end,
                                normalize=normalize, ceiling_db=ceiling_db))
        if progress is not None:
            progress(len(clips), len(sources))

    return BatchPlan(
        clips=clips, method=method, target_db=target_db, ceiling_db=ceiling_db, pad_s=pad_s,
        out_dir=out_dir, trim_start=trim_start, trim_end=trim_end, normalize=normalize,
        pad_end_s=pad_end_s,
    )


def _plan_clip(source: ClipSource, *, method: NormalizationMethod, target_db: float, threshold_db: float,
               pad_s: float, pad_end_s: float | None, trim_start: bool, trim_end: bool, normalize: bool,
               ceiling_db: float) -> ClipPlan:
    """What calibration would do to one stimulus's sound."""
    data, rate = read_audio(source.sound)
    n = data.shape[0]
    orig_duration = n / rate
    pad_after = pad_s if pad_end_s is None else pad_end_s
    onset_s, offset_s = detect_endpoints(data, rate, threshold_db=threshold_db)
    pads = _can_pad(source.video)
    first, last = silence_bounds(n, rate, onset_s, offset_s, pad_s, start=trim_start, end=trim_end,
                                 pad_end_s=pad_after, pad=pads)
    kept = take(data, first, last)             # the clip as it would be written: trimmed, padded
    lead_pad_s, tail_pad_s = _added_s(first, last, n, rate)

    measured_db = measure(kept, rate, method)
    gain_db, will_limit = 0.0, False
    if normalize:
        gain_db = target_db - measured_db
        _, will_limit = apply_gain(kept, gain_db, ceiling_db)
    peak = float(np.max(np.abs(kept))) if kept.size else 0.0

    video_duration = 0.0
    if source.video:
        from ..video import probe

        video_duration = probe(source.video).duration
    return ClipPlan(
        path=source.sound,
        filename=os.path.basename(source.sound),
        rate=rate,
        orig_duration=orig_duration,
        onset_s=onset_s,
        offset_s=offset_s,
        pad_s=pad_s,
        new_duration=kept.shape[0] / rate,
        lead_trim_s=_lead_s(onset_s, pad_s) if trim_start else 0.0,
        tail_trim_s=_tail_s(orig_duration, offset_s, pad_after) if trim_end else 0.0,
        measured_db=measured_db,
        gain_db=gain_db,
        will_limit=will_limit,
        peak_db=20.0 * math.log10(max(peak, 1e-12)),
        out_name=source.out_name,
        channels=1 if data.ndim == 1 else data.shape[1],
        video=source.video,
        video_start_s=source.start_s + max(first, 0) / rate,
        video_duration_s=video_duration,
        sound_in_video=source.sound_in_video,
        source_start_s=source.start_s,
        problem=source.problem,
        pad_end_s=pad_end_s,
        lead_pad_s=lead_pad_s,
        tail_pad_s=tail_pad_s,
    )


# -- checks before writing ----------------------------------------------------------------

def _same_folder(a: str, b: str) -> bool:
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    return os.path.isdir(a) and os.path.isdir(b) and os.path.samefile(a, b)


def _check_outputs(plan: BatchPlan) -> None:
    """Refuse plans that would overwrite originals, collide on a name, or hide a sync problem."""
    out = os.path.abspath(plan.out_dir)
    for clip in plan.clips:
        for source in (clip.path, clip.video):
            if source and _same_folder(os.path.dirname(os.path.abspath(source)), out):
                raise ValueError(
                    f"The output folder is the input folder ({out}); choose another one "
                    "so the original recordings are never overwritten."
                )
    for kind, names in (("file", [c.written_name for c in plan.clips]),
                        ("video", [os.path.basename(c.video) for c in plan.clips if c.video])):
        folded = [os.path.normcase(n).casefold() for n in names]
        duplicates = sorted({n for n, f in zip(names, folded) if folded.count(f) > 1})
        if duplicates:
            raise ValueError(f"Two inputs would be written to the same {kind}: " + ", ".join(duplicates))
    if plan.problems:
        shown = "; ".join(plan.problems[:3])
        more = f" (and {len(plan.problems) - 3} more)" if len(plan.problems) > 3 else ""
        raise ValueError(f"Nothing written: {shown}{more}")


def _silence_changes(clip: ClipPlan, trim_start: bool, trim_end: bool) -> tuple[float, float, float, float]:
    """What setting the chosen sides' silence does to *clip*, in seconds.

    ``(cut at the start, cut at the end, added at the start, added at the end)``:
    on each side one of the two is zero -- a silence is longer than its margin
    or shorter, never both -- and both are for a side that isn't chosen.
    """
    n = int(round(clip.orig_duration * clip.rate))
    first, last = silence_bounds(n, clip.rate, clip.onset_s, clip.offset_s, clip.pad_s,
                                 start=trim_start, end=trim_end, pad_end_s=clip.pad_after_s,
                                 pad=_can_pad(clip.video))
    return (
        _lead_s(clip.onset_s, clip.pad_s) if trim_start else 0.0,
        _tail_s(clip.orig_duration, clip.offset_s, clip.pad_after_s) if trim_end else 0.0,
        *_added_s(first, last, n, clip.rate),
    )


def _subtype(clip: ClipPlan) -> str:
    """The calibrated sound's sample format: the source's own (e.g. PCM_16), or PCM_16 from a video."""
    return sf.info(clip.path).subtype if is_audio_name(clip.path) else EXTRACTED_SUBTYPE


def _bytes_needed(plan: BatchPlan, trim_start: bool, trim_end: bool) -> int:
    """About how much disk space Apply will use (sound files, plus videos not yet copied)."""
    total = 0
    for clip in plan.clips:
        lead_trim, tail_trim, lead_pad, tail_pad = _silence_changes(clip, trim_start, trim_end)
        seconds = clip.orig_duration - lead_trim - tail_trim + lead_pad + tail_pad
        total += int(seconds * clip.rate * clip.channels * _BYTES_PER_SAMPLE.get(_subtype(clip), 4)) + 44
        if clip.video:
            target = os.path.join(plan.out_dir, os.path.basename(clip.video))
            if not _already_copied(clip.video, target):
                total += os.path.getsize(clip.video)
    return total


def _check_space(plan: BatchPlan, trim_start: bool, trim_end: bool) -> None:
    """Refuse to start when the output's disk can't hold the result (with 5 % to spare)."""
    probe_dir = os.path.abspath(plan.out_dir)
    while not os.path.isdir(probe_dir) and os.path.dirname(probe_dir) != probe_dir:
        probe_dir = os.path.dirname(probe_dir)
    needed = _bytes_needed(plan, trim_start, trim_end)
    free = shutil.disk_usage(probe_dir).free
    if needed * 1.05 > free:
        raise ValueError(f"Not enough free disk space for {plan.out_dir}: needs about "
                         f"{needed / 1e6:,.0f} MB, {free / 1e6:,.0f} MB free.")


# -- writing ----------------------------------------------------------------------------

def _already_copied(src: str, dst: str) -> bool:
    """True if *dst* is an earlier copy of *src* (same size and modification time)."""
    try:
        a, b = os.stat(src), os.stat(dst)
    except OSError:
        return False
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) < 0.01


def copy_unchanged(src: str, dst: str) -> bool:
    """Copy *src* to *dst* byte for byte; return False if an identical copy was already there.

    Written under a temporary name and then renamed, so a copy stopped half
    way never looks complete. The modification time is kept, which is how a
    later Apply recognises the copy.
    """
    if _already_copied(src, dst):
        return False
    part = dst + ".part"
    try:
        shutil.copy2(src, part)
        os.replace(part, dst)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return True


def _copy_notices(plan: BatchPlan) -> list[str]:
    """Copy the source folder's notices (README, licence, citation, manifest) into the output."""
    folders = {os.path.dirname(os.path.abspath(c.path)) for c in plan.clips}
    if len(folders) != 1:
        return []
    (folder,) = folders
    copied = []
    for name in sorted(os.listdir(folder)):
        lower = name.lower()
        if (lower.startswith(NOTICE_PREFIXES) or lower in NOTICE_NAMES) and os.path.isfile(os.path.join(folder, name)):
            copy_unchanged(os.path.join(folder, name), os.path.join(plan.out_dir, name))
            copied.append(name)
    return copied


def _gain_really_applied(data: np.ndarray, gain_db: float, ceiling_db: float, limited: bool) -> float:
    """The gain *data* got from :func:`apply_gain`: *gain_db*, or less where the ceiling capped it."""
    if not limited or not data.size:
        return gain_db
    return ceiling_db - 20.0 * math.log10(max(float(np.max(np.abs(data))), 1e-12))


def _clip_record(plan: BatchPlan, clip: ClipPlan, *, trim_start: bool, trim_end: bool, normalize: bool,
                 start: int, written: np.ndarray, gain_db: float, applied_db: float, limited: bool) -> dict:
    """calibration.json's entry for one clip: what was really done to it."""
    lead_trim, tail_trim, lead_pad, tail_pad = _silence_changes(clip, trim_start, trim_end)
    entry = {
        "file": clip.written_name,
        "source": clip.path,
        "sound_from": "video" if clip.sound_in_video else "file",
        "original_duration_s": round(clip.orig_duration, 4),
        "duration_s": round(written.shape[0] / clip.rate, 6),
        "lead_trim_s": round(lead_trim, 4),    # silence cut from the start
        "tail_trim_s": round(tail_trim, 4),    # ...and from the end
        "lead_pad_s": round(lead_pad, 4),      # silence added at the start (a shorter one, padded)
        "tail_pad_s": round(tail_pad, 4),      # ...and at the end
        "gain_db": round(gain_db, 3) if normalize else 0.0,
        "gain_applied_db": round(applied_db, 3) if normalize else 0.0,
        "peak_limited": limited if normalize else False,
    }
    if clip.video:
        from ..video import probe

        info = probe(clip.video)
        entry.update({
            "video": os.path.basename(clip.video),
            "video_source": clip.video,
            "video_start_s": round(clip.source_start_s + start / clip.rate, 6),
            "video_duration_s": round(info.duration, 6),
            "video_frames": info.n_frames,
            "video_fps": round(info.fps, 4),
        })
    return entry


def _write_sidecar(plan: BatchPlan, entries: list[dict], *, trim_start: bool, trim_end: bool,
                   normalize: bool) -> str:
    """Record the settings and per-clip changes next to the calibrated clips."""
    from .. import __version__

    folders = {os.path.dirname(os.path.abspath(c.path)) for c in plan.clips}
    record = {
        "format": SIDECAR_FORMAT,
        "format_version": SIDECAR_VERSION,
        "app_version": __version__,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_folder": folders.pop() if len(folders) == 1 else "",
        "method": plan.method.value,
        "target_db": plan.target_db,
        "ceiling_db": plan.ceiling_db,
        "pad_s": plan.pad_s,                   # the margin of silence before the speech
        "pad_end_s": plan.pad_after_s,         # ...and after it
        "trimmed": trim_start or trim_end,
        "trimmed_start": trim_start,           # the silence before the speech was set to its margin
        "trimmed_end": trim_end,               # ...and the one after it
        # A side that is set is cut down to its margin where longer and padded up
        # to it where shorter (sound files; a stimulus with a video is only cut).
        # Records written before calibration could pad have no such line.
        "padded": trim_start or trim_end,
        "normalized": normalize,
        "clips": entries,
    }
    path = os.path.join(plan.out_dir, SIDECAR_NAME)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
        fh.write("\n")
    return path


def apply_plan(
    plan: BatchPlan,
    *,
    trim: bool | None = None,
    normalize: bool | None = None,
    progress: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> list[str]:
    """Write the calibrated clips to ``plan.out_dir``; return the written sound files' paths.

    Originals are read but never modified: a plan whose output folder is an
    input folder, whose outputs would collide on a name, or that holds a pair it
    can't place in sync, is refused (ValueError) before anything is written --
    as is one that wouldn't fit on the disk. Output keeps each source sound
    file's name and sample format (e.g. 16-bit PCM); a sound taken from a video
    is written as ``<video name>.wav``, 16-bit. Videos are copied unchanged.
    A ``calibration.json`` records exactly what was done.

    What is done is the plan's own choice of adjustments; *trim* (both ends'
    silence set, or neither) and *normalize* overrule it. Gain is measured on
    the signal actually written: the clip with its silences set when they are,
    the clip as recorded when not -- silence lowers an RMS measurement, so
    reusing the other figure would miss the target. *should_stop*, if given,
    is asked before each clip; when it says yes, :class:`CalibrationCancelled`
    is raised and no record is written.
    """
    trim_start, trim_end = (plan.trim_start, plan.trim_end) if trim is None else (trim, trim)
    as_planned = (trim_start, trim_end) == (plan.trim_start, plan.trim_end) and plan.normalize
    if normalize is None:
        normalize = plan.normalize
    _check_outputs(plan)
    os.makedirs(plan.out_dir, exist_ok=True)
    _check_space(plan, trim_start, trim_end)
    written: list[str] = []
    entries: list[dict] = []
    for clip in plan.clips:
        if should_stop is not None and should_stop():
            raise CalibrationCancelled(
                f"Stopped after {len(written)} of {len(plan.clips)} clips; {plan.out_dir} is incomplete.")
        data, rate = read_audio(clip.path)
        subtype = _subtype(clip)               # preserve e.g. PCM_16
        first, last = silence_bounds(data.shape[0], rate, clip.onset_s, clip.offset_s, clip.pad_s,
                                     start=trim_start, end=trim_end, pad_end_s=clip.pad_after_s,
                                     pad=_can_pad(clip.video))
        data = take(data, first, last)
        gain_db = applied_db = 0.0
        limited = False
        if normalize:
            gain_db = clip.gain_db if as_planned else plan.target_db - measure(data, rate, plan.method)
            before = data
            data, limited = apply_gain(data, gain_db, plan.ceiling_db)
            applied_db = _gain_really_applied(before, gain_db, plan.ceiling_db, limited)
        out_path = os.path.join(plan.out_dir, clip.written_name)
        sf.write(out_path, data, rate, subtype=subtype)
        if clip.video:
            copy_unchanged(clip.video, os.path.join(plan.out_dir, os.path.basename(clip.video)))
        written.append(out_path)
        entries.append(_clip_record(plan, clip, trim_start=trim_start, trim_end=trim_end, normalize=normalize,
                                    start=max(first, 0), written=data, gain_db=gain_db,
                                    applied_db=applied_db, limited=limited))
        if progress is not None:
            progress(len(written), len(plan.clips))
    _copy_notices(plan)
    _write_sidecar(plan, entries, trim_start=trim_start, trim_end=trim_end, normalize=normalize)
    return written
