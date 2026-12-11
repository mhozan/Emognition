#!/usr/bin/env python
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Write docs/stimulus-databases.md from the database records (emognition/core/databases.py).

The records are the one place the guide is written; the Calibration window's
help shows them too. Run this after editing them (a test fails until you do):

    python scripts/generate_database_docs.py
"""

from __future__ import annotations

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from emognition.core.databases import databases_markdown  # noqa: E402

DOC = os.path.join(REPO, "docs", "stimulus-databases.md")


def main() -> int:
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(databases_markdown())
    print(f"Wrote {DOC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
