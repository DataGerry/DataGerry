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
Functional tests for finding an object by its location's name through ``?search=`` on the object listing

A location field stores the public_id of a location node, not of an object - so a client placed in a room is found by
the room's NAME (the node's name), never by the values of whatever object happens to carry the node's id. A node the
caller may not see - its room Type is restricted - is not found by its name either
"""
from datetime import datetime, timezone
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects import objects_list_search

from tests.functional.framework.objects.objects_route_helpers import (
    NAME_FIELD,
    ROOT_LOCATION_ID,
    ROUTE_URL,
    SEED_AUTHOR_ID,
    SEED_VERSION,
)
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

ROOM_TYPE_ID: int = 56801
CLIENT_TYPE_ID: int = 56802
ROOM_ID: int = 56811
CLIENT_ID: int = 56812
UNPLACED_ID: int = 56813
# The node's id is also an object's id on purpose: a location row must not make that object's values searchable
NODE_ID: int = 56814
DECOY_ID: int = NODE_ID
VIEWER_GROUP_ID: int = 56821
VIEWER_USER_ID: int = 56822

LOCATION_FIELD: str = 'dg_location'
ROOM_NAME: str = 'Raum 101'
CLIENT_NAME: str = 'pc-7'
UNPLACED_NAME: str = 'pc-8'
DECOY_NAME: str = 'Decoy Holder'
VIEW_ONLY_RIGHTS: list[str] = ['base.framework.object.view']
OBJECT_IDS: list[int] = [ROOM_ID, CLIENT_ID, UNPLACED_ID, DECOY_ID]


def _type_doc(public_id: int, name: str, fields: list[dict[str, Any]], selectable: bool) -> dict[str, Any]:
    """A CmdbType with the given fields in one section."""
    return {
        'public_id': public_id, 'name': name, 'label': name, 'author_id': SEED_AUTHOR_ID, 'active': True,
        'version': SEED_VERSION, 'creation_time': datetime.now(timezone.utc), 'selectable_as_parent': selectable,
        'fields': fields,
        'render_meta': {
            'icon': 'fa-cube',
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main',
                          'fields': [field['name'] for field in fields]}],
            'summary': {'fields': [NAME_FIELD]},
        },
    }


def _object_doc(public_id: int, type_id: int, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """A stored CmdbObject."""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': SEED_AUTHOR_ID,
            'version': SEED_VERSION, 'creation_time': datetime.now(timezone.utc), 'fields': fields}


def _name_row(value: str) -> dict[str, Any]:
    """The text row every seeded object carries."""
    return {'name': NAME_FIELD, 'value': value, 'type': 'text'}


def _listed_ids(response) -> list[int]:
    """The public_ids in a listing response."""
    return [result['public_id'] for result in response.get_json()['results']]


def _search(rest_api, term: str, **kwargs) -> Any:
    """The object listing searched for the term."""
    return rest_api.get(f'{ROUTE_URL}/', query_string={'limit': 0, 'search': term}, **kwargs)


@pytest.fixture(autouse=True)
def _seed_room_and_client(database_manager: MongoDatabaseManager, database_name: str):
    """A room with its location node, a client placed in it, an unplaced client and an object carrying the node's id"""
    database = database_manager.connector.client[database_name]
    name_field: dict[str, Any] = {'type': 'text', 'name': NAME_FIELD, 'label': 'Name'}

    database[CmdbType.COLLECTION].insert_many([
        _type_doc(ROOM_TYPE_ID, 'location-search-room', [name_field], selectable=True),
        _type_doc(CLIENT_TYPE_ID, 'location-search-client',
                  [name_field, {'type': 'location', 'name': LOCATION_FIELD, 'label': 'Location'}], selectable=False),
    ])
    database[CmdbObject.COLLECTION].insert_many([
        _object_doc(ROOM_ID, ROOM_TYPE_ID, [_name_row(ROOM_NAME)]),
        _object_doc(CLIENT_ID, CLIENT_TYPE_ID, [
            _name_row(CLIENT_NAME), {'name': LOCATION_FIELD, 'value': NODE_ID, 'type': 'location'},
        ]),
        _object_doc(UNPLACED_ID, CLIENT_TYPE_ID, [
            _name_row(UNPLACED_NAME), {'name': LOCATION_FIELD, 'value': None, 'type': 'location'},
        ]),
        _object_doc(DECOY_ID, ROOM_TYPE_ID, [_name_row(DECOY_NAME)]),
    ])
    database[CmdbLocation.COLLECTION].insert_one({
        'public_id': NODE_ID, 'name': ROOM_NAME, 'parent': ROOT_LOCATION_ID, 'object_id': ROOM_ID,
        'type_id': ROOM_TYPE_ID, 'type_label': 'location-search-room', 'type_icon': 'fa-cube',
        'type_selectable': True,
    })

    yield

    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [ROOM_TYPE_ID, CLIENT_TYPE_ID]}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbLocation.COLLECTION].delete_one({'public_id': NODE_ID})


class TestFindingAnObjectByItsLocation:
    """``GET /objects/?search=`` finds an object by its location node's name."""

    @pytest.mark.parametrize('term', [ROOM_NAME, 'raum', 'UM 10'], ids=repr)
    def test_the_location_name_finds_the_placed_object(self, rest_api, term: str) -> None:
        """The reported case: searching for the room lists the client placed in it, case-insensitively"""
        response = _search(rest_api, term)

        assert response.status_code == HTTPStatus.OK
        assert CLIENT_ID in _listed_ids(response)
        assert UNPLACED_ID not in _listed_ids(response)

    def test_the_own_values_are_still_searched(self, rest_api) -> None:
        """The location half joins the own values, it does not replace them"""
        listed = _listed_ids(_search(rest_api, CLIENT_NAME))

        assert CLIENT_ID in listed
        assert UNPLACED_ID not in listed

    def test_a_location_row_is_no_object_reference(self, rest_api) -> None:
        """The node's id is also the decoy object's id - its values must not make the client findable"""
        listed = _listed_ids(_search(rest_api, DECOY_NAME))

        assert DECOY_ID in listed
        assert CLIENT_ID not in listed

    def test_the_term_is_a_literal(self, rest_api) -> None:
        """A pattern that would match the room as a regular expression matches nothing"""
        assert CLIENT_ID not in _listed_ids(_search(rest_api, 'Raum.101'))

    def test_the_search_combines_with_the_type_filter(self, rest_api) -> None:
        """The table's own Type filter and the search narrow together"""
        response = rest_api.get(f'{ROUTE_URL}/', query_string={
            'limit': 0, 'search': ROOM_NAME, 'filter': f'{{"type_id": {CLIENT_TYPE_ID}}}',
        })

        assert response.status_code == HTTPStatus.OK
        assert _listed_ids(response) == [CLIENT_ID]

    def test_a_failed_location_search_is_a_500(self, rest_api, monkeypatch: pytest.MonkeyPatch) -> None:
        """A location tree that could not be searched is the server's fault, not the client's"""
        def _fail(*_args, **_kwargs):
            raise RuntimeError('location tree down')

        monkeypatch.setattr(objects_list_search, 'matching_location_ids', _fail)

        assert _search(rest_api, ROOM_NAME).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestAHiddenLocationIsNotFoundByItsName:
    """A node whose room the caller may not see does not find the objects placed in it."""

    @pytest.fixture(name='viewer')
    def fixture_viewer(self, database_manager: MongoDatabaseManager, database_name: str):
        """The room Type restricted to the admin group, and a view-only user outside it"""
        database = database_manager.connector.client[database_name]
        database['management.groups'].insert_one({'public_id': VIEWER_GROUP_ID, 'name': 'location-search-viewers',
                                                  'label': 'Location Search Viewers', 'rights': VIEW_ONLY_RIGHTS})
        database['management.users'].insert_one({'public_id': VIEWER_USER_ID, 'user_name': 'location-search-viewer',
                                                 'active': True, 'group_ids': [VIEWER_GROUP_ID],
                                                 'password': 'hashed-stub',
                                                 'registration_time': datetime.now(timezone.utc)})
        access: SeededAccess = seed_type_access(database, ADMIN_GROUP_ID, [ROOM_TYPE_ID], [ScopeOperation.VIEW])

        yield SimpleNamespace(public_id=VIEWER_USER_ID)

        remove_type_access(database, access)
        database['management.groups'].delete_one({'public_id': VIEWER_GROUP_ID})
        database['management.users'].delete_one({'public_id': VIEWER_USER_ID})

    def test_the_viewer_does_not_find_the_client_by_the_hidden_room(self, rest_api, viewer) -> None:
        """The viewer may list the client, but not find it by the name of a room they may not see"""
        response = _search(rest_api, ROOM_NAME, user=viewer)

        assert response.status_code == HTTPStatus.OK
        assert CLIENT_ID not in _listed_ids(response)
        assert CLIENT_ID in _listed_ids(_search(rest_api, CLIENT_NAME, user=viewer))

    def test_the_admin_who_may_see_the_room_does(self, rest_api, viewer) -> None:
        """The admin group holds the room Type, so its node is found"""
        del viewer

        assert CLIENT_ID in _listed_ids(_search(rest_api, ROOM_NAME))
