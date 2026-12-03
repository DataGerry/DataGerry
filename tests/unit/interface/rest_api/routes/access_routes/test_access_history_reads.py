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
Unit tests for access_history_reads.parse_document_id - the ``?document_id=`` of the history list and export

A public_id is matched as a number, a text id as text; a value that only looks numeric to Python (a non-ASCII digit),
a number MongoDB cannot hold and a huge digit string are matched as text - never a 500
"""
import pytest

from cmdb.interface.rest_api.routes.access_routes.access_history_reads import MAX_DOCUMENT_ID, parse_document_id
# -------------------------------------------------------------------------------------------------------------------- #

FIELD_DOCUMENT_ID: str = 'type:5:host'
HUGE_DIGITS: str = '9' * 5000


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
