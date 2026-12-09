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
Unit tests for cmdb.framework.access_engine.object_field_changes

Only changed fields count: equal values and two empty ones (None, '', []) are no change, 0 and False are values; a
field added or removed with a value is changed, with an empty value it is not; a multi-data-section field changes with
any row's value - a row added or removed with a value too; unreadable entries are passed over
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from cmdb.database.json_codec import default, object_hook
from cmdb.framework.access_engine import TOP_LEVEL, changed_field_names, field_values, filled_values, same_value
# -------------------------------------------------------------------------------------------------------------------- #

SECTION: str = 'ports'
ROW: int = 1
OTHER_ROW: int = 2
STORED_AT: datetime = datetime(2026, 11, 30, 12, 0)


def _field(name: str, value: Any) -> dict[str, Any]:
    """A stored field entry"""
    return {'name': name, 'value': value, 'type': 'text'}


def _object(fields: list[dict[str, Any]] | None = None, rows: dict[int, list[dict[str, Any]]] | None = None
            ) -> dict[str, Any]:
    """An object with top-level fields and one multi-data-section's rows"""
    sections: list[dict[str, Any]] = []

    if rows is not None:
        sections.append({'section_id': SECTION, 'highest_id': max(rows, default=0),
                         'values': [{'multi_data_id': row_id, 'data': data} for row_id, data in rows.items()]})

    return {'public_id': 1, 'type_id': 11, 'fields': fields or [], 'multi_data_sections': sections}


class TestFieldValues:
    """field_values"""

    def test_no_object_has_no_value(self) -> None:
        """Before a create"""
        assert not field_values(None)

    def test_top_level_and_row_values_by_place(self) -> None:
        """Each value under where it sits"""
        state: dict[str, Any] = _object([_field('hostname', 'srv-1')], {ROW: [_field('port', 'eth0')]})

        assert field_values(state) == {'hostname': {TOP_LEVEL: 'srv-1'}, 'port': {(SECTION, ROW): 'eth0'}}

    def test_unreadable_entries_are_passed_over(self) -> None:
        """No name, a non-dict entry, a fields value that is no list"""
        assert not field_values({'fields': [{'value': 'x'}, 'hostname', {'name': 7, 'value': 1}]})
        assert not field_values({'fields': {'hostname': 'x'}})

    def test_the_first_entry_of_a_name_counts(self) -> None:
        """A repeated name in one place"""
        assert field_values(_object([_field('hostname', 'a'), _field('hostname', 'b')])) == {
            'hostname': {TOP_LEVEL: 'a'}}


class TestSameValue:
    """same_value"""

    @pytest.mark.parametrize('old, new', [('a', 'a'), (None, ''), ('', []), ([], None), ([1, 2], [1, 2])],
                             ids=['equal', 'none-empty', 'empty-list', 'list-none', 'lists'])
    def test_the_same(self, old: Any, new: Any) -> None:
        """Equal, or both empty"""
        assert same_value(old, new)

    @pytest.mark.parametrize('old, new', [('a', 'b'), (0, None), (False, ''), ([1], [])],
                             ids=['strings', 'zero', 'false', 'list'])
    def test_different(self, old: Any, new: Any) -> None:
        """0 and False are values"""
        assert not same_value(old, new)


class TestDatetimesAreInstants:
    """A stored datetime comes back naive (UTC); the same value sent as ``{"$date": ...}`` arrives aware"""

    @pytest.mark.parametrize('sent', [STORED_AT.replace(tzinfo=timezone.utc),
                                      datetime(2026, 11, 30, 13, 0, tzinfo=timezone(timedelta(hours=1))),
                                      STORED_AT],
                             ids=['aware-utc', 'other-offset', 'naive'])
    def test_the_same_instant_is_the_same_value(self, sent: datetime) -> None:
        """However it is spelled"""
        assert same_value(STORED_AT, sent)

    @pytest.mark.parametrize('sent', [STORED_AT + timedelta(seconds=1), '2026-11-30', STORED_AT.date()],
                             ids=['another-instant', 'a-date-string', 'a-date'])
    def test_anything_else_differs(self, sent: Any) -> None:
        """A string or a date would replace the stored datetime - a change"""
        assert not same_value(STORED_AT, sent)

    def test_a_round_tripped_date_field_is_unchanged(self) -> None:
        """A GET -> PUT of the object changes no field: the case that refused every save of a classed date field"""
        sent = json.loads(json.dumps(_object([_field('seen', STORED_AT)]), default=default), object_hook=object_hook)

        assert not changed_field_names(_object([_field('seen', STORED_AT)]), sent)

    def test_a_date_inside_a_multi_data_row_too(self) -> None:
        """Every place is compared the same way"""
        sent = _object(rows={ROW: [_field('seen', STORED_AT.replace(tzinfo=timezone.utc))]})

        assert not changed_field_names(_object(rows={ROW: [_field('seen', STORED_AT)]}), sent)


class TestChangedFieldNames:
    """changed_field_names"""

    def test_an_unchanged_object_changes_nothing(self) -> None:
        """A form sending everything back"""
        state: dict[str, Any] = _object([_field('hostname', 'srv-1')], {ROW: [_field('port', 'eth0')]})

        assert not changed_field_names(state, dict(state))

    def test_a_changed_value(self) -> None:
        """Only that field"""
        before: dict[str, Any] = _object([_field('hostname', 'srv-1'), _field('ip', '10.0.0.1')])
        after: dict[str, Any] = _object([_field('hostname', 'srv-2'), _field('ip', '10.0.0.1')])

        assert changed_field_names(before, after) == ['hostname']

    def test_a_field_added_or_removed(self) -> None:
        """With a value it changes, with an empty value it does not"""
        before: dict[str, Any] = _object([_field('gone', 'x'), _field('gone_empty', '')])
        after: dict[str, Any] = _object([_field('new', 'y'), _field('new_empty', None)])

        assert changed_field_names(before, after) == ['gone', 'new']

    def test_a_create_changes_every_field_with_a_value(self) -> None:
        """No stored object; ascending"""
        after: dict[str, Any] = _object([_field('zone', 'a'), _field('empty', ''), _field('asset', 0)])

        assert changed_field_names(None, after) == ['asset', 'zone']

    def test_a_row_value_changed(self) -> None:
        """The section field, not the top-level one of the same state"""
        before: dict[str, Any] = _object([_field('hostname', 'srv')], {ROW: [_field('port', 'eth0')]})
        after: dict[str, Any] = _object([_field('hostname', 'srv')], {ROW: [_field('port', 'eth1')]})

        assert changed_field_names(before, after) == ['port']

    def test_a_row_added_or_removed_with_a_value(self) -> None:
        """Both directions"""
        one_row: dict[str, Any] = _object(rows={ROW: [_field('port', 'eth0')]})
        two_rows: dict[str, Any] = _object(rows={ROW: [_field('port', 'eth0')], OTHER_ROW: [_field('port', 'eth1')]})

        assert changed_field_names(one_row, two_rows) == ['port']
        assert changed_field_names(two_rows, one_row) == ['port']

    def test_an_empty_row_added_changes_nothing(self) -> None:
        """Nothing written"""
        one_row: dict[str, Any] = _object(rows={ROW: [_field('port', 'eth0')]})
        empty_added: dict[str, Any] = _object(rows={ROW: [_field('port', 'eth0')], OTHER_ROW: [_field('port', '')]})

        assert not changed_field_names(one_row, empty_added)

    def test_a_delete_changes_every_field_with_a_value(self) -> None:
        """No state after"""
        assert changed_field_names(_object([_field('hostname', 'srv')]), None) == ['hostname']


class TestFilledValues:
    """The changed fields an edit only fills: every differing place was empty before"""

    def test_a_top_level_field_filled(self) -> None:
        """Empty before - the new value named"""
        assert filled_values(_object([_field('a', None)]), _object([_field('a', 'x')]), ['a']) == {'a': ['x']}

    def test_a_missing_entry_filled(self) -> None:
        """No entry at all before"""
        assert filled_values(_object(), _object([_field('a', 'x')]), ['a']) == {'a': ['x']}

    def test_a_row_field_filled(self) -> None:
        """The table row lacked the field"""
        before = _object(rows={ROW: [_field('p', '1')]})
        after = _object(rows={ROW: [_field('p', '1'), _field('k', 'x')]})

        assert filled_values(before, after, ['k']) == {'k': ['x']}

    def test_every_differing_place_counts(self) -> None:
        """Two rows filled - both values named"""
        before = _object(rows={ROW: [], OTHER_ROW: []})
        after = _object(rows={ROW: [_field('k', 'x')], OTHER_ROW: [_field('k', 'y')]})

        assert sorted(filled_values(before, after, ['k'])['k']) == ['x', 'y']

    def test_a_stored_value_changed_is_no_fill(self) -> None:
        """Not empty before"""
        assert not filled_values(_object([_field('a', 'old')]), _object([_field('a', 'x')]), ['a'])

    def test_one_place_with_a_stored_value_is_no_fill(self) -> None:
        """One row filled, another changed"""
        before = _object(rows={ROW: [], OTHER_ROW: [_field('k', 'old')]})
        after = _object(rows={ROW: [_field('k', 'x')], OTHER_ROW: [_field('k', 'y')]})

        assert not filled_values(before, after, ['k'])

    def test_a_value_emptied_is_no_fill(self) -> None:
        """Cleared, not filled"""
        assert not filled_values(_object([_field('a', 'x')]), _object([_field('a', None)]), ['a'])

    def test_only_the_named_fields(self) -> None:
        """Another filled field is not asked about"""
        assert not filled_values(_object(), _object([_field('a', 'x')]), ['b'])
