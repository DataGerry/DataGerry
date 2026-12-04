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
Functional tests: the CI Explorer of a user holding the site Type only through a conditional assignment (``site``
equals ``fulda``), the room Type in full

On the location tree of ``test_functional_location_conditional_access``. Pinned through ``GET /ci_explorer/items``: the
fulda site's graph opens with its room as a neighbour, and the room's with the site as its parent; the hall's graph (a
room) leaves out its kassel site child; under a cap of one child, the hidden kassel site (the lower id) takes no slot,
so the hall's readable room is drawn; the kassel site as the focal object is answered like a missing one
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject

from tests.functional.framework.test_functional_location_conditional_access import (  # pylint: disable=unused-import
    FULDA_ROOM,
    FULDA_SITE,
    HALL,
    HALL_SITE,
    KASSEL_SITE,
    LOCATION,
    NAME,
    ROOM_TYPE,
    SITE,
    SEARCH_TERM,
    _node_id,
    fixture_access,
)
from tests.utils.conditional_access_seed import ConditionalAccess
# -------------------------------------------------------------------------------------------------------------------- #

ITEMS_URL: str = '/ci_explorer/items'
# A readable room below the hall, with a higher id than the hall's hidden kassel site
HALL_ROOM: int = 98627


@pytest.fixture(name='hall_room')
def fixture_hall_room(access: ConditionalAccess, database_manager: MongoDatabaseManager,
                      database_name: str) -> Iterator[int]:
    """The readable room below the hall; removed after"""
    del access
    database = database_manager.connector.client[database_name]
    database[CmdbObject.COLLECTION].insert_one(
        {'public_id': HALL_ROOM, 'type_id': ROOM_TYPE, 'active': True, 'author_id': 1, 'version': '1.0.0',
         'creation_time': datetime.now(timezone.utc),
         'fields': [{'name': NAME, 'value': f'{SEARCH_TERM}-{HALL_ROOM}'}, {'name': SITE, 'value': 'fulda'},
                    {'name': LOCATION, 'value': _node_id(HALL), 'type': 'location'}]})
    database[CmdbLocation.COLLECTION].insert_one(
        {'public_id': _node_id(HALL_ROOM), 'name': f'{SEARCH_TERM}-{HALL_ROOM}', 'parent': _node_id(HALL),
         'object_id': HALL_ROOM, 'type_id': ROOM_TYPE, 'type_label': 'T', 'type_icon': 'fas fa-cube',
         'type_selectable': True})

    yield HALL_ROOM

    database[CmdbLocation.COLLECTION].delete_many({'object_id': HALL_ROOM})
    database[CmdbObject.COLLECTION].delete_many({'public_id': HALL_ROOM})


def _graph(rest_api, access: ConditionalAccess, target_id: int) -> Any:
    """The graph of one focal object, as the conditionally granted user"""
    return rest_api.get(f'{ITEMS_URL}?target_id={target_id}&with_root=true', user=access.user)


def _linked_ids(response: Any) -> set[int]:
    """The objects a graph answer draws as neighbours, from every node list of it"""
    body: dict[str, Any] = response.get_json()

    return {node['linked_object']['public_id'] for key, nodes in body.items() if key.endswith('_nodes')
            for node in nodes if isinstance(node, dict) and 'linked_object' in node}


def test_the_site_in_scope_opens_with_its_room(rest_api, access: ConditionalAccess) -> None:
    """The fulda site and its room"""
    response = _graph(rest_api, access, FULDA_SITE)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert FULDA_ROOM in _linked_ids(response)


def test_the_hall_leaves_out_its_hidden_child(rest_api, access: ConditionalAccess) -> None:
    """The kassel site below the hall is not a neighbour"""
    response = _graph(rest_api, access, HALL)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert HALL_SITE not in _linked_ids(response)


def test_a_hidden_focal_object_is_answered_like_a_missing_one(rest_api, access: ConditionalAccess) -> None:
    """The kassel site"""
    assert _graph(rest_api, access, KASSEL_SITE).status_code == HTTPStatus.NOT_FOUND


def test_the_room_s_parent_in_scope_is_drawn(rest_api, access: ConditionalAccess) -> None:
    """The fulda site above the fulda room - held only conditionally, and matching"""
    response = _graph(rest_api, access, FULDA_ROOM)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert FULDA_SITE in _linked_ids(response)


def test_a_hidden_child_takes_no_slot_of_the_cap(rest_api, access: ConditionalAccess, hall_room: int) -> None:
    """Cap one (the hall's location children are its parent-side nodes): the readable room is drawn, the hidden kassel
    site (lower id) neither shown nor counted"""
    response = rest_api.get(f'{ITEMS_URL}?target_id={HALL}&target_type=PARENT&item_limit=1', user=access.user)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert _linked_ids(response) == {hall_room}

