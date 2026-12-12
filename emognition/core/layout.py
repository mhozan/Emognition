# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""How the answer faces are arranged on the participant's screen.

* ``ring`` -- the faces, as round buttons, on a circle at the right of the
  screen, the pointer put at its centre when the answer opens: every face is the
  same distance away. A reaction time taken with the mouse includes the time to
  reach the face, so in a line the middle faces are quicker to reach than the
  end ones; on a circle none is favoured.
* ``column`` -- the original's arrangement: a column of square faces on the
  right, the pointer wherever the participant left it. Kept for sessions that
  must look as earlier ones did, and for answering with the number keys, where
  travel doesn't arise.
"""

from __future__ import annotations

from enum import Enum


class AnswerLayout(str, Enum):
    """Where the faces go (see the module docstring)."""

    RING = "ring"
    COLUMN = "column"

    @property
    def label(self) -> str:
        return {"ring": "Circle", "column": "Column"}[self.value]


# What a session log written before there was a choice used.
LEGACY_LAYOUT = AnswerLayout.COLUMN
