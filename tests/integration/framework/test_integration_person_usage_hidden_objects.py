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
Integration tests: the person-selector usage aggregation with a view filter, against MongoDB

A scratch collection holds Objects of one Type, some holding several persons. Given a view filter, the aggregation
lists the first visible holders and counts every holder and the visible ones - in one read, on the whole documents the
filter needs
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import (
    PERSON_SELECTOR_OBJECT_ID_LIMIT,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_person_selector_helper import (
    build_person_field_usage_pipeline,
)
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH: str = 'person-usage-hidden.objects'
TYPE_ID: int = 98521
OTHER_TYPE_ID: int = 98522
SELECTOR: str = 'owner'
MINE: int = 7
VISIBLE: dict[str, Any] = {'author_id': MINE}
# The caller's holders past the listed limit, so the list is cut and the rest counted
MINE_HOLDING: int = PERSON_SELECTOR_OBJECT_ID_LIMIT + 2
OTHERS_HOLDING: int = 3


def _object(public_id: int, author_id: int, value: Any, type_id: int = TYPE_ID) -> dict[str, Any]:
    """An object holding the selector value flat"""
    return {'public_id': public_id, 'type_id': type_id, 'author_id': author_id,
            'fields': [{'name': SELECTOR, 'type': 'person', 'value': value}], 'multi_data_sections': []}


@pytest.fixture(name='objects', autouse=True)
def fixture_objects(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The caller's holders, others' holders, a holder of one, another Type's holder; dropped after"""
    collection = database_manager.connector.client[database_name][SCRATCH]
    collection.drop()
    collection.insert_many(
        [_object(1000 + index, MINE, [1, 2]) for index in range(MINE_HOLDING)]
        + [_object(2000 + index, 1, [1, 2]) for index in range(OTHERS_HOLDING)]
        + [_object(3000, MINE, [1]), _object(4000, 1, [1, 2], OTHER_TYPE_ID)])

    yield collection

    collection.drop()


def _usage(objects: Any, visible: dict[str, Any] | None) -> dict[str, Any]:
    """The aggregation's one document"""
    return list(objects.aggregate(build_person_field_usage_pipeline(TYPE_ID, SELECTOR, visible)))[0]


def test_the_visible_holders_listed_and_every_holder_counted(objects: Any) -> None:
    """The first visible ones by id; the total over the Type, the visible count beside it"""
    usage: dict[str, Any] = _usage(objects, VISIBLE)

    listed: list[int] = [entry['public_id'] for entry in usage['several']]

    assert listed == list(range(1000, 1000 + PERSON_SELECTOR_OBJECT_ID_LIMIT))
    assert usage['several_count'] == [{'count': MINE_HOLDING + OTHERS_HOLDING}]
    assert usage['visible_several_count'] == [{'count': MINE_HOLDING}]


def test_without_a_filter_nothing_is_split(objects: Any) -> None:
    """Every holder listed in id order; no visible count"""
    usage: dict[str, Any] = _usage(objects, None)

    assert usage['several'][0] == {'public_id': 1000}
    assert usage['several_count'] == [{'count': MINE_HOLDING + OTHERS_HOLDING}]
    assert 'visible_several_count' not in usage


def test_a_filter_admitting_none_lists_none(objects: Any) -> None:
    """Every holder hidden - the empty facets answer no count"""
    usage: dict[str, Any] = _usage(objects, {'author_id': 999})

    assert (usage['several'], usage['visible_several_count']) == ([], [])
    assert usage['several_count'] == [{'count': MINE_HOLDING + OTHERS_HOLDING}]
