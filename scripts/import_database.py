#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Copy a downloaded database (RAVDESS, CREMA-D) into a folder of Emognition names.

The same importer as Calibration > Stimuli > Import database...: the download
(folders, or its zip files as downloaded) is never changed; the copy gets
Emognition's BIDS-style names, a stimulus manifest with every original name,
and the database's licence and citation.

    python scripts/import_database.py RAVDESS/                     # -> RAVDESS_emognition/
    python scripts/import_database.py Video_Speech_Actor_01.zip Audio_Speech_Actors_01-24.zip
    python scripts/import_database.py RAVDESS/ --voice both --original-five --to my_set --yes
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from emognition.naming.importer import (  # noqa: E402
    SET_ASIDE_DIR,
    ImportCancelled,
    ImportChoices,
    default_destination,
    identify,
    plan_import,
    run_import,
    scan_download,
    set_aside_in,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy a downloaded database into Emognition names")
    parser.add_argument("sources", nargs="+", help="the download: folders and/or zip files")
    parser.add_argument("--to", default=None, help="destination folder (default: <source>_emognition)")
    parser.add_argument("--voice", choices=("speech", "song", "both"), default="speech",
                        help="spoken clips, sung clips, or both (default: speech)")
    parser.add_argument("--original-five", action="store_true",
                        help="only the original five emotions: leave out calm, disgusted and surprised")
    parser.add_argument("--without-video", action="store_true",
                        help="also copy recordings that have no video")
    parser.add_argument("--yes", action="store_true", help="copy without asking")
    args = parser.parse_args(argv)

    try:
        download = scan_download(args.sources)
    except (OSError, ValueError) as exc:
        print(f"Cannot read the download: {exc}", file=sys.stderr)
        return 1
    db = identify(f.name for f in download.files)
    if db is None:
        print("These file names aren't from a database Emognition can import (RAVDESS, CREMA-D).",
              file=sys.stderr)
        return 1
    choices = ImportChoices(voice=args.voice, original_five_only=args.original_five,
                            with_video_only=not args.without_video)
    plan = plan_import(download, db, choices, args.to or default_destination(args.sources, db))
    print(f"{db.name}: {plan.found} recordings found.")
    print(plan.summary())
    print(f"Licence: {db.licence}")
    if not plan.recordings:
        print("Nothing to copy with these choices.")
        return 0
    if not args.yes:
        reply = input(f"\nCopy {len(plan.copies)} files to {plan.destination}? [y/N] ")
        if reply.strip().lower() not in ("y", "yes"):
            print("Nothing copied.")
            return 0
    try:
        written = run_import(plan, progress=lambda done, total: print(f"\r{done} / {total}", end="", flush=True))
    except (ValueError, ImportCancelled, OSError) as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 2
    print(f"\nCopied {len(written)} files to {plan.destination}")
    aside = set_aside_in(plan.destination)
    if aside:
        print(f"{len(aside)} separate sound file(s) didn't line up with their videos and were moved to "
              f"{SET_ASIDE_DIR}/ (those stimuli play the video's own sound; see README.md): "
              + ", ".join(aside))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
