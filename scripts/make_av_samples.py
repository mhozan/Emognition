#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Build ``assets/audiovisual/``, Emognition's bundled audiovisual samples, from RAVDESS.

Sixteen recordings from the RAVDESS download: actors 01 (male) and 02 (female) x
its eight emotions, statement 1 ("Kids are talking by the door"), normal
intensity, first take. Each is a video and its separate sound file,
under Emognition's names (the database importer chooses and names them, as it
would for any user):

* the **video** is re-encoded smaller (H.264, the original 1280x720): every
  frame and its time is kept, and its own sound track (AAC) is copied as is;
* the **.wav** is a byte-for-byte copy.

Each sample is checked against its source before anything is written --
the same frames at the same times, the same sound track sample for sample, the
.wav's bytes, and the sync rule a session applies -- and the numbers go into
``files.tsv``, beside each file's original RAVDESS name. ``README.md`` and
``dataset_description.json`` credit the database and give its licence
(CC BY-NC-SA 4.0) and citation.

Usage::

    python scripts/make_av_samples.py RAVDESS/            # the folder of downloaded zips
    python scripts/make_av_samples.py RAVDESS/ --to /tmp/samples

It needs Video_Speech_Actor_01.zip, Video_Speech_Actor_02.zip and
Audio_Speech_Actors_01-24.zip from https://zenodo.org/records/1188976.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import replace
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from emognition import __version__  # noqa: E402
from emognition.audio.sync import where_sound_starts  # noqa: E402
from emognition.core.databases import database  # noqa: E402
from emognition.core.emotions import Emotion  # noqa: E402
from emognition.naming.importer import (  # noqa: E402
    ImportChoices,
    Recording,
    dataset_description,
    identify,
    plan_import,
    run_import,
    scan_download,
)
from emognition.video import probe, read_audio  # noqa: E402
from emognition.video.ffmpeg import run  # noqa: E402

DEFAULT_DEST = os.path.join(os.path.dirname(HERE), "assets", "audiovisual")
ACTORS = ("01", "02")
# Constant quality, slow preset: about 380 kB a clip instead of 4.9 MB, with no
# visible loss at the size a session shows it.
VIDEO_CODEC = ["-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p"]
_TIME_TOLERANCE_S = 1e-6


def wanted(rec: Recording) -> bool:
    """Actors 01 and 02, statement 1, normal intensity, first take, spoken, each of the eight emotions."""
    parts = dict(rec.entities)
    return (rec.emotion is not None and not rec.sung and rec.video is not None and rec.sound is not None
            and parts.get("speaker") in ACTORS and parts.get("intensity") == "normal"
            and parts.get("sentence") == "1" and parts.get("take") == "1")


def reencode(source: str, target: str) -> None:
    """The video smaller: every frame at its own time (no frame rate imposed), its sound copied."""
    result = run(["-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", source,
                  "-map", "0:v:0", "-map", "0:a:0", *VIDEO_CODEC, "-fps_mode", "passthrough",
                  "-c:a", "copy", "-map_metadata", "-1", "-movflags", "+faststart", target], timeout=600)
    if result.returncode != 0:
        raise SystemExit(f"ffmpeg could not re-encode {os.path.basename(source)}: "
                         f"{result.stderr.decode('utf-8', 'replace').strip()}")


def sha256(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def verify(original_video: str, video: str, original_wav: str, wav: str) -> dict:
    """Check one sample against its source; return the numbers for files.tsv (SystemExit if off)."""
    before, after = probe(original_video), probe(video)
    name = os.path.basename(video)
    if (after.width, after.height) != (before.width, before.height):
        raise SystemExit(f"{name}: {after.width}x{after.height}, the original {before.width}x{before.height}")
    if after.n_frames != before.n_frames or max(
            abs(a - b) for a, b in zip(after.frame_times, before.frame_times)) > _TIME_TOLERANCE_S:
        raise SystemExit(f"{name}: the frames or their times differ from the original")
    own_before, _rate = read_audio(original_video)
    own_after, _rate = read_audio(video)
    if not np.array_equal(own_before, own_after):
        raise SystemExit(f"{name}: its own sound track differs from the original's")
    if sha256(wav) != sha256(original_wav):
        raise SystemExit(f"{os.path.basename(wav)}: not a byte-for-byte copy")
    sound_s = sf.info(wav).duration
    placement = where_sound_starts(sound_s, after.duration, sound_name=os.path.basename(wav), video_name=name)
    if not placement.ok:
        raise SystemExit(placement.problem)
    return {"frames": after.n_frames, "fps": f"{after.fps:.3f}", "width": after.width, "height": after.height,
            "video_s": f"{after.duration:.4f}", "sound_s": f"{sound_s:.4f}",
            "video_bytes": os.path.getsize(video), "original_video_bytes": os.path.getsize(original_video)}


def readme(rows: list[dict]) -> str:
    db, landmarks = database("ravdess"), database("ravdess-landmarks")
    total = sum(int(r["video_bytes"]) for r in rows) / 1e6
    original = sum(int(r["original_video_bytes"]) for r in rows) / 1e6
    return "\n".join([
        "# RAVDESS samples (audiovisual)",
        "",
        f"Sixteen audiovisual recordings from **{db.full_name} ({db.name})** by {' and '.join(db.authors)}, "
        f"{db.url} (DOI [{db.doi}]({db.doi_url})), bundled with Emognition as a sample set.",
        "",
        "**Licence:** [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International "
        "(CC BY-NC-SA 4.0)](https://creativecommons.org/licenses/by-nc-sa/4.0/). These files are not "
        "covered by Emognition's licence (AGPL-3.0-or-later): use them for non-commercial purposes "
        "only, credit the authors, and share any adaptation under the same licence. Commercial "
        "licences are available from the authors.",
        "",
        "**What is here:** actors 01 (male) and 02 (female) speaking statement 1 (\"Kids are talking "
        "by the door\") with RAVDESS's eight emotions (its *fearful* is Emognition's *scared*, "
        "its *disgust* *disgusted*), at normal intensity, first take. Each recording is a video (`.mp4`) and its "
        "sound (`.wav`) under Emognition's BIDS-style names; `files.tsv` gives each file's "
        "original RAVDESS name and the numbers of the checks made when it was built.",
        "",
        "**What was changed:**",
        "",
        f"- The videos were re-encoded to make them smaller ({original:.0f} MB -> {total:.1f} MB): "
        "H.264 at the original 1280x720, every frame kept at its original time, the video's own "
        "sound track (AAC) copied unchanged.",
        "- The `.wav` files are byte-for-byte copies.",
        "- The files were renamed.",
        "",
        f"The whole database is at {db.url}. To use more of it, download it and bring it in with "
        "Emognition's *Calibration > Stimuli > Import database...*.",
        "",
        f"**Cite:** {db.citation}",
        "",
        f"Facial landmark tracking for every RAVDESS recording (OpenFace) is published separately: "
        f"{landmarks.citation.split(' -- ')[0]}",
        "",
        f"Made by `scripts/make_av_samples.py` with Emognition {__version__} on {date.today().isoformat()}.",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("sources", nargs="+", help="the RAVDESS download: its folder and/or zip files")
    parser.add_argument("--to", default=DEFAULT_DEST, help=f"destination (default: {DEFAULT_DEST})")
    args = parser.parse_args(argv)

    download = scan_download(args.sources)
    if identify([f.name for f in download.files]) != database("ravdess"):
        raise SystemExit("These aren't RAVDESS files.")
    with tempfile.TemporaryDirectory(prefix="ravdess-") as work:
        plan = plan_import(download, database("ravdess"), ImportChoices(), work)
        plan = replace(plan, recordings=tuple(r for r in plan.recordings if wanted(r)))
        if len(plan.recordings) != len(ACTORS) * len(Emotion):
            raise SystemExit(f"Found {len(plan.recordings)} of the 16 recordings: are both actors' "
                             "video zips and the audio zip there?")
        run_import(plan)                                       # copied unchanged, under the new names
        os.makedirs(args.to, exist_ok=True)
        rows = []
        for rec in plan.recordings:
            video_name, wav_name = rec.new_name(rec.video), rec.new_name(rec.sound)
            original_video, original_wav = os.path.join(work, video_name), os.path.join(work, wav_name)
            video, wav = os.path.join(args.to, video_name), os.path.join(args.to, wav_name)
            reencode(original_video, video)
            shutil.copyfile(original_wav, wav)
            rows.append({"file": video_name, "sound_file": wav_name, "source_video": rec.video.name,
                         "source_file": rec.sound.name, **verify(original_video, video, original_wav, wav)})
            print(f"{video_name}: {rows[-1]['frames']} frames, {rows[-1]['video_bytes'] / 1e3:.0f} kB")
    with open(os.path.join(args.to, "README.md"), "w", encoding="utf-8") as fh:
        fh.write(readme(rows))
    description = dataset_description(database("ravdess"))
    description["Name"] = "RAVDESS samples for Emognition"
    description["GeneratedBy"][0]["Description"] = (
        "Sixteen RAVDESS recordings, renamed: videos re-encoded (H.264, every frame and frame time kept, "
        "own sound copied), .wav files copied unchanged. See README.md.")
    with open(os.path.join(args.to, "dataset_description.json"), "w", encoding="utf-8") as fh:
        json.dump(description, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(args.to, "files.tsv"), "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    total = sum(os.path.getsize(os.path.join(args.to, n)) for n in os.listdir(args.to))
    print(f"Wrote {len(rows)} samples to {args.to} ({total / 1e6:.1f} MB), each checked against its source.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
