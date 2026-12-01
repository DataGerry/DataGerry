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
Functional tests: the location tree of a user holding the site Type only through a conditional assignment (``site``
equals ``fulda``), the room Type in full

Under the root: a fulda site with a room below it, a kassel site with a room below it, and a hall (a room) whose only
child is a kassel site. Pinned over the real routes: the root level shows the fulda site and the hall, not the kassel
site; the fulda site is expandable, the hall is not (its only child is hidden); the fulda site's children open, the
kassel site's are a 403; the search finds the fulda room and not the kassel one (dropped with its hidden branch); the
path to the fulda room opens, the one to the kassel room is a 403
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.location_model.location_constants import RootLocationDefault
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98600
SITE_TYPE, ROOM_TYPE = 98611, 98612
FULDA_SITE, KASSEL_SITE, FULDA_ROOM, KASSEL_ROOM, HALL, HALL_SITE = 98621, 98622, 98623, 98624, 98625, 98626
OBJECT_IDS: list[int] = [FULDA_SITE, KASSEL_SITE, FULDA_ROOM, KASSEL_ROOM, HALL, HALL_SITE]
ROOT: int = RootLocationDefault.PUBLIC_ID
SITE, NAME, LOCATION = 'site', 'name', 'dg_location'
SEARCH_TERM: str = 'condloc'


def _node_id(object_id: int) -> int:
    """The node of an object - its own id plus a fixed offset"""
    return object_id + 1000


# object id -> (type, site, parent node)
TREE: dict[int, tuple[int, str, int]] = {
    FULDA_SITE: (SITE_TYPE, 'fulda', ROOT),
    KASSEL_SITE: (SITE_TYPE, 'kassel', ROOT),
    HALL: (ROOM_TYPE, 'fulda', ROOT),
    FULDA_ROOM: (ROOM_TYPE, 'fulda', _node_id(FULDA_SITE)),
    KASSEL_ROOM: (ROOM_TYPE, 'kassel', _node_id(KASSEL_SITE)),
    HALL_SITE: (SITE_TYPE, 'kassel', _node_id(HALL)),
}


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects, their nodes and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': NAME, 'label': 'Name'},
                                    {'type': 'text', 'name': SITE, 'label': 'Site'},
                                    {'type': 'location', 'name': LOCATION, 'label': 'Location'}]
    database[CmdbType.COLLECTION].insert_many([make_type_doc(SITE_TYPE, 'cond-loc-site', None, fields),
                                               make_type_doc(ROOM_TYPE, 'cond-loc-room', None, fields)])
    database[CmdbObject.COLLECTION].insert_many([
        {'public_id': object_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
         'creation_time': datetime.now(timezone.utc),
         'fields': [{'name': NAME, 'value': f'{SEARCH_TERM}-{object_id}'}, {'name': SITE, 'value': site},
                    {'name': LOCATION, 'value': parent, 'type': 'location'}]}
        for object_id, (type_id, site, parent) in TREE.items()])
    database[CmdbLocation.COLLECTION].insert_many([
        {'public_id': _node_id(object_id), 'name': f'{SEARCH_TERM}-{object_id}', 'parent': parent,
         'object_id': object_id, 'type_id': type_id, 'type_label': 'T', 'type_icon': 'fas fa-cube',
         'type_selectable': True}
        for object_id, (type_id, _site, parent) in TREE.items()])
    access = seed_conditional_access(database, ConditionalAccessSpec(BASE_ID, (SITE_TYPE,), SITE, 'fulda',
                                                                     full_type_ids=(ROOM_TYPE,)))

    yield access

    remove_conditional_access(database, access)
    database[CmdbLocation.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SITE_TYPE, ROOM_TYPE]}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def _seeded(nodes: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """The seeded nodes of an answer, by the object they stand for"""
    return {node['object_id']: node for node in nodes if node.get('object_id') in OBJECT_IDS}


def test_the_root_level_shows_the_nodes_in_scope(rest_api, access: ConditionalAccess) -> None:
    """The fulda site and the hall; the hall is not expandable - its only child is hidden"""
    response = rest_api.get('/locations/tree/roots', **_as(access))

    assert response.status_code == HTTPStatus.OK
    level = _seeded(response.get_json())
    assert set(level) == {FULDA_SITE, HALL}
    assert (level[FULDA_SITE]['has_children'], level[HALL]['has_children']) == (True, False)


def test_a_node_in_scope_opens_one_out_of_scope_is_a_403(rest_api, access: ConditionalAccess) -> None:
    """Its children, by the node of the object"""
    opened = rest_api.get(f'/locations/tree/{_node_id(FULDA_SITE)}/children', **_as(access))
    refused = rest_api.get(f'/locations/tree/{_node_id(KASSEL_SITE)}/children', **_as(access))

    assert opened.status_code == HTTPStatus.OK and set(_seeded(opened.get_json())) == {FULDA_ROOM}
    assert refused.status_code == HTTPStatus.FORBIDDEN


def test_the_search_drops_a_hidden_branch(rest_api, access: ConditionalAccess) -> None:
    """The kassel room sits under the hidden kassel site"""
    response = rest_api.get(f'/locations/tree/search?query={SEARCH_TERM}', **_as(access))

    assert response.status_code == HTTPStatus.OK
    body: str = response.get_data(as_text=True)
    assert f'{SEARCH_TERM}-{FULDA_ROOM}' in body and f'{SEARCH_TERM}-{KASSEL_ROOM}' not in body
    assert f'{SEARCH_TERM}-{KASSEL_SITE}' not in body


def test_the_path_to_a_node_in_scope_opens(rest_api, access: ConditionalAccess) -> None:
    """Its sibling levels leave the kassel site out; the kassel room's path runs through the hidden site"""
    opened = rest_api.get(f'/locations/tree/path/{_node_id(FULDA_ROOM)}', **_as(access))

    assert opened.status_code == HTTPStatus.OK
    assert f'{SEARCH_TERM}-{FULDA_SITE}' in opened.get_data(as_text=True)
    assert f'{SEARCH_TERM}-{KASSEL_SITE}' not in opened.get_data(as_text=True)
    assert rest_api.get(f'/locations/tree/path/{_node_id(KASSEL_ROOM)}',
                        **_as(access)).status_code == HTTPStatus.FORBIDDEN
