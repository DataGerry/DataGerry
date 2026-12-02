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
Which field values a search term is matched against: every one but an icon's

An icon's value is a PNG as base64 text - a term would match its letters by chance, so every search leaves icon entries
out: the global search and its quick count (``searchable_value_condition``) and the list search
(``searchable_field_entries``). An entry is an icon's by its ``type``, which every write stamps from the Type
"""
from typing import Any

from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectFieldKey, CmdbObjectKey
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['UNSEARCHED_KINDS', 'searchable_field_entries', 'searchable_value_condition']

# The field kinds whose values no search term is matched against
UNSEARCHED_KINDS: list[str] = [FieldType.ICON.value]


def searchable_value_condition(pattern: str, options: str) -> dict[str, Any]:
    """
    The query condition "one of the object's searchable field values matches the pattern"

    Args:
        pattern (str): The regular expression, ready to run
        options (str): The MongoDB regex options

    Returns:
        dict[str, Any]: One ``$elemMatch`` on the ``fields`` entries: the value matches, the kind is no icon
    """
    return {CmdbObjectKey.FIELDS.value: {'$elemMatch': {
        CmdbObjectFieldKey.VALUE.value: {'$regex': pattern, '$options': options},
        CmdbObjectFieldKey.TYPE.value: {'$nin': UNSEARCHED_KINDS},
    }}}


def searchable_field_entries() -> dict[str, Any]:
    """
    The aggregation expression yielding an object's ``fields`` entries a term is matched against - every one but an
    icon's; an object without fields yields an empty list

    Returns:
        dict[str, Any]: A ``$filter`` expression over the entries
    """
    return {'$filter': {
        'input': {'$ifNull': [f'${CmdbObjectKey.FIELDS.value}', []]},
        'as': 'entry',
        'cond': {'$not': [{'$in': [f'$$entry.{CmdbObjectFieldKey.TYPE.value}', UNSEARCHED_KINDS]}]},
    }}
