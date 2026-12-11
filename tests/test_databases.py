# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2014-2026 Mohsen Hozan
#
# This file is part of Emognition. It is free software: you can redistribute
# it and/or modify it under the terms of the GNU Affero General Public License
# as published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version. See the LICENSE file.

"""The database guide: honest records, one source for the help and the docs."""

from __future__ import annotations

import html
import os
from datetime import date

from emognition.core.databases import DATABASES, DISCLAIMER, database, databases_markdown

DOC = os.path.join(os.path.dirname(__file__), os.pardir, "docs", "stimulus-databases.md")


def test_every_record_says_where_its_terms_are_and_when_they_were_checked():
    keys = [db.key for db in DATABASES]
    assert len(keys) == len(set(keys))
    for db in DATABASES:
        assert db.url.startswith("https://"), db.key
        assert db.licence and db.access and db.media, db.key
        checked = date.fromisoformat(db.verified)
        assert checked <= date.today(), db.key
        if db.imports:                      # its licence and citation travel with every import
            assert db.citation and db.spdx and db.authors and db.download, db.key


def test_the_docs_page_is_generated_from_the_records():
    with open(DOC, encoding="utf-8") as fh:
        assert fh.read() == databases_markdown(), "run scripts/generate_database_docs.py"


def test_the_help_lists_every_database_with_a_working_link():
    import pytest

    pytest.importorskip("PyQt6.QtWidgets")
    from emognition.ui.calibration_help import databases_help, stimuli_help

    text = databases_help()
    assert "Where to find stimuli" in stimuli_help() and DISCLAIMER.split(".")[0] in text
    for db in DATABASES:
        assert f'href="{html.escape(db.url)}"' in text and html.escape(db.name) in text


def test_a_record_is_found_by_its_key():
    assert database("ravdess").name == "RAVDESS" and database("ravdess").doi_url.endswith("1188976")
