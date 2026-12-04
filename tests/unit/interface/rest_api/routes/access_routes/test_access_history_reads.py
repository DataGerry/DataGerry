# DataGerry - OpenSource Enterprise CMDB
# Copyright (C) 2026 becon GmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Unit tests for access_history_reads - the ``?document_id=`` and ``?search=`` of the history list and export

A public_id is matched as a number, a text id as text; a value that only looks numeric to Python (a non-ASCII digit),
a number MongoDB cannot hold and a huge digit string are matched as text - never a 500. ``?search=`` gives the export
the list's own search stages, run after the filter and before the sort; no term adds none
"""
from typing import Any
from unittest.mock import MagicMock

import pytest
from flask import Flask

from cmdb.framework.search.list_search import build_list_search_stages
from cmdb.interface.rest_api.routes.access_routes import access_history_reads
from cmdb.interface.rest_api.routes.access_routes.access_history_reads import (
    MAX_DOCUMENT_ID,
    export_entries,
    history_search_stages,
    parse_document_id,
)
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import HISTORY_SEARCHABLE_FIELDS
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

FIELD_DOCUMENT_ID: str = 'type:5:host'
HUGE_DIGITS: str = '9' * 5000
SEARCH_TERM: str = 'quarterly'
CONDITION: dict[str, Any] = {'kind': 'scope_role'}


@pytest.mark.parametrize('raw, expected', [
    ('42', 42), ('0', 0), (str(MAX_DOCUMENT_ID), MAX_DOCUMENT_ID),
], ids=['public-id', 'zero', 'largest-long'])
def test_a_storable_number_is_matched_as_a_number(raw: str, expected: int) -> None:
    """ASCII digits within a signed 64-bit long"""
    assert parse_document_id(raw) == expected


@pytest.mark.parametrize('raw', [
    FIELD_DOCUMENT_ID, '²', '١٢', str(MAX_DOCUMENT_ID + 1), HUGE_DIGITS, '-1', ' 42', '',
], ids=['text-id', 'superscript', 'arabic-indic', 'beyond-long', 'huge', 'negative', 'padded', 'empty'])
def test_anything_else_is_matched_as_text(raw: str) -> None:
    """Kept as sent - no conversion error, no number MongoDB cannot encode"""
    assert parse_document_id(raw) == raw


@pytest.mark.parametrize('query, expected', [
    ({'search': SEARCH_TERM}, build_list_search_stages(SEARCH_TERM, HISTORY_SEARCHABLE_FIELDS)),
    ({'search': '  '}, []),
    ({}, []),
], ids=['term', 'blank', 'none'])
def test_the_search_stages_are_the_list_s(query: dict[str, str], expected: list[dict[str, Any]]) -> None:
    """The very stages the list runs over the history's searchable columns"""
    with Flask(__name__).test_request_context(query_string=query):
        assert history_search_stages() == expected


@pytest.mark.parametrize('search_stages', [None, [{'$match': {'comment': SEARCH_TERM}}]], ids=['no-search', 'search'])
def test_the_export_runs_the_search_after_the_filter(monkeypatch: pytest.MonkeyPatch,
                                                     search_stages: list[dict[str, Any]] | None) -> None:
    """Filter, search, then the newest-first sort and the cap"""
    history = MagicMock()
    history.aggregate_within_time_limit.return_value = []
    monkeypatch.setattr(access_history_reads.ManagerProvider, 'get_manager', lambda *_args: history)

    export_entries(CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[1]), CONDITION, search_stages)

    pipeline: list[dict[str, Any]] = history.aggregate_within_time_limit.call_args.args[0]
    assert pipeline[0] == {'$match': CONDITION}
    assert pipeline[1:1 + len(search_stages or [])] == (search_stages or [])
    assert '$sort' in pipeline[1 + len(search_stages or [])]
