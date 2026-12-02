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
Integration tests for finding an object by its location's name, run against a real MongoDB

Seeds root -> BUILDING (a Type only the admin group may read) -> ROOM, and root -> BESIDE, each node standing for an
object, plus a client placed in ROOM and one placed in BESIDE. The location nodes are collected by the real location
search with the reader's real view, and the stages are run by the real ObjectsManager. What is pinned: a node is found
by its own name only (not by an ancestor's), and a node the reader may not see - hidden itself or below a hidden node -
finds nothing
"""
from datetime import datetime, timezone
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import LocationsManager, ObjectsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import ScopeOperation
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID, USER_GROUP_ID
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.location_model.location_constants import RootLocationDefault
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_list_search import (
    build_object_list_search_stages,
    matching_location_ids,
)
from tests.utils.ipam_doc_builders import make_type_doc
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

# Every test here reaches the database through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

ROOT: int = RootLocationDefault.PUBLIC_ID
OPEN_TYPE_ID: int = 56901
HIDDEN_TYPE_ID: int = 56902

BUILDING_ID: int = 56911
ROOM_ID: int = 56912
BESIDE_ID: int = 56913
ROOM_CLIENT_ID: int = 56914
BESIDE_CLIENT_ID: int = 56915
OBJECT_IDS: list[int] = [BUILDING_ID, ROOM_ID, BESIDE_ID, ROOM_CLIENT_ID, BESIDE_CLIENT_ID]

BUILDING_NODE: int = 56921
ROOM_NODE: int = 56922
BESIDE_NODE: int = 56923
NODE_IDS: list[int] = [BUILDING_NODE, ROOM_NODE, BESIDE_NODE]

SHARED_TERM: str = 'locsearch'
BUILDING_NAME: str = f'{SHARED_TERM} Building North'
ROOM_NAME: str = f'{SHARED_TERM} Room 7'
BESIDE_NAME: str = f'{SHARED_TERM} Shed'


def _object(public_id: int, type_id: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A stored CmdbObject document."""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'fields': rows}


def _named(public_id: int, type_id: int, name: str) -> dict[str, Any]:
    """An object holding only a name."""
    return _object(public_id, type_id, [{'name': 'dg-name', 'value': name, 'type': 'text'}])


def _client(public_id: int, node: int) -> dict[str, Any]:
    """A client placed in the node."""
    return _object(public_id, OPEN_TYPE_ID, [{'name': 'dg-name', 'value': f'client-{public_id}', 'type': 'text'},
                                             {'name': 'dg_location', 'value': node, 'type': 'location'}])


def _node(public_id: int, name: str, parent: int, object_id: int, type_id: int) -> dict[str, Any]:
    """A stored location node."""
    return {'public_id': public_id, 'name': name, 'parent': parent, 'object_id': object_id, 'type_id': type_id,
            'type_label': 'T', 'type_icon': 'fas fa-cube', 'type_selectable': True}


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str):
    """The types (the hidden one restricted to the admin group), the objects and the nodes; removed after"""
    database = database_manager.connector.client[database_name]

    def _purge() -> None:
        database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [OPEN_TYPE_ID, HIDDEN_TYPE_ID]}})
        database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
        database[CmdbLocation.COLLECTION].delete_many({'public_id': {'$in': NODE_IDS}})

    _purge()
    database[CmdbType.COLLECTION].insert_many([make_type_doc(OPEN_TYPE_ID, 'location-search-open'),
                                               make_type_doc(HIDDEN_TYPE_ID, 'location-search-hidden')])
    database[CmdbObject.COLLECTION].insert_many([
        _named(BUILDING_ID, HIDDEN_TYPE_ID, BUILDING_NAME), _named(ROOM_ID, OPEN_TYPE_ID, ROOM_NAME),
        _named(BESIDE_ID, OPEN_TYPE_ID, BESIDE_NAME),
        _client(ROOM_CLIENT_ID, ROOM_NODE), _client(BESIDE_CLIENT_ID, BESIDE_NODE),
    ])
    database[CmdbLocation.COLLECTION].insert_many([
        _node(BUILDING_NODE, BUILDING_NAME, ROOT, BUILDING_ID, HIDDEN_TYPE_ID),
        _node(ROOM_NODE, ROOM_NAME, BUILDING_NODE, ROOM_ID, OPEN_TYPE_ID),
        _node(BESIDE_NODE, BESIDE_NAME, ROOT, BESIDE_ID, OPEN_TYPE_ID),
    ])
    access: SeededAccess = seed_type_access(database, ADMIN_GROUP_ID, [HIDDEN_TYPE_ID], [ScopeOperation.VIEW])

    yield

    remove_type_access(database, access)
    _purge()


def _user(group_id: int) -> CmdbUser:
    """A request user of the given group."""
    return CmdbUser(public_id=1, user_name='location-search', active=True, group_ids=[group_id])


def _locations(term: str, user: CmdbUser) -> set[int]:
    """The seeded nodes the term finds for the user."""
    manager: LocationsManager = ManagerProvider.get_manager(ManagerType.LOCATIONS, user)

    return set(matching_location_ids(term, manager, user)) & set(NODE_IDS)


def _clients(term: str, user: CmdbUser) -> list[int]:
    """The seeded clients the listing search finds for the user, in public_id order."""
    objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, user)
    stages: list[dict[str, Any]] = build_object_list_search_stages(term, objects_manager, user)
    pipeline: list[dict[str, Any]] = [{'$match': {'public_id': {'$in': [ROOM_CLIENT_ID, BESIDE_CLIENT_ID]}}},
                                      *stages, {'$sort': {'public_id': 1}}]

    return [document['public_id'] for document in objects_manager.aggregate_objects(pipeline=pipeline)]


class TestTheMatchingNodes:
    """The nodes a term finds by their own name, judged by the reader's view."""

    def test_every_matching_node_for_a_reader_who_sees_all(self) -> None:
        """The admin group holds the hidden Type, so all three are found"""
        assert _locations(SHARED_TERM, _user(ADMIN_GROUP_ID)) == set(NODE_IDS)

    def test_an_ancestor_is_no_match_by_its_childs_name(self) -> None:
        """The building is on the room's path, but its own name does not contain the room's"""
        assert _locations(ROOM_NAME, _user(ADMIN_GROUP_ID)) == {ROOM_NODE}

    def test_a_hidden_node_and_the_node_below_it_are_not_found(self) -> None:
        """The user group may not read the building: neither it nor the room under it is found"""
        assert _locations(SHARED_TERM, _user(USER_GROUP_ID)) == {BESIDE_NODE}


class TestFindingTheClients:
    """The listing search finds a client by the name of its location node."""

    def test_the_room_name_finds_the_client_in_it(self) -> None:
        """The reported case, case-insensitively"""
        assert _clients(ROOM_NAME.upper(), _user(ADMIN_GROUP_ID)) == [ROOM_CLIENT_ID]

    def test_a_term_shared_by_both_nodes_finds_both_clients(self) -> None:
        """One $in over every matching node"""
        assert _clients(SHARED_TERM, _user(ADMIN_GROUP_ID)) == [ROOM_CLIENT_ID, BESIDE_CLIENT_ID]

    def test_a_reader_who_may_not_see_the_room_does_not_find_its_client_by_it(self) -> None:
        """The room is below the hidden building - only the client beside is found"""
        assert _clients(SHARED_TERM, _user(USER_GROUP_ID)) == [BESIDE_CLIENT_ID]

    def test_the_name_of_the_building_does_not_find_the_client_in_the_room(self) -> None:
        """A client is found by its own node's name, not by a node above it"""
        assert not _clients(BUILDING_NAME, _user(ADMIN_GROUP_ID))
