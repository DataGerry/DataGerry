# DATAGERRY - OpenSource Enterprise CMDB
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
Unit tests for cmdb.framework.search.searchable_values

The shape is the contract: one ``$elemMatch`` holding the value match and the kind filter on the same entry, and a
``$filter`` dropping icon entries before the list search converts the values to text. What they match against real
documents is the integration tier's question
"""
from cmdb.framework.search.searchable_values import (
    UNSEARCHED_KINDS,
    searchable_field_entries,
    searchable_value_condition,
)
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #

PATTERN: str = 'needle'
OPTIONS: str = 'ims'


def test_only_icons_are_unsearched() -> None:
    """The image's base64 letters would match by chance"""
    assert UNSEARCHED_KINDS == [FieldType.ICON.value]


def test_the_condition_matches_value_and_kind_on_one_entry() -> None:
    """An icon entry holding the term never makes the object a hit"""
    assert searchable_value_condition(PATTERN, OPTIONS) == {'fields': {'$elemMatch': {
        'value': {'$regex': PATTERN, '$options': OPTIONS},
        'type': {'$nin': [FieldType.ICON.value]},
    }}}


def test_the_entries_drop_icons_and_are_null_safe() -> None:
    """An object without fields yields an empty list"""
    expression = searchable_field_entries()['$filter']

    assert expression['input'] == {'$ifNull': ['$fields', []]}
    assert expression['cond'] == {'$not': [{'$in': ['$$entry.type', [FieldType.ICON.value]]}]}
