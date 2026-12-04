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
Integration tests for LocationsManager.get_located_object_ids against a real MongoDB

Answers exactly the given objects that carry a node in the location tree - one read, nothing for an empty selection;
the root's object sentinel is never asked for, since a scope names objects from 1
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import LocationsManager
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.location_model.location_constants import RootLocationDefault
# -------------------------------------------------------------------------------------------------------------------- #

FIRST_NODE_ID: int = 97101
SITE_OBJECT_ID: int = 97111
ROOM_OBJECT_ID: int = 97112
PLAIN_OBJECT_ID: int = 97113


def _node(public_id: int, object_id: int, parent: int) -> dict[str, Any]:
    """A location node of an object"""
    return {'public_id': public_id, 'name': f'located-{object_id}', 'parent': parent, 'object_id': object_id,
            'type_id': 1, 'type_label': 'T', 'type_icon': 'fa-cube', 'type_selectable': True}


@pytest.fixture(name='locations')
def fixture_locations(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[LocationsManager]:
    """A site and a room below it; both removed after"""
    collection = database_manager.connector.client[database_name][CmdbLocation.COLLECTION]
    collection.insert_many([_node(FIRST_NODE_ID, SITE_OBJECT_ID, RootLocationDefault.PUBLIC_ID),
                            _node(FIRST_NODE_ID + 1, ROOM_OBJECT_ID, FIRST_NODE_ID)])

    yield LocationsManager(database_manager, database_name)

    collection.delete_many({'public_id': {'$in': [FIRST_NODE_ID, FIRST_NODE_ID + 1]}})


def test_only_the_located_objects_are_answered(locations: LocationsManager) -> None:
    """A plain object and an unknown id are left out"""
    assert locations.get_located_object_ids([SITE_OBJECT_ID, ROOM_OBJECT_ID, PLAIN_OBJECT_ID]) == \
        {SITE_OBJECT_ID, ROOM_OBJECT_ID}


def test_none_located(locations: LocationsManager) -> None:
    """No match is an empty set"""
    assert locations.get_located_object_ids([PLAIN_OBJECT_ID]) == set()


def test_an_empty_selection_reads_nothing(locations: LocationsManager, monkeypatch: pytest.MonkeyPatch) -> None:
    """No query"""
    def _no_read(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError('read for an empty selection')

    monkeypatch.setattr(locations, 'find', _no_read)

    assert locations.get_located_object_ids([]) == set()
