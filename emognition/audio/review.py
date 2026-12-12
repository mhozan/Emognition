# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Before and after calibration, clip by clip: the numbers behind the charts.

The Loudness & trim tab plots five quantities for every clip, as recorded and
as calibrated: duration, the silence before and after the speech, loudness and
peak level. Before anything is written the "after" values are *predicted* from
the plan (:func:`before_after` with the plan alone); once the calibrated files
exist they are *measured* from those files (:func:`measure_written`), so the
chart shows what was really written, frame quantisation and all.

How the prediction works -- the same arithmetic :func:`.preprocess.apply_plan`
does: a side whose silence is set runs from ``onset - pad`` to ``offset + pad``
wherever that falls, so the silence before the speech becomes ``pad`` -- cut
down to it, or padded up to it -- and likewise after it (a stimulus with a
picture is never padded: it keeps ``min(onset, pad)``); the gain moves loudness
and peak by the same number of dB, less where the peak ceiling caps it.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .endpoints import detect_endpoints
from .loudness import NormalizationMethod, measure
from .preprocess import BatchPlan, ClipPlan

UNITS: dict[NormalizationMethod, str] = {
    NormalizationMethod.LUFS: "LUFS",
    NormalizationMethod.RMS: "dBFS",
    NormalizationMethod.PEAK: "dBFS",
}
TITLES: dict[NormalizationMethod, str] = {
    NormalizationMethod.LUFS: "Loudness",
    NormalizationMethod.RMS: "RMS level",
    NormalizationMethod.PEAK: "Peak level",
}


def in_sentence(title: str) -> str:
    """A panel title inside a sentence: "Loudness" -> "loudness"; "RMS level" keeps its capitals."""
    first = title.split(" ", 1)[0]
    return title if first.isupper() else title[:1].lower() + title[1:]


# A change of silence under half a millisecond isn't worth a word (a sample or two of rounding).
WORTH_SAYING_MS = 0.5


def silence_words(plan: BatchPlan) -> str:
    """What setting the silences does to *plan*'s clips, as a clause for a status line.

    "up to 420 ms of silence trimmed and up to 80 ms added per clip": only what
    happens is said -- trimming, padding or both -- and which side, when only
    one is set.
    """
    if not plan.trim:
        return "silences left as they are"
    where = ("per clip" if plan.trim_start and plan.trim_end
             else "before the speech" if plan.trim_start else "after the speech")
    trimmed, added = plan.max_trim_ms, plan.max_added_ms
    if added < WORTH_SAYING_MS:
        return f"up to {trimmed:.0f} ms of silence trimmed {where}"
    if trimmed < WORTH_SAYING_MS:
        return f"up to {added:.0f} ms of silence added {where}"
    return f"up to {trimmed:.0f} ms of silence trimmed and up to {added:.0f} ms added {where}"


def not_padded_note(plan: BatchPlan, clip: ClipPlan) -> str:
    """A note for a clip whose silence stays under the margin set for it ("" for every other).

    Only a stimulus with a picture can: its video has no frames to show under
    added silence, so it is trimmed and never padded. The note gives the
    silence it keeps.
    """
    before, after = plan.short_of_margin_ms(clip)
    kept = []
    if before >= WORTH_SAYING_MS:
        kept.append(f"{clip.lead_after_s * 1000.0:.0f} ms before the speech")
    if after >= WORTH_SAYING_MS:
        kept.append(f"{clip.tail_after_s * 1000.0:.0f} ms after the speech")
    return ("Not padded (it has a video): " + ", ".join(kept)) if kept else ""


@dataclass(frozen=True, slots=True)
class Written:
    """One calibrated file, measured after it was written."""

    filename: str
    duration: float
    onset_s: float
    offset_s: float
    loudness_db: float      # in the plan's method's units
    peak_db: float


def measure_written(paths: Sequence[str], method: NormalizationMethod,
                    progress: Callable[[int, int], None] | None = None) -> list[Written]:
    """Measure the calibrated files the way the plan measured the originals."""
    from .source import read_audio

    out: list[Written] = []
    for path in paths:
        data, rate = read_audio(path, always_2d=True)
        onset, offset = detect_endpoints(data, rate)
        peak = float(np.max(np.abs(data))) if data.size else 0.0
        out.append(Written(
            filename=os.path.basename(path),
            duration=data.shape[0] / rate,
            onset_s=onset,
            offset_s=offset,
            loudness_db=measure(data, rate, method),
            peak_db=20.0 * math.log10(max(peak, 1e-12)),
        ))
        if progress is not None:
            progress(len(out), len(paths))
    return out


@dataclass(frozen=True, slots=True)
class Metric:
    """One chart panel: a quantity for every clip, as recorded and as calibrated."""

    key: str
    title: str
    unit: str
    names: tuple[str, ...]
    before: tuple[float, ...]
    after: tuple[float, ...]
    reference: float | None = None    # the target, the ceiling or a silence's margin
    reference_label: str = ""
    limited: tuple[bool, ...] = ()    # clips the peak ceiling held below the target

    @staticmethod
    def span(values: Sequence[float]) -> tuple[float, float]:
        return (min(values), max(values)) if values else (0.0, 0.0)

    @property
    def spread_before(self) -> float:
        lo, hi = self.span(self.before)
        return hi - lo

    @property
    def spread_after(self) -> float:
        lo, hi = self.span(self.after)
        return hi - lo


def before_after(plan: BatchPlan, written: Sequence[Written] | None = None) -> list[Metric]:
    """The panels for *plan*: "after" predicted, or measured when *written* is given."""
    clips = plan.clips
    names = tuple(c.filename for c in clips)
    gains = [plan.gain_applied_db(c) for c in clips]
    if written is not None:
        by_name = {w.filename: w for w in written}
        got = [by_name.get(c.written_name) for c in clips]
        if any(w is None for w in got):
            raise ValueError("the written folder is missing some of the planned files")
    else:
        got = None
    pad_ms, pad_end_ms = plan.pad_s * 1000.0, plan.pad_after_s * 1000.0
    unit = UNITS[plan.method]

    def after(predicted, measured):
        return tuple(measured(w) for w in got) if got is not None else tuple(predicted)

    metrics = [
        Metric(
            "duration", "Duration", "s", names,
            tuple(c.orig_duration for c in clips),
            after((c.new_duration for c in clips), lambda w: w.duration)),
        Metric(
            "lead", "Silence before speech", "ms", names,
            tuple(c.onset_s * 1000.0 for c in clips),
            after((c.lead_after_s * 1000.0 for c in clips),
                  lambda w: w.onset_s * 1000.0),
            reference=pad_ms if plan.trim_start else None, reference_label=f"margin {pad_ms:.0f} ms"),
        Metric(
            "tail", "Silence after speech", "ms", names,
            tuple((c.orig_duration - c.offset_s) * 1000.0 for c in clips),
            after((c.tail_after_s * 1000.0 for c in clips),
                  lambda w: (w.duration - w.offset_s) * 1000.0),
            reference=pad_end_ms if plan.trim_end else None, reference_label=f"margin {pad_end_ms:.0f} ms"),
        Metric(
            "loudness", TITLES[plan.method], unit, names,
            tuple(c.measured_db for c in clips),
            after((c.measured_db + g for c, g in zip(clips, gains)), lambda w: w.loudness_db),
            # (No target line when the levels are left as they are.)
            reference=plan.target_db if plan.normalize else None,
            reference_label=f"target {plan.target_db:g}",
            limited=tuple(c.will_limit for c in clips)),
    ]
    if plan.method is not NormalizationMethod.PEAK:   # for peak, loudness *is* the peak
        metrics.append(Metric(
            "peak", "Peak level", "dBFS", names,
            tuple(c.peak_db for c in clips),
            after((c.peak_db + g for c, g in zip(clips, gains)), lambda w: w.peak_db),
            reference=plan.ceiling_db if plan.normalize else None,
            reference_label=f"ceiling {plan.ceiling_db:g}",
            limited=tuple(c.will_limit for c in clips)))
    return metrics
