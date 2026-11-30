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
Functional tests: a location tree move is the edit of its object, judged on the object

Two locations below the root (A, B), a Type with ``host`` and a location field, three placed objects. Two groups view
every object of the Type and may edit some: the operators the objects whose host starts with ``srv``, the site team
the objects within location A. Pinned through ``PATCH /locations/<id>/parent`` and ``PATCH /locations/parents``: an
object outside the edit grant is refused (403) and stays, one inside is moved, a bulk move holding one refused object
moves none, and a move taking an object out of a ``within`` scope is refused - the same answers ``PATCH /objects/<id>``
gives
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser

LOCATION_TYPE_ID, SERVER_TYPE_ID = 96311, 96312
LOCATION_A, LOCATION_B = 96313, 96314
NODE_A, NODE_B = 96315, 96316
SRV, DB, OTHER_SRV = 96317, 96318, 96319
NODE_SRV, NODE_DB, NODE_OTHER_SRV = 96320, 96321, 96322
OPERATORS, SITE_TEAM = 96323, 96324
OPERATOR, SITE_USER = 96325, 96326
FIRST_ROLE_ID, FIRST_ASSIGNMENT_ID = 96330, 96340
ROOT_NODE: int = 1
OBJECT_IDS: list[int] = [LOCATION_A, LOCATION_B, SRV, DB, OTHER_SRV]
NODE_IDS: list[int] = [NODE_A, NODE_B, NODE_SRV, NODE_DB, NODE_OTHER_SRV]
EVERY_OPERATION: list[str] = ['view', 'create', 'edit', 'delete']
MOVE_RIGHTS: list[str] = ['base.framework.object.*', 'base.framework.location.*']


def _type(type_id: int) -> dict[str, Any]:
    """A Type with a host and a location field, selectable as a parent"""
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': 'host', 'label': 'Host'},
                                    {'type': 'location', 'name': 'loc', 'label': 'Location'}]
    return {'public_id': type_id, 'name': f'location-move-{type_id}', 'label': 'T', 'author_id': 1, 'active': True,
            'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
            'selectable_as_parent': True, 'fields': fields,
            'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']},
                            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main',
                                          'fields': ['host', 'loc']}]},
            'acl': {'activated': False, 'groups': {'includes': {}}}}


def _object(public_id: int, type_id: int, host: str, parent: int) -> dict[str, Any]:
    """A placed object"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': 'host', 'value': host, 'type': 'text'},
                       {'name': 'loc', 'value': parent, 'type': 'location'}]}


def _node(public_id: int, object_id: int, parent: int, type_id: int) -> dict[str, Any]:
    """The object's node in the tree"""
    return {'public_id': public_id, 'name': str(object_id), 'parent': parent, 'object_id': object_id,
            'type_id': type_id, 'type_label': 'T', 'type_icon': '', 'type_selectable': True}


def _grants() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Both groups view every server and edit some; the administrators everything; locations open to view"""
    grants: list[tuple[int, list[int], list[str], Any]] = [
        (ADMIN_GROUP_ID, [SERVER_TYPE_ID], EVERY_OPERATION, '*'),
        (OPERATORS, [SERVER_TYPE_ID], ['view'], '*'),
        (OPERATORS, [SERVER_TYPE_ID], ['edit'], [{'field': 'host', 'op': 'starts_with', 'value': 'srv'}]),
        (SITE_TEAM, [SERVER_TYPE_ID], ['view'], '*'),
        (SITE_TEAM, [SERVER_TYPE_ID], ['edit'], [{'within': LOCATION_A}]),
    ]
    roles: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []

    for index, (group_id, types, operations, scope) in enumerate(grants):
        roles.append({'public_id': FIRST_ROLE_ID + index, 'name': f'location-move-{index}', 'description': '',
                      'types': types, 'operations': operations, 'write_regular_fields': True, 'field_classes': []})
        assignments.append({'public_id': FIRST_ASSIGNMENT_ID + index, 'group_id': group_id,
                            'role_id': FIRST_ROLE_ID + index, 'scope': scope, 'description': ''})

    return roles, assignments


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The tree, the Types, the objects with their scope blocks, the groups and their grants; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    roles, assignments = _grants()
    database[CmdbType.COLLECTION].insert_many([_type(LOCATION_TYPE_ID), _type(SERVER_TYPE_ID)])
    database[CmdbObject.COLLECTION].insert_many([
        _object(LOCATION_A, LOCATION_TYPE_ID, 'site-a', ROOT_NODE), _object(LOCATION_B, LOCATION_TYPE_ID, 'site-b',
                                                                           ROOT_NODE),
        _object(SRV, SERVER_TYPE_ID, 'srv-1', NODE_A), _object(DB, SERVER_TYPE_ID, 'db-1', NODE_A),
        _object(OTHER_SRV, SERVER_TYPE_ID, 'srv-2', NODE_A)])
    database[CmdbLocation.COLLECTION].insert_many([
        _node(NODE_A, LOCATION_A, ROOT_NODE, LOCATION_TYPE_ID), _node(NODE_B, LOCATION_B, ROOT_NODE, LOCATION_TYPE_ID),
        _node(NODE_SRV, SRV, NODE_A, SERVER_TYPE_ID), _node(NODE_DB, DB, NODE_A, SERVER_TYPE_ID),
        _node(NODE_OTHER_SRV, OTHER_SRV, NODE_A, SERVER_TYPE_ID)])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group_id, 'name': f'location-move-{group_id}', 'label': 'G', 'rights': MOVE_RIGHTS}
        for group_id in (OPERATORS, SITE_TEAM)])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'location-move-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)} for user_id, group_id in ((OPERATOR, OPERATORS),
                                                                                    (SITE_USER, SITE_TEAM))])
    database[CmdbScopeRole.COLLECTION].insert_many(roles)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignments)

    yield database

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [role['public_id'] for role in roles]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [OPERATOR, SITE_USER]}})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [OPERATORS, SITE_TEAM]}})
    database[CmdbLocation.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [LOCATION_TYPE_ID, SERVER_TYPE_ID]}})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})


def _as(user_id: int, group_id: int) -> dict[str, Any]:
    """The client keywords of a group's member"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'location-move-{user_id}', active=True,
                             group_ids=[group_id])}


def _parent_of(db: Any, object_id: int) -> int:
    """The object's node's parent"""
    return db[CmdbLocation.COLLECTION].find_one({'object_id': object_id})['parent']


def test_an_object_outside_the_edit_grant_is_refused_and_stays(rest_api: Any, db: Any) -> None:
    """The operators may read db-1 but not edit it: the move is the 403 the object route answers too"""
    moved = rest_api.patch(f'/locations/{DB}/parent', json={'parent': NODE_B}, **_as(OPERATOR, OPERATORS))
    edited = rest_api.patch(f'/objects/{DB}', json={'fields': [{'name': 'host', 'value': 'db-2'}]},
                            **_as(OPERATOR, OPERATORS))

    assert (moved.status_code, edited.status_code) == (HTTPStatus.FORBIDDEN, HTTPStatus.FORBIDDEN)
    assert _parent_of(db, DB) == NODE_A


def test_an_object_inside_the_edit_grant_is_moved(rest_api: Any, db: Any) -> None:
    """srv-1 matches - moved, the node and the location field"""
    response = rest_api.patch(f'/locations/{SRV}/parent', json={'parent': NODE_B}, **_as(OPERATOR, OPERATORS))

    assert response.status_code == HTTPStatus.OK
    assert _parent_of(db, SRV) == NODE_B


def test_a_bulk_move_holding_one_refused_object_moves_none(rest_api: Any, db: Any) -> None:
    """All or nothing: srv-1 and srv-2 may move, db-1 may not"""
    response = rest_api.patch('/locations/parents', json={'object_ids': [SRV, DB, OTHER_SRV], 'parent': NODE_B},
                              **_as(OPERATOR, OPERATORS))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert [_parent_of(db, object_id) for object_id in (SRV, DB, OTHER_SRV)] == [NODE_A] * 3


def test_a_move_out_of_a_within_scope_is_refused(rest_api: Any, db: Any) -> None:
    """The site team edits within A - not into B: the new placement is judged"""
    response = rest_api.patch(f'/locations/{SRV}/parent', json={'parent': NODE_B}, **_as(SITE_USER, SITE_TEAM))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert _parent_of(db, SRV) == NODE_A
