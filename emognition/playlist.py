# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""What each trial of a session plays, decided before the participant's window opens.

From the folder's stimuli and how they are to be presented (the *modality*),
this module works out, per trial, a :class:`~emognition.core.playback.Playback`:
the sound file to play, the video to show, and where in the video the sound
starts. Everything that can go wrong is found here, with the window still shut:

* a stimulus that can't be shown in the chosen way (sound only, but no sound;
  a picture, but no video) is left out before the trial order is drawn, and
  counted;
* a sound inside a video is written out to a temporary sound file first (the
  audio engine plays sound files);
* a separate sound file is placed in its video by the one sync rule
  (:func:`emognition.audio.sync.where_sound_starts`), with the folder's
  calibration record -- and a pair it can't place stops the session before it
  starts, naming the files.

Nothing here imports PsychoPy or Qt.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import replace

from .core.emotions import Stimulus
from .core.playback import Modality, Playback
from .core.stimuli import is_audio_name


class PlaylistProblem(Exception):
    """Stimuli that can't be presented as asked; the message names them and says why."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        shown = "\n  ".join(self.problems[:5])
        more = f"\n  (and {len(self.problems) - 5} more)" if len(self.problems) > 5 else ""
        super().__init__(f"Some stimuli can't be presented:\n  {shown}{more}")


def resolve_modality(requested: str, stimuli: Sequence[Stimulus]) -> Modality:
    """``auto`` -> sound and picture when any stimulus has a video, else sound only."""
    if requested != "auto":
        return Modality(requested)
    return Modality.AV if any(s.has_video for s in stimuli) else Modality.AUDIO


def presentable(stimuli: Sequence[Stimulus], modality: Modality) -> tuple[list[Stimulus], dict[str, int]]:
    """The stimuli that can be presented this way, and how many were left out (by reason).

    Sound only keeps every stimulus, without its picture (a video's own sound
    track counts as its sound). With a picture, only stimuli that have a video
    are kept. The order is kept, so a seed draws the same trial order as ever.
    """
    if modality is Modality.AUDIO:
        return [replace(s, video="") for s in stimuli], {}
    kept = [s for s in stimuli if s.has_video]
    missing = len(stimuli) - len(kept)
    return kept, ({"no video": missing} if missing else {})


def _sound_length(path: str) -> float:
    import soundfile as sf

    info = sf.info(path)
    return info.frames / info.samplerate if info.samplerate else 0.0


def _sound_file(stim: Stimulus) -> tuple[str, float, str]:
    """(sound file, its length, problem) for a stimulus that is a sound file."""
    try:
        return stim.path, _sound_length(stim.path), ""
    except (OSError, RuntimeError) as exc:
        return "", 0.0, f"{stim.filename}: {exc}"


def _placed(stim: Stimulus, records: dict) -> tuple[float, float, str]:
    """(where the sound starts in the video, how long it lasts, problem) for a separate sound file."""
    from .audio.sync import where_sound_starts
    from .video import VideoError, probe

    sound_name, video_name = stim.filename, stim.video_filename
    try:
        sound_s, video_s = _sound_length(stim.path), probe(stim.video).duration
    except (VideoError, OSError, RuntimeError) as exc:
        return 0.0, 0.0, f"{sound_name} / {video_name}: {exc}"
    calibrated = records.get(sound_name.casefold())
    record = calibrated.record if calibrated is not None and calibrated.video.casefold() == video_name.casefold() else None
    placement = where_sound_starts(sound_s, video_s, record=record, sound_name=sound_name, video_name=video_name)
    return placement.start_s, sound_s, placement.problem


def _own_track(stim: Stimulus, workdir: str, *, with_sound: bool) -> tuple[str, float, str]:
    """(sound file, its length, problem) for a stimulus whose sound is its video's own track.

    With *with_sound* the track is written out to *workdir*; without, the
    picture's own length is the stimulus's.
    """
    from .video import VideoError, extract_audio, probe

    try:
        if not with_sound:
            return "", probe(stim.video).duration, ""
        wav = os.path.join(workdir, os.path.splitext(stim.video_filename)[0] + ".wav")
        extract_audio(stim.video, wav)
        return wav, _sound_length(wav), ""
    except (VideoError, OSError, RuntimeError) as exc:
        return "", 0.0, f"{stim.video_filename}: {exc}"


def plan_playlist(trials: Sequence[Stimulus], modality: Modality, *, workdir: str,
                  records: dict | None = None) -> list[Playback] | None:
    """One :class:`Playback` per trial; ``None`` when every trial is a plain sound file, as always.

    Args:
        trials: The session's stimuli, in trial order (see :func:`presentable`).
        modality: How they are presented.
        workdir: A folder for sound tracks written out of videos (the caller
            removes it after the session).
        records: The folder's calibration record (``audio.read_calibration``),
            which places trimmed sound files in their videos.

    Raises:
        PlaylistProblem: naming every stimulus that can't be presented.
    """
    if modality is Modality.AUDIO and all(is_audio_name(s.path) for s in trials):
        return None                                   # the sound-only path, exactly as before
    records = records or {}
    playbacks: list[Playback] = []
    problems: list[str] = []
    for stim in trials:
        own_track = not is_audio_name(stim.path)      # the sound is the video's own track
        if modality is Modality.AUDIO and own_track:
            sound, length, problem = _own_track(replace(stim, video=stim.path), workdir, with_sound=True)
            playbacks.append(Playback(sound=sound, duration_s=length))
        elif modality is Modality.AUDIO:
            sound, length, problem = _sound_file(stim)
            playbacks.append(Playback(sound=sound, duration_s=length))
        elif own_track:
            sound, length, problem = _own_track(stim, workdir, with_sound=modality.has_sound)
            playbacks.append(Playback(sound=sound, video=stim.video, video_start_s=0.0, duration_s=length))
        else:
            start, length, problem = _placed(stim, records)
            sound = stim.path if modality.has_sound else ""
            playbacks.append(Playback(sound=sound, video=stim.video, video_start_s=start, duration_s=length))
        if problem:
            problems.append(problem)
    if problems:
        raise PlaylistProblem(problems)
    return playbacks


def media_record(playback: Playback) -> dict:
    """One trial's playback as plain values, for the autosave log and the sidecar."""
    return {"video": os.path.abspath(playback.video) if playback.video else "",
            "video_start_s": round(playback.video_start_s, 6),
            "duration_s": round(playback.duration_s, 6)}


def same_media(saved: dict, playback: Playback, *, tolerance_s: float = 0.002) -> bool:
    """True if *playback* still shows what *saved* (a :func:`media_record`) did."""
    return (os.path.basename(saved.get("video", "")) == os.path.basename(playback.video)
            and abs(float(saved.get("video_start_s", 0.0)) - playback.video_start_s) <= tolerance_s
            and abs(float(saved.get("duration_s", 0.0)) - playback.duration_s) <= tolerance_s)
