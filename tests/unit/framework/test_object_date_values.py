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
Unit tests for cmdb.framework.object_date_values - the one shape a date field's value is stored in
"""
from datetime import datetime, timezone
from typing import Any

import pytest

from cmdb.framework.object_date_values import store_date_value, stored_date
# -------------------------------------------------------------------------------------------------------------------- #

MIDNIGHT: datetime = datetime(2026, 11, 30)


@pytest.mark.parametrize('value, expected', [
    ('2026-11-30', MIDNIGHT),
    (' 2026-11-30 ', MIDNIGHT),
    ('30.11.2026', MIDNIGHT),
    ('2026-11-30T12:30:00', datetime(2026, 11, 30, 12, 30)),
    ('2026-11-30T12:30:00+00:00', datetime(2026, 11, 30, 12, 30, tzinfo=timezone.utc)),
    ({'$date': 1795996800000}, datetime(2026, 11, 30, tzinfo=timezone.utc)),
    (MIDNIGHT, MIDNIGHT),
], ids=['form-text', 'padded', 'german', 'iso', 'iso-aware', 'extended-json', 'datetime'])
def test_a_value_naming_a_date_is_stored_as_a_datetime(value: Any, expected: datetime) -> None:
    """Every shape a date travels in"""
    assert stored_date(value) == expected


@pytest.mark.parametrize('value', [None, '', '   ', 'not a date', 42, {'$date': True}, [1]],
                         ids=['none', 'empty', 'blank', 'text', 'number', 'boolean-wrapper', 'list'])
def test_anything_else_is_left_for_the_value_rules(value: Any) -> None:
    """Returned as it is"""
    assert stored_date(value) == value


def test_only_a_date_entry_with_a_value_is_converted() -> None:
    """A text entry keeps its text; an entry without a value gets none"""
    date_entry: dict[str, Any] = {'name': 'seen', 'type': 'date', 'value': '2026-11-30'}
    text_entry: dict[str, Any] = {'name': 'note', 'type': 'text', 'value': '2026-11-30'}
    bare: dict[str, Any] = {'name': 'seen', 'type': 'date'}

    for entry in (date_entry, text_entry, bare):
        store_date_value(entry)

    assert date_entry['value'] == MIDNIGHT
    assert text_entry['value'] == '2026-11-30'
    assert 'value' not in bare
