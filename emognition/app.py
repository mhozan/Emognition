# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Application entry point -- what the double-click executable runs.

Started with no arguments it opens the experimenter setup window; given session
options (``--participant ...``) it runs one session in this process and writes
the reports. The setup window launches sessions exactly that way, as a separate
process, because a Qt window and the PsychoPy window must never share one.

Two modes:
  * ``emognition``               run a session (GUI)
  * ``emognition --selfcheck``   import/initialise everything and exit 0
        -- a headless smoke test we run against the *frozen* binary to prove the
        PyInstaller bundle is complete, without needing a display.
"""

from __future__ import annotations

import argparse
import json as _json
import os
import random
import secrets
import sys
import tempfile
from datetime import datetime
from typing import NoReturn

from . import __version__


def _selfcheck() -> int:
    """Import the whole stack and initialise PsychoPy; print OK and exit.

    This is the headless gate for the packaged build: if a data file or hidden
    import is missing from the bundle, importing these will fail here instead of
    in front of a participant.
    """
    from .runtime import bootstrap, ptb_audio_problem

    bootstrap()
    problem = ptb_audio_problem()      # a bundle that would crash at the first sound fails here
    if problem:
        raise RuntimeError(problem)
    # Importing these pulls in the audio/visual/keyboard backends + report deps.
    import psychtoolbox  # noqa: F401
    from psychopy import sound, visual  # noqa: F401  (visual: import check only)
    from psychopy.hardware import keyboard  # noqa: F401
    if sys.platform == "darwin":
        # The window backend imports AppKit (PyObjC) as it loads: a bundle
        # without PyObjC would only fail once the participant's window opens.
        import psychopy.visual.backends.pygletbackend  # noqa: F401

    from .core import EMOTIONS_IN_ORDER, scan_audio_dir  # noqa: F401
    from .core.backgrounds import CALM_GRADIENT, list_pictures
    from .imaging import render_background
    from .imaging.faces import render_face, with_key_badge
    from .reports import write_html_report  # noqa: F401
    from .ui.assets import Caption, audio_dir, backgrounds_dir, emoticon_path
    from .ui.experiment_window import TestExperiment  # noqa: F401
    # The experimenter's Qt windows are imported too -- never opened: a Qt window
    # and the PsychoPy one must not share a process -- so a bundle missing a module
    # of the setup or calibration window fails here, not when the experimenter clicks.
    from .ui import calibration_window, config_window, monitor_window  # noqa: F401

    # The audio engine the RTs depend on must load from the bundle: PsychoPy would
    # otherwise fall back quietly, and PsychPortAudio failing to load is exactly
    # what broke an arm64 macOS build once.
    backend = sound.Sound.resolveBackend().__name__
    if backend != "psychopy.sound.backend_ptb":
        raise RuntimeError(f"audio backend is {backend}, not PsychToolbox")
    n_clips = len([f for f in os.listdir(audio_dir()) if f.endswith(".wav")])
    pictures = list_pictures(backgrounds_dir())
    # Decode the default and one bundled picture: proves Pillow's codecs are bundled.
    for source in [CALM_GRADIENT, *pictures[:1]]:
        _image, problem = render_background(source, (64, 36))
        if problem:
            raise RuntimeError(problem)
    # Every emotion has its face in both shapes and every caption set; and a renamed emotion's
    # face -- drawn at run time, in the Noto Sans Bold that ships with PsychoPy --
    # can be drawn from inside the bundle.
    missing = [path for e in EMOTIONS_IN_ORDER for c in Caption for shape in ("tile", "round")
               if not os.path.exists(path := emoticon_path(e, c, shape=shape))]
    if missing:
        raise RuntimeError(f"face pictures missing: {', '.join(missing)}")
    for shape in ("tile", "round"):
        if with_key_badge(render_face("scared", "fearful", 64, shape=shape), "2", shape=shape).size != (80, 80):
            raise RuntimeError("a renamed face could not be drawn")
    ffmpeg, n_av = _selfcheck_video()
    print(f"Emognition {__version__} self-check OK "
          f"(python {sys.version.split()[0]}, PTB audio, {n_clips} bundled clips, "
          f"{n_av} audiovisual samples, {ffmpeg}, {len(pictures)} background pictures)")
    return 0


def _selfcheck_video() -> tuple[str, int]:
    """Write, probe, decode and read a five-frame clip; count the audiovisual samples.

    A bundle whose ffmpeg is missing or can't run fails here, in CI, on every
    system. A frozen build must use its own ffmpeg -- imageio-ffmpeg would
    otherwise fall back quietly to whatever ffmpeg the computer has -- unless
    IMAGEIO_FFMPEG_EXE names one on purpose.
    """
    import numpy as np

    from .naming import scan_stimuli
    from .ui.assets import audiovisual_dir
    from .video import decode_stretch, ffmpeg_exe, ffmpeg_version, probe, read_audio
    from .video.synth import grey_frames, write_clip

    exe = ffmpeg_exe()
    bundle = getattr(sys, "_MEIPASS", None)
    chosen = bool(os.environ.get("IMAGEIO_FFMPEG_EXE"))
    if bundle and not chosen and not os.path.abspath(exe).startswith(os.path.abspath(bundle)):
        raise RuntimeError(f"the bundle's ffmpeg is missing; found {exe} instead")
    with tempfile.TemporaryDirectory(prefix="emognition-check-") as folder:
        t = np.arange(4800) / 48000.0
        clip = write_clip(os.path.join(folder, "check.mkv"), grey_frames(5), 25,
                          audio=(0.25 * np.sin(2 * np.pi * 440 * t)).astype(np.float32))
        info = probe(clip)
        frames = decode_stretch(clip, 0.0, 0.2, (32, 18)).frames
        levels = [int(round(f.mean())) for f in frames]
        sound, rate = read_audio(clip)
        if (info.n_frames, levels, rate) != (5, [0, 10, 20, 30, 40], 48000) or sound.shape[0] < 4800:
            raise RuntimeError(f"video check failed: {info.n_frames} frames, levels {levels}, "
                               f"sound {sound.shape} at {rate} Hz")
    n_av = sum(1 for s in scan_stimuli(audiovisual_dir()) if s.has_video)
    words = ffmpeg_version().split()          # "ffmpeg version 7.0.2-static https://..."
    return f"ffmpeg {words[2] if len(words) > 2 else '?'}", n_av


def _psychopy_quit(code: int = 0) -> NoReturn:
    """Shut PsychoPy down cleanly, then exit with *code*.

    ``psychopy.core.quit()`` tidies up (audio streams, windows) and then calls
    ``sys.exit(0)`` itself, which would hide a failure from the setup window; we
    catch that exit and use our own code. It also imports psychopy.iohub, which
    needs pythoncom on Windows -- if that import fails we simply exit.
    """
    try:
        from psychopy import core
        core.quit()
    except SystemExit:
        pass
    except (ImportError, ModuleNotFoundError):
        pass
    sys.exit(code)


def _use_utf8_output() -> None:
    """Make stdout/stderr UTF-8 so printing never fails on a participant's name.

    A piped stdout on Windows defaults to the ANSI code page with strict errors:
    printing "José" or a Mandarin caption could raise *after* the session. The
    setup window decodes the pipe as UTF-8.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass   # not a reconfigurable text stream (e.g. None in a windowed build)


def _emit(data: dict) -> None:
    """Write one JSON status line to stdout for the experimenter monitor.

    Never raises: if the setup window has gone away (a broken pipe), the session
    -- and above all its reports -- must carry on regardless.
    """
    try:
        print(_json.dumps(data), flush=True)
    except (OSError, ValueError):
        pass


def _prepare_save_dir(path: str) -> str:
    """Create the report folder and prove it is writable -- before, not after, the session."""
    os.makedirs(path, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path, prefix=".emognition-write-test-"):
        pass
    return path


def _report_base(save_dir: str, participant: str, started: datetime) -> str:
    """'<save_dir>/<participant>_<YYYYmmdd_HHMMSS>' (participant reduced to safe characters)."""
    from .config import participant_file_stem

    stem = participant_file_stem(participant)
    return os.path.join(save_dir, f"{stem}_{started.strftime('%Y%m%d_%H%M%S')}")


def _safe_timing(experiment) -> dict:
    """The experiment's timing QA, or {} -- QA must never cost the session's data."""
    try:
        return experiment.timing_summary()
    except Exception as exc:  # noqa: BLE001
        print(f"Timing summary unavailable: {exc!r}", file=sys.stderr)
        return {}


def _timing_rows(seed: int, timing: dict) -> dict[str, str]:
    """Session-details rows for the reports: the seed and the timing quality."""
    rows = {"Random seed": str(seed)}
    hz = timing.get("refresh_hz")
    if hz:
        rows["Refresh rate"] = f"{hz:.1f} Hz" + ("" if timing.get("refresh_measured") else " (assumed)")
    recorded = timing.get("frames_recorded")
    if recorded:
        dropped = timing.get("frames_dropped", 0)
        rows["Dropped frames"] = f"{dropped} of {recorded:,} ({100.0 * dropped / recorded:.2f}%)"
    latency = timing.get("audio_predicted_latency_ms")
    if latency is not None:
        rows["Audio latency (predicted)"] = f"{latency:.1f} ms"
    video = timing.get("video") or {}
    if video.get("playbacks"):
        mean, worst = video.get("late_start_ms_mean"), video.get("late_start_ms_max")
        if mean is not None:
            rows["Video start"] = f"{mean:.1f} ms late on average, {worst:.1f} ms at most"
        rows["Video frames skipped"] = (f"{video.get('skipped_frames', 0)} "
                                        f"({video.get('late_refreshes', 0)} late refreshes)")
        if video.get("av_offset_ms"):
            rows["Sound after picture"] = f"{video['av_offset_ms']:+.1f} ms (set)"
    pointer = timing.get("pointer") or {}
    if pointer.get("mouse_answers"):
        # The circle's promise -- every face equally far -- holds for an answer
        # that began with the pointer at its centre: say how many did, and how.
        row = (f"{pointer.get('from_centre', 0)} of {pointer['mouse_answers']} mouse answers "
               "began at the circle's centre")
        if pointer.get("by_click"):
            row += (" (this system doesn't let a program move the pointer: the participant "
                    "clicked a button at the centre before each clip)")
        rows["Pointer start"] = row
    return rows


def _add_speech_offset_rts(responses, trials) -> dict[str, list[float]]:
    """Fill in each response's RT from the end of speech; return the speech spans.

    The "offset" RT counts from the end of the *file*, so trailing silence or
    calibration padding shifts it (100 ms of padding is 100 ms of RT). This one
    counts from the detected end of speech in each clip. Done after the session:
    it costs nothing while anything is timed. A clip that can't be read (or a
    trial without an RT) just gets no value.

    Returns ``{file name: [speech onset s, speech end s]}`` for the sidecar.
    """
    from .audio import speech_span

    by_name = {os.path.basename(t.path): t.path for t in trials}   # clips found after a move
    spans: dict[str, tuple[float, float] | None] = {}
    for r in responses:
        path = r.stimulus.path
        if not os.path.exists(path):
            path = by_name.get(os.path.basename(path), path)
        if path not in spans:
            try:
                spans[path] = speech_span(path)
            except Exception as exc:  # noqa: BLE001 -- extra measure only, never fatal
                print(f"No speech endpoints for {path}: {exc!r}", file=sys.stderr)
                spans[path] = None
        span = spans[path]
        if span is not None and r.rt_onset is not None:
            r.rt_speech_offset = r.rt_onset - span[1]
    return {os.path.basename(path): [round(span[0], 4), round(span[1], 4)]
            for path, span in spans.items() if span is not None}


def _write_reports(responses, base: str, info, record: dict | None = None) -> tuple[str | None, list[str]]:
    """Write every report format; return (HTML path or None, formats that failed).

    The raw per-trial CSV goes first, then the JSON sidecar (*record*: how the
    session was run), so the data is on disk before anything fancier is
    attempted; each format is isolated, so a plotting or font problem in the
    PDF can't take the others (or the data) with it.
    """
    from .reports import (
        write_confusion_csv,
        write_csv_report,
        write_excel_report,
        write_html_report,
        write_pdf_report,
    )
    from .reports.sidecar import write_session_sidecar

    writers = (
        ("CSV", lambda: write_csv_report(responses, base + ".csv")),
        ("JSON", lambda: write_session_sidecar(base + ".json", record or {})),
        ("confusion CSV", lambda: write_confusion_csv(responses, base + "_confusion.csv")),
        ("Excel", lambda: write_excel_report(responses, base + ".xlsx", info=info)),
        ("HTML", lambda: write_html_report(responses, base + ".html", info=info)),
        ("PDF", lambda: write_pdf_report(responses, base + ".pdf", info=info)),
    )
    html, failed = None, []
    for name, write in writers:
        try:
            written = write()
        except Exception as exc:  # noqa: BLE001 -- one failing format must not lose the rest
            failed.append(name)
            print(f"Could not write the {name} report: {exc!r}", file=sys.stderr)
            continue
        if name == "HTML":
            html = written
    return html, failed


# Settings a resumed session takes from its log, except these (the display can
# differ, and the log itself is what's being resumed).
_RESUME_KEEP = frozenset({"resume", "screen", "fullscreen", "no_begin"})


def _apply_saved_settings(args: argparse.Namespace, saved: dict) -> None:
    """Resume with the interrupted session's own settings (participant, mode, ...).

    A log written before a setting existed gets what sessions did then, not
    today's default: the faces in the original's column, the built-in names.
    """
    from .core.layout import LEGACY_LAYOUT

    for key, value in saved.items():
        if key not in _RESUME_KEEP and hasattr(args, key):
            setattr(args, key, value)
    if "layout" not in saved:
        args.layout = LEGACY_LAYOUT.value
    if "emotion_name" not in saved:
        args.emotion_name = None
    if "key" not in saved:
        args.key = None                 # the usual keys
    if "key_numbers" not in saved:
        args.key_numbers = True         # ...and their numbers on the faces


def _stimuli_from_paths(paths: list[str], folder: str, videos: list[str] | None = None):
    """The interrupted session's trial order, re-parsed from its saved file paths.

    A file that's no longer at its saved path (the app was moved or updated in
    between) is looked up by name in *folder*: the name is what says which
    emotion and voice it is. *videos* (one per trial, "" for none) gives each
    trial its picture back.

    Raises:
        ValueError: naming a file that can't be found either way.
    """
    from dataclasses import replace

    from .naming import parse_any

    def found(path: str) -> str:
        return path if os.path.exists(path) else os.path.join(folder, os.path.basename(path))

    stimuli = []
    for path, video in zip(paths, videos or [""] * len(paths)):
        path = found(path)
        stim = parse_any(path) if os.path.exists(path) else None
        if stim is None:
            raise ValueError(f"Cannot resume: stimulus missing or renamed: {path}")
        if video:
            video = found(video)
            if not os.path.exists(video):
                raise ValueError(f"Cannot resume: video missing or renamed: {video}")
            stim = replace(stim, video=video)
        stimuli.append(stim)
    return stimuli


def _find_stimuli(folder: str):
    """Every stimulus in *folder* (canonical BIDS-style AND legacy names; sound files,
    videos, or both paired by name).

    Raises:
        ValueError: with a message for the experimenter, when the folder can't
            be read (missing, not a folder, no permission) or holds no stimulus.
            It used to be an uncaught ``FileNotFoundError``: a traceback in the
            log where the experimenter needed one plain sentence.
    """
    from .naming import scan_stimuli

    try:
        stimuli = scan_stimuli(folder)   # accepts canonical (BIDS) AND legacy names
    except OSError as exc:
        raise ValueError(f"Cannot read the stimulus folder {folder}: {exc.strerror or exc}") from exc
    if not stimuli:
        raise ValueError(f"No stimuli found in {folder}.")
    return stimuli


def _plan_playbacks(trials, modality, folder: str, workdir: str, saved: list[dict] | None = None):
    """What each trial plays (``None``: sound files only, exactly as always).

    Decided before the window opens (emognition/playlist.py): sound tracks are
    written out of videos into *workdir*, and a separate sound file is placed in
    its video with the folder's calibration record. On a resume, *saved* (the
    log's media, one per trial) must still match: a video replaced or
    re-calibrated in between would make the two halves of one session differ.

    Raises:
        ValueError: naming the stimuli that can't be presented, or that changed.
    """
    from .audio.preprocess import read_calibration
    from .playlist import PlaylistProblem, plan_playlist, same_media

    try:
        playbacks = plan_playlist(trials, modality, workdir=workdir, records=read_calibration(folder))
    except PlaylistProblem as exc:
        raise ValueError(str(exc)) from exc
    if saved is not None and playbacks is not None:
        for stim, before, now in zip(trials, saved, playbacks):
            if not same_media(before, now):
                raise ValueError(f"Cannot resume: {stim.filename} would not be played as it was when "
                                 "the session started (its video or its calibration changed).")
    return playbacks


def _presentation_label(modality, left_out: dict[str, int]) -> str:
    """"Audiovisual", plus what was left out: the reports' Presentation row."""
    if not left_out:
        return modality.label
    return modality.label + " (left out: " + ", ".join(f"{n} with {why}" for why, n in left_out.items()) + ")"


def _open_session_log(path: str, header: dict | None):
    """Start (or, with header=None, continue) the autosave log; None if impossible."""
    from .io.autosave import SessionLog

    try:
        return SessionLog(path, header)
    except OSError as exc:
        print(f"Autosave unavailable ({exc}); trials are only saved at the end.", file=sys.stderr)
        return None


def _run_session(args: argparse.Namespace) -> int:
    """Run a session from CLI settings, then write and open the reports.

    Settings come from the command line (not a GUI dialog) on purpose: opening a
    PyQt6 dialog and then a pyglet/OpenGL PsychoPy window in the *same* process
    crashes on Linux (the two toolkits fight over the GL context). The setup
    window therefore launches this in a separate process.

    Every finished trial is autosaved to ``<base>.partial.jsonl``; with
    ``--resume <that file>`` an interrupted session carries on with the same
    trial order and settings, and its reports cover all of its trials.

    Each trial's playback -- sound only, or a video with its sound -- is settled
    before the window opens (emognition/playlist.py), so a stimulus that can't
    be presented stops the session before the participant sits down.

    Exit codes: 0 done; 1 can't run here (no stimuli, one that can't be
    presented, nowhere to save, or audio that would crash -- see
    runtime.ptb_audio_problem); 2 a bad setting;
    3 the session ran but a report format could not be written (see stderr --
    the CSV is written first, so the raw data is normally still safe).
    """
    _use_utf8_output()
    resume_header, done = None, []
    if args.resume:
        from .io.autosave import read_session_log

        try:
            resume_header, done = read_session_log(args.resume)
        except (OSError, ValueError) as exc:
            print(f"Cannot resume {args.resume}: {exc}", file=sys.stderr)
            return 2
        _apply_saved_settings(args, resume_header.get("settings", {}))
    try:
        emotions = _parse_emotions(args.emotions)
        _use_emotion_names(args.emotion_name, emotions, args.caption)
        keys = _session_keys(args.key, emotions)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    from .runtime import bootstrap, ptb_audio_problem

    bootstrap()
    problem = ptb_audio_problem()
    if problem:                          # say why, instead of segfaulting at the first clip
        print(problem, file=sys.stderr)
        return 1

    from psychopy import visual

    from .core import SessionMode, build_trial_list
    from .core.backgrounds import resolve_background
    from .core.layout import AnswerLayout
    from .core.playback import Modality
    from .io.autosave import PARTIAL_SUFFIX
    from .playlist import media_record, presentable, resolve_modality
    from .ui.assets import Caption, background_folders, default_save_dir, resolve_stimulus_dir
    from .ui.experiment_window import ExperimentAborted, TestExperiment

    stimulus_folder = resolve_stimulus_dir(args.audio_dir)
    saved_media: list[dict] | None = None
    if resume_header:
        seed = int(resume_header["random_seed"])
        # A version-1 log (before pictures) was sound only, and has no media.
        modality = Modality(resume_header.get("modality", "audio"))
        left_out = dict(resume_header.get("stimuli_left_out", {}))
        saved_media = resume_header.get("media")
        try:
            trials = _stimuli_from_paths(resume_header["trial_order"], stimulus_folder,
                                         [m.get("video", "") for m in saved_media] if saved_media else None)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    else:
        try:
            stimuli = _find_stimuli(stimulus_folder)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        # Stimuli that can't be presented this way (no video, for a picture) are
        # left out BEFORE the order is drawn, so the seed still reproduces it.
        modality = resolve_modality(args.modality, stimuli)
        stimuli, left_out = presentable(stimuli, modality)
        if not stimuli:
            print(f"No stimulus in {stimulus_folder} has a video, so none can be presented "
                  f"as {modality.label.lower()}.", file=sys.stderr)
            return 1
        # One recorded seed drives every random choice, so a session's order can be
        # reproduced exactly (--seed) -- the original never seeded its RNG at all,
        # so the first session after each launch always got the same order.
        seed = args.seed if args.seed is not None else secrets.randbelow(2**31 - 1)
        try:
            trials = build_trial_list(stimuli, emotions=emotions, shuffle=not args.no_shuffle,
                                      rng=random.Random(seed), max_run=args.max_run)
        except ValueError as exc:                # --max-run can't be met with these clips
            print(str(exc), file=sys.stderr)
            return 2
    if not trials:
        chosen = ", ".join(e.label for e in emotions)
        print(f"No stimuli in {stimulus_folder} match {chosen}; nothing to present.", file=sys.stderr)
        return 1
    remaining = trials[len(done):]
    try:
        plan = resolve_background(
            args.background, picture_folders=background_folders(),
            every_n=args.background_every, shuffle=args.background_shuffle,
            rng=random.Random(seed + 1), first=args.background_first,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    save_dir = args.save_dir or default_save_dir()
    try:
        _prepare_save_dir(save_dir)
    except OSError as exc:
        print(f"Cannot save reports in {save_dir}: {exc}", file=sys.stderr)
        return 1
    # What each trial plays, settled with the window still shut: a pair that is
    # out of step, or a video ffmpeg can't read, stops here -- not at trial 7.
    workdir = tempfile.TemporaryDirectory(prefix="emognition-")   # sound tracks out of videos
    playbacks = None
    if remaining:
        try:
            playbacks = _plan_playbacks(remaining, modality, stimulus_folder, workdir.name,
                                        saved_media[len(done):] if saved_media else None)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            workdir.cleanup()
            return 1
    media = [*(saved_media or [])[:len(done)], *(media_record(p) for p in playbacks or [])] or None

    mode = SessionMode(args.mode)
    layout = AnswerLayout(args.layout)
    launched = datetime.now()
    log = None
    aborted = False
    begun_at: datetime | None = None
    new_responses = []
    timing: dict = {}

    def _on_trial(response, index: int, total: int) -> None:
        nonlocal log
        if response is not None:
            if log is not None:
                try:
                    log.append(response)        # on disk before the next clip starts
                except OSError as exc:          # e.g. disk full: warn once, carry on
                    print(f"Autosave stopped ({exc}); the remaining trials are saved "
                          "with the reports at the end.", file=sys.stderr)
                    log.close()
                    log = None
            _emit({
                "status": "trial",
                "index": index,
                "total": total,
                "emotion": response.true_emotion.name.lower(),
                "emotion_label": response.true_emotion.label,       # the experimenter's name for it
                "sex": response.sex.name.lower(),
                "responded": response.responded.name.lower() if response.responded else None,
                "responded_label": response.responded.label if response.responded else None,
                "correct": response.is_correct,
                "rt_ms": round(response.rt_offset * 1000) if response.rt_offset is not None else None,
                "attempts": response.n_attempts,
            })
        else:
            # Familiarization (passive): the clip was shown, no response collected.
            _emit({"status": "trial", "index": index, "total": total,
                   "responded": None, "correct": None, "rt_ms": None})

    if remaining:
        win = visual.Window(
            size=(1280, 800), color=(-0.3, -0.3, -0.3), units="height",
            fullscr=args.fullscreen, screen=args.screen,
        )
        try:
            win.winHandle.set_caption("Emognition")  # title bar (windowed only)
        except Exception:
            pass
        experiment = TestExperiment(
            win,
            caption=Caption(_caption_value(args.caption)),
            emotions=emotions,
            allow_replays=args.allow_replays,
            max_replays=args.max_replays,
            amp_visualizer=args.amp_visualizer,
            volume=args.volume,
            mode=mode,
            background=plan,
            first_trial=len(done) + 1,
            retry_until_correct=args.retry_until_correct,
            next_button=args.next_button,
            stars_every=args.stars_every,
            break_every=args.break_every,
            modality=modality,
            av_offset=args.av_offset_ms / 1000.0,
            layout=layout,
            key_numbers=args.key_numbers,
            keys=keys,
        )
        experiment.on_status = _emit             # "paused" / "resumed" -> the monitor
        # A resumed session tells the monitor what's already done, so its trial
        # counter and running accuracy carry on instead of restarting at zero.
        _emit({"status": "start", "total": len(trials), "mode": args.mode,
               "modality": modality.value,
               "participant": args.participant, "done": len(done),
               "n_correct": sum(1 for r in done if r.is_correct),
               "n_answered": sum(1 for r in done if r.answered)})
        try:
            experiment.prepare(remaining, playbacks)   # audio stream, pictures, GPU warm-up
            if args.no_begin:
                begun_at = datetime.now()
            else:
                _emit({"status": "waiting"})
                begun_at = experiment.wait_for_begin()
            _emit({"status": "begun", "total": len(trials), "done": len(done)})
            if mode != SessionMode.PASSIVE_TRAINING:   # familiarization records nothing
                if resume_header:
                    log = _open_session_log(args.resume, None)
                else:
                    base = _report_base(save_dir, args.participant, begun_at)
                    log = _open_session_log(base + PARTIAL_SUFFIX, {
                        "app_version": __version__,
                        "participant": args.participant,
                        "experimenter": args.experimenter,
                        "started_at": begun_at,
                        "base": base,
                        "random_seed": seed,
                        "settings": dict(vars(args)),
                        "audio_folder": stimulus_folder,
                        # Absolute, so a resume started from another folder finds them.
                        "trial_order": [os.path.abspath(t.path) for t in trials],
                        "modality": modality.value,
                        "stimuli_left_out": left_out,
                        "media": media,      # per trial: the video and its stretch (None: sound files)
                    })
            new_responses = experiment.run(remaining, on_trial=_on_trial, playback=playbacks)
        except ExperimentAborted as abort:
            new_responses, aborted = getattr(abort, "partial", []), True
        finally:
            timing = _safe_timing(experiment)
            experiment.close()
            win.close()
            if log is not None:
                log.close()
    workdir.cleanup()                           # the sound tracks written out of videos
    responses = [*done, *new_responses]
    finished_at = datetime.now()
    n_correct = sum(1 for r in responses if r.is_correct)
    n_answered = sum(1 for r in responses if r.answered)
    _emit({"status": "done", "n_correct": n_correct, "n_trials": len(responses),
           "n_answered": n_answered, "aborted": aborted})

    if not responses:
        if log is not None:
            log.discard()                       # nothing to resume
        if mode == SessionMode.PASSIVE_TRAINING:
            print(f"Familiarization complete ({len(trials)} clips presented).")
        else:
            print("No responses recorded.")
        _psychopy_quit(0)

    # Report writers (openpyxl, fpdf2, matplotlib: ~0.5 s of imports) load only
    # now, after the window has closed, instead of delaying the window opening.
    from .core.databases import read_dataset_description, source_line
    from .io import open_path
    from .reports import SessionInfo
    from .reports.sidecar import environment_info

    if resume_header:
        started = datetime.fromisoformat(str(resume_header["started_at"]))
        base = resume_header["base"]            # the reports keep the original name
    else:
        started = begun_at or launched          # the session starts when Begin is pressed
        base = _report_base(save_dir, args.participant, started)
    label = mode.label + (" (resumed)" if resume_header else "") + (" (aborted)" if aborted else "")
    # Where the stimuli came from travels with the folder (dataset_description.json,
    # written by the importer): the reports quote it, so the citation isn't lost.
    description = read_dataset_description(stimulus_folder)
    info = SessionInfo(
        participant=args.participant,
        experimenter=args.experimenter,
        mode=label,
        audio_folder=stimulus_folder,
        presentation=_presentation_label(modality, left_out),
        answer_layout=layout.label,
        stimulus_source=source_line(description),
        background=plan.describe(),
        started_at=started, finished_at=finished_at,
        app_version=__version__,
        extra=_timing_rows(seed, timing),
    )
    speech_spans = _add_speech_offset_rts(responses, trials)
    record = {
        "app_version": __version__,
        "participant": args.participant,
        "experimenter": args.experimenter,
        "mode": args.mode,
        "aborted": aborted,
        "resumed_from": args.resume,
        "n_trials_before_resume": len(done),
        "launched_at": launched,
        "started_at": started,
        "finished_at": finished_at,
        "random_seed": seed,
        "settings": dict(vars(args)),
        "audio_folder": stimulus_folder,          # the stimulus folder (the key keeps its name)
        "trial_order": [t.filename for t in trials],
        "modality": modality.value,
        "modality_requested": args.modality,
        "stimuli_left_out": left_out,
        # The answers on offer, in key order (1..N), under the names the
        # participant and these reports saw; and how the faces were arranged.
        "answers": [{"position": i, "key": keys.answers[e].text, "code": int(e), "emotion": e.word,
                     "name": e.label}
                    for i, e in enumerate(sorted(emotions, key=int), start=1)],
        "keys": keys.record(),                    # what Replay and Begin / Next answered to
        "key_numbers": args.key_numbers,
        "answer_layout": layout.value,
        "media": media,
        "av_offset_ms": args.av_offset_ms,
        "stimulus_source": description,
        "n_trials_planned": len(trials),
        "n_responses": len(responses),
        "n_answered": n_answered,
        "n_pauses": sum(r.n_pauses for r in responses),   # each one replayed its trial
        # Where speech starts and ends in each clip (rt_speech_offset_s is from the end).
        "speech_span_s": speech_spans,
        "background": {"description": plan.describe(), "sources": list(plan.sources),
                       "every_n_trials": plan.every_n, "shuffled": plan.shuffled},
        "timing": timing,
        "environment": environment_info(),
    }
    html, failed = _write_reports(responses, base, info, record)
    log_path = (args.resume if resume_header else base + PARTIAL_SUFFIX)
    if os.path.exists(log_path):
        if "CSV" in failed or (aborted and len(responses) < len(trials)):
            # Keep it: the data isn't safely in a CSV yet, or the session can be
            # finished later with --resume (the reports are then rewritten).
            print(f"Interrupted-session log kept: {log_path}", file=sys.stderr)
        else:
            os.remove(log_path)
    if failed:
        print(f"Reports saved to: {base}.* -- FAILED: {', '.join(failed)} (see messages above)",
              file=sys.stderr)
    else:
        print(f"Reports saved to: {base}.(csv|json|xlsx|html|pdf)")
    if html:
        open_path(html)
    _psychopy_quit(3 if failed else 0)


def _caption_value(choice: str) -> str:
    """Map a caption choice to the Caption enum value ('0'..'3')."""
    return {"english": "0", "mandarin": "1", "none": "2", "spanish": "3"}.get(choice, "2")


def _parse_emotions(spec: str | None):
    """Parse a comma-separated emotion list into Emotions (default: the original five).

    Accepts the 3-letter tags (``hap,sad``) and the full names (``happy,sad``),
    in any letter case, and ``all`` for all eight. Raises ValueError naming
    anything it doesn't recognise: silently dropping an entry would quietly
    change which emotions are tested.
    """
    from .core import EMOTIONS_IN_ORDER, ORIGINAL_EMOTIONS, emotion_from_word

    if not spec or not spec.strip():
        return list(ORIGINAL_EMOTIONS)
    chosen, unknown = [], []
    for item in (t.strip().lower() for t in spec.split(",")):
        if not item:
            continue
        if item == "all":
            chosen.extend(e for e in EMOTIONS_IN_ORDER if e not in chosen)
            continue
        emotion = emotion_from_word(item)
        if emotion is None:
            unknown.append(item)
        elif emotion not in chosen:
            chosen.append(emotion)
    if unknown:
        raise ValueError(
            f"Unknown emotion(s): {', '.join(unknown)}. Use "
            + ", ".join(e.tag for e in EMOTIONS_IN_ORDER) + " (or "
            + ", ".join(e.word for e in EMOTIONS_IN_ORDER) + "), or all."
        )
    return chosen or list(ORIGINAL_EMOTIONS)


def _session_keys(pairs: "list[str] | None", emotions):
    """The session's keys (core/keys.py), with the experimenter's own (``--key angry=ctrl+5``).

    Raises ValueError -- before any window opens -- for a pair that can't be
    read, a key that is reserved, or two actions that would share one.
    """
    from .core.keys import session_keys

    chosen: dict[str, str] = {}
    for pair in pairs or []:
        action, sep, chord = str(pair).partition("=")
        if not sep or not action.strip():
            raise ValueError(f"--key wants ACTION=KEY (e.g. angry=ctrl+5, replay=f9), not {pair!r}.")
        chosen[action.strip()] = chord
    return session_keys(emotions, chosen)


def _use_emotion_names(pairs: "list[str] | None", emotions, caption: str) -> None:
    """Put the experimenter's names for emotions (``--emotion-name scared=Fearful``) in force.

    Raises ValueError -- before any window opens -- for a pair that can't be
    read, a name two emotions would share, or (with English captions, where
    the name goes under the face) one that can't be drawn there.
    """
    from .core import set_emotion_names

    names: dict[str, str] = {}
    for pair in pairs or []:
        word, sep, name = str(pair).partition("=")
        if not sep or not word.strip():
            raise ValueError(f"--emotion-name wants EMOTION=NAME (e.g. scared=Fearful), not {pair!r}.")
        names[word.strip()] = name
    set_emotion_names(names)
    if caption == "english":
        from .imaging.faces import caption_problem

        for emotion in emotions:
            problem = caption_problem(emotion.label.lower()) if emotion.label != emotion.default_label else ""
            if problem:
                raise ValueError(problem)


def _open_config_ui() -> int:
    """Open the PyQt6 experimenter setup screen (the front door)."""
    from .ui.config_window import run_config_ui

    return run_config_ui()


def _open_calibration_ui() -> int:
    """Open the PyQt6 Calibration window."""
    from .ui.calibration_window import run_calibration_ui

    return run_calibration_ui()


def _play_tone(rms: float, seconds: float, volume: float = 0.8) -> int:
    """Play the SPL calibration tone, then exit (run as a subprocess, no window).

    Kept out of the Qt process on purpose; the Calibration window starts/stops
    this via QProcess so audio never shares the GUI process.

    The tone goes through exactly the path a stimulus does -- one stereo stream
    (a mono file plays in both ears), at the session's *volume* -- so a level
    set on a meter with the tone is the level the clips are heard at. (It used
    to play mono at full volume: 1.9 dB above the clips at the default 0.8.)
    """
    import tempfile

    import soundfile as sf

    from .runtime import bootstrap, ptb_audio_problem

    bootstrap()
    problem = ptb_audio_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    from psychopy import core, sound

    from .audio import calibration_tone

    rate = 44100
    try:
        tone = calibration_tone(rms, seconds, rate=rate)
    except ValueError as exc:                    # would clip, or an absurd length
        print(str(exc), file=sys.stderr)
        return 2
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fh:
        wav = fh.name
    try:
        sf.write(wav, tone, rate)
        snd = sound.Sound(wav, stereo=True)       # as the session plays its clips
        snd.volume = max(0.0, min(1.0, volume))
        snd.play()
        core.wait(seconds + 0.2)
        snd.stop()
    finally:
        try:
            os.remove(wav)                        # ~5 MB per minute of tone used to leak
        except OSError:
            pass
    _psychopy_quit(0)


def _audition(volume: float) -> int:
    """Play clips on request for the Calibration window (a subprocess, no window).

    Reads one command per line on stdin -- ``play <path>``, ``stop``, ``quit``
    -- and answers on stdout with one JSON line per event: ``ready``,
    ``playing`` (with the clip's duration), ``finished``, ``stopped``,
    ``error``. It keeps ONE Sound for its whole life and swaps clips with
    ``setSound()``, as a session does (a second stream fails on exclusive
    ALSA), and plays it stereo at the session's *volume*: the experimenter
    hears a clip as a participant will. Closing its stdin also ends it.
    """
    import queue
    import threading

    from .runtime import bootstrap, ptb_audio_problem

    def say(**event) -> None:
        print(_json.dumps(event), flush=True)

    bootstrap()
    problem = ptb_audio_problem()
    if problem:
        say(status="error", message=problem)
        return 1
    from psychopy import sound

    commands: queue.Queue[str | None] = queue.Queue()

    def read_commands() -> None:
        for raw in sys.stdin.buffer:                     # bytes: a path may be any UTF-8
            commands.put(raw.decode("utf-8", "replace").rstrip("\r\n"))
        commands.put(None)                               # the window went away

    threading.Thread(target=read_commands, daemon=True).start()
    snd = None
    playing = ""
    say(status="ready")
    while True:
        try:
            line = commands.get(timeout=0.05)
        except queue.Empty:                              # meanwhile, notice the end of a clip
            if playing and snd is not None and snd.isFinished:
                say(status="finished", path=playing)
                playing = ""
            continue
        if line is None:
            break
        command, _, arg = line.partition(" ")
        if command == "play":
            try:
                if snd is None:
                    snd = sound.Sound(arg, stereo=True)  # opens the one stream
                else:
                    snd.stop()
                    snd.setSound(arg)
                snd.volume = max(0.0, min(1.0, volume))
                snd.play()
                playing = arg
                say(status="playing", path=arg, duration=float(snd.getDuration()))
            except Exception as exc:  # noqa: BLE001 -- reported to the window
                playing = ""
                say(status="error", message=f"{os.path.basename(arg)}: {exc}")
        elif command == "stop":
            if snd is not None:
                snd.stop()
            if playing:
                say(status="stopped", path=playing)
            playing = ""
        elif command == "quit":
            break
    if snd is not None:
        snd.stop()
    _psychopy_quit(0)


def _non_negative_int(text: str) -> int:
    """argparse type: a whole number, 0 or more (0 means "off")."""
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, not {value}")
    return value


def _av_offset_ms(text: str) -> float:
    """argparse type: an offset in ms, within one second either way."""
    value = float(text)
    if not -1000.0 <= value <= 1000.0:
        raise argparse.ArgumentTypeError(f"must be between -1000 and 1000 ms, not {value:g}")
    return value


def build_parser() -> argparse.ArgumentParser:
    """The ``emognition`` command line (also used by tests to check ``to_argv()``)."""
    from .config import DEFAULT_PARTICIPANT
    from .core.backgrounds import DEFAULT_EVERY_N, MAX_EVERY_N, MIN_EVERY_N

    parser = argparse.ArgumentParser(prog="emognition", description="Speech Emotion Recognition")
    parser.add_argument("--version", action="version", version=f"Emognition {__version__}")
    parser.add_argument("--selfcheck", action="store_true",
                        help="import/initialise everything and exit (headless build test)")
    parser.add_argument("--setup", action="store_true",
                        help="open the experimenter setup screen (config UI)")
    parser.add_argument("--calibrate", action="store_true",
                        help="open the Calibration window (naming, loudness, SPL tone)")
    parser.add_argument("--audition", action="store_true",
                        help="play clips on request, read from stdin, at --volume (used by "
                             "the Calibration window)")
    parser.add_argument("--play-tone", action="store_true",
                        help="play the SPL calibration tone and exit (used by the UI)")
    parser.add_argument("--tone-rms", type=float, default=0.05,
                        help="RMS amplitude of the calibration tone")
    parser.add_argument("--tone-seconds", type=float, default=60.0,
                        help="duration of the calibration tone (s)")
    parser.add_argument("--participant", default=DEFAULT_PARTICIPANT,
                        help=f"participant label, BIDS style (default: {DEFAULT_PARTICIPANT}; "
                             "the setup window fills in the next free one)")
    parser.add_argument("--experimenter", default="APPstaff",
                        help="experimenter name (default: APPstaff)")
    parser.add_argument("--stimulus-dir", "--audio-dir", dest="audio_dir", default=None,
                        metavar="FOLDER",
                        help="folder of stimuli: sound files, videos, or both paired by name "
                             "(default: the bundled sound clips; 'bundled:audiovisual' for the "
                             "bundled audiovisual samples; --audio-dir is the old name)")
    parser.add_argument("--modality", choices=["auto", "audio", "av", "video"], default="auto",
                        help="how stimuli are presented: auto (default: audiovisual when the "
                             "folder has videos, else audio only), audio (audio only), av "
                             "(audiovisual: sound and picture) or video (video only: the picture, "
                             "silent); stimuli that can't be presented that way are left out and "
                             "counted")
    parser.add_argument("--av-offset-ms", type=_av_offset_ms, default=0.0, metavar="MS",
                        help="start the sound MS ms after a video's first frame is sent, to "
                             "make up for a display's own lag if you measured it (default 0)")
    parser.add_argument("--emotions", default=None,
                        help="comma-separated emotions to test, by tag or name, e.g. hap,sad,ang "
                             "or happy,calm,surprised; 'all' for all eight (default: the "
                             "original five: hap,sca,neu,sad,ang)")
    parser.add_argument("--emotion-name", action="append", default=None, metavar="EMOTION=NAME",
                        help="call an emotion by your own word, e.g. scared=Fearful (repeat for "
                             "more): shown under the faces (English captions), in prompts and "
                             "in every report; codes and file names don't change")
    parser.add_argument("--layout", choices=["ring", "column"], default="ring",
                        help="the answer faces: ring (default: on a circle, the pointer put at "
                             "its centre when the answer opens, so every face is equally far) "
                             "or column (the original's column on the right)")
    parser.add_argument("--key", action="append", default=None, metavar="ACTION=KEY",
                        help="give an action its own key or shortcut, e.g. angry=ctrl+5, replay=f9, "
                             "next=f10 (repeat for more; ACTION is an emotion, replay or next). "
                             "It replaces the usual key: an emotion's number among the faces shown, "
                             "R, Space or Enter. P and Esc can't be given away")
    parser.add_argument("--key-numbers", action=argparse.BooleanOptionalAction, default=True,
                        help="show each face's answer key on it: a number beside a square face, "
                             "a badge on a round one (default: on; the keys work either way)")
    parser.add_argument("--caption", choices=["none", "english", "mandarin", "spanish"],
                        default="none", help="emoticon caption language (default: none)")
    parser.add_argument("--fullscreen", action="store_true",
                        help="run the experiment window full screen")
    parser.add_argument("--screen", type=int, default=0,
                        help="display index for the experiment window (default 0)")
    parser.add_argument("--no-shuffle", action="store_true",
                        help="present clips in folder order instead of shuffled")
    parser.add_argument("--allow-replays", action="store_true",
                        help="show a replay button (and 'r' key) to replay each clip")
    parser.add_argument("--max-replays", type=_non_negative_int, default=0, metavar="N",
                        help="with --allow-replays: at most N replays per trial "
                             "(default 0 = no limit)")
    parser.add_argument("--amp-visualizer", action="store_true",
                        help="show a green amplitude LED during playback")
    parser.add_argument("--volume", type=float, default=0.8,
                        help="playback volume 0.0-1.0 for the clips, and for --play-tone "
                             "(experimenter-set; default 0.8)")
    parser.add_argument("--save-dir", default=None,
                        help="folder for output reports (default: save_location/ next to "
                             "the app, or in the current folder when run from source)")
    parser.add_argument("--mode", choices=["test", "passive", "active"],
                        default="test",
                        help="session mode: test (default; no feedback), passive "
                             "(Familiarization: each clip, then its answer is shown) or "
                             "active (Practice: the participant answers and gets feedback)")
    parser.add_argument("--background", default="default", metavar="SPEC",
                        help="participant-window background: 'default' (calm gradient), "
                             "'none' (plain), 'slideshow' (all pictures), a picture file, "
                             "or a folder of pictures (slideshow)")
    parser.add_argument("--background-every", type=int, default=DEFAULT_EVERY_N, metavar="N",
                        help=f"slideshow: change picture every N trials "
                             f"({MIN_EVERY_N}-{MAX_EVERY_N}, default {DEFAULT_EVERY_N})")
    parser.add_argument("--background-shuffle", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="slideshow: shuffle the picture order (default: on)")
    parser.add_argument("--background-first", default=None, metavar="PICTURE",
                        help="slideshow: the picture to start with (the one chosen in the "
                             "setup window; default: the first in the order)")
    parser.add_argument("--seed", type=int, default=None,
                        help="random seed for the trial (and picture) order; recorded in "
                             "every report so a session can be reproduced (default: random)")
    parser.add_argument("--retry-until-correct", action="store_true",
                        help="practice (active): after a wrong answer, grey out that face and "
                             "ask again until the right one is chosen (only the first "
                             "answer is scored)")
    parser.add_argument("--max-run", type=_non_negative_int, default=0, metavar="N",
                        help="shuffle so that at most N clips of one emotion come in a row "
                             "(default 0 = no limit)")
    parser.add_argument("--next-button", action="store_true",
                        help="between trials, wait for a click on 'Ready for the next one?' "
                             "(the original's Extra button)")
    parser.add_argument("--stars-every", type=_non_negative_int, default=0, metavar="N",
                        help="a star every N trials, a row filling up under the progress bar "
                             "(never tied to correctness; default 0 = off)")
    parser.add_argument("--break-every", type=_non_negative_int, default=0, metavar="N",
                        help="a 'short break' screen every N trials (default 0 = off)")
    parser.add_argument("--resume", default=None, metavar="LOG",
                        help="continue an interrupted session from its .partial.jsonl "
                             "autosave log (same settings and trial order)")
    parser.add_argument("--no-begin", action="store_true",
                        help="start straight away, without the Begin screen (automation)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(raw)

    if args.selfcheck:
        return _selfcheck()
    if args.play_tone:
        return _play_tone(args.tone_rms, args.tone_seconds, args.volume)
    if args.audition:
        return _audition(args.volume)
    if args.calibrate:
        return _open_calibration_ui()
    # Bare launch (no args) or explicit --setup opens the experimenter screen;
    # an explicit run (e.g. --participant ...) goes straight to the experiment.
    if args.setup or not raw:
        return _open_config_ui()
    return _run_session(args)


if __name__ == "__main__":
    raise SystemExit(main())
