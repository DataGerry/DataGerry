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
Functional tests: no answer carrying a Type carries an ``acl`` - a CmdbType has none

Each answer - ``GET /types/<id>``, ``GET /types/``, ``/types/overview``, the category tree, an object's render and a
rendered list - shows the Type without an ``acl``; what the caller may do is its ``allowed_operations``, decided by the
access rules (the restricted Type: view for the caller's group)
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes.framework_routes.cmdb_categories.categories_constants import CategoryRight
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.category_model import CmdbCategory
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.object_model import CmdbObject
from cmdb.models.right_model.right_constants import ObjectRightName
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType
from cmdb.models.type_model.type_constants import TypeRight
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

RESTRICTED_TYPE_ID: int = 97571
FREE_TYPE_ID: int = 97572
TYPE_IDS: list[int] = [RESTRICTED_TYPE_ID, FREE_TYPE_ID]
OBJECT_ID: int = 97573
CATEGORY_ID: int = 97574
GROUP_ID: int = 97575
USER_ID: int = 97576
ROLE_ID: int = 97577
ASSIGNMENT_ID: int = 97578
CALLER: CmdbUser = CmdbUser(public_id=USER_ID, user_name='answers-without-acl', active=True, group_ids=[GROUP_ID])
# What the caller may do on each Type: view the restricted one (its role), everything on the free one
VIEW_ONLY: list[str] = ['view']


def _type_doc(public_id: int) -> dict[str, Any]:
    """A type with one field"""
    return {
        'public_id': public_id, 'name': f'answers-without-acl-{public_id}', 'label': 'T', 'author_id': 1,
        'active': True, 'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'host', 'label': 'host'}],
        'render_meta': {'icon': 'fa-cube', 'externals': [], 'summary': {'fields': ['host']},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['host']}]},
    }


@pytest.fixture(name='database', autouse=True)
def fixture_seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """Two types (one restricted, the caller's group viewing it), an object of it, a category holding both"""
    database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_many([_type_doc(type_id) for type_id in TYPE_IDS])
    database[CmdbObject.COLLECTION].insert_one({
        'public_id': OBJECT_ID, 'type_id': RESTRICTED_TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
        'creation_time': datetime.now(timezone.utc), 'fields': [{'name': 'host', 'value': 'h', 'type': 'text'}]})
    database[CmdbCategory.COLLECTION].insert_one({'public_id': CATEGORY_ID, 'name': 'answers-without-acl',
                                                  'label': 'C', 'parent': None, 'types': TYPE_IDS})
    database[CmdbUserGroup.COLLECTION].insert_one({
        'public_id': GROUP_ID, 'name': 'answers-without-acl', 'label': 'G',
        'rights': [TypeRight.VIEW.value, ObjectRightName.VIEW.value, CategoryRight.VIEW.value]})
    database[CmdbUser.COLLECTION].insert_one({'public_id': USER_ID, 'user_name': CALLER.user_name, 'active': True,
                                              'group_ids': [GROUP_ID],
                                              'registration_time': datetime.now(timezone.utc)})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': 'answers-without-acl', 'description': '', 'types': [RESTRICTED_TYPE_ID],
        'operations': ['view'], 'write_regular_fields': True, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': ASSIGNMENT_ID, 'group_id': GROUP_ID,
                                                          'role_id': ROLE_ID, 'scope': '*'})

    yield database

    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})
    database[CmdbObject.COLLECTION].delete_one({'public_id': OBJECT_ID})
    database[CmdbCategory.COLLECTION].delete_one({'public_id': CATEGORY_ID})
    database[CmdbUserGroup.COLLECTION].delete_one({'public_id': GROUP_ID})
    database[CmdbUser.COLLECTION].delete_one({'public_id': USER_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})


@pytest.mark.parametrize('type_id', TYPE_IDS, ids=['restricted', 'free'])
def test_a_single_type(rest_api, type_id: int) -> None:
    """GET /types/<id>"""
    response = rest_api.get(f'/types/{type_id}', user=CALLER)

    assert response.status_code == HTTPStatus.OK
    assert LEGACY_ACL_KEY not in response.get_json()['result']


def test_the_type_list(rest_api) -> None:
    """GET /types/ - the operations answer what the caller may do instead"""
    response = rest_api.get('/types/', user=CALLER, query_string={
        'filter': f'{{"public_id": {{"$in": {TYPE_IDS}}}}}', 'limit': 0})
    items: list[dict[str, Any]] = response.get_json()['results']

    assert all(LEGACY_ACL_KEY not in item for item in items)
    assert {item['public_id']: item['allowed_operations'] for item in items}[RESTRICTED_TYPE_ID] == VIEW_ONLY


def test_the_overview(rest_api) -> None:
    """GET /types/overview - each item's type_data"""
    response = rest_api.get('/types/overview', user=CALLER, query_string={
        'filter': f'{{"public_id": {{"$in": {TYPE_IDS}}}}}', 'limit': 0})

    assert all(LEGACY_ACL_KEY not in item['type_data'] for item in response.get_json()['results'])


def test_the_category_tree(rest_api) -> None:
    """GET /categories/?view=tree"""
    response = rest_api.get('/categories/', user=CALLER, query_string={'view': 'tree'})
    node: dict[str, Any] = next(node for node in response.get_json()['results']
                                if node['category']['public_id'] == CATEGORY_ID)

    assert all(LEGACY_ACL_KEY not in item for item in node['types'])


def test_an_object_render(rest_api) -> None:
    """GET /objects/<id> - type_information"""
    response = rest_api.get(f'/objects/{OBJECT_ID}', user=CALLER)
    information: dict[str, Any] = response.get_json()['type_information']

    assert LEGACY_ACL_KEY not in information
    assert information['allowed_operations'] == VIEW_ONLY


EXTRA_OBJECT_IDS: list[int] = [97581, 97582, 97583]


def test_a_rendered_list(rest_api, database: Any) -> None:
    """GET /objects/?view=render - no object's type_information carries one"""
    database[CmdbObject.COLLECTION].insert_many([{
        'public_id': object_id, 'type_id': RESTRICTED_TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
        'creation_time': datetime.now(timezone.utc), 'fields': [{'name': 'host', 'value': 'h', 'type': 'text'}]}
        for object_id in EXTRA_OBJECT_IDS])

    try:
        response = rest_api.get('/objects/', user=CALLER, query_string={
            'view': 'render', 'limit': 10, 'filter': json.dumps({'type_id': RESTRICTED_TYPE_ID})})
    finally:
        database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': EXTRA_OBJECT_IDS}})

    results: list[dict[str, Any]] = response.get_json()['results']

    assert len(results) == len(EXTRA_OBJECT_IDS) + 1
    assert all(LEGACY_ACL_KEY not in result['type_information'] for result in results)
