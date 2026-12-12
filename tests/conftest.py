# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""Shared test set-up."""

import pytest

from emognition.core.emotions import set_emotion_names


@pytest.fixture(autouse=True)
def _built_in_emotion_names():
    """The experimenter's names for emotions are process-wide: one test's never reach the next."""
    yield
    set_emotion_names(None)
