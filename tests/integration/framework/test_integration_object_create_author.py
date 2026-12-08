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
Integration of the object create's server-stamped author with an "author is me" scope condition, against MongoDB

The caller's only assignment views and creates the Type's objects whose ``author_id`` is the caller. A create claiming
another author is stored under the caller - so the condition the create is judged by matches, and the caller reads the
object back - and no other user's "author is me" condition can be made to reach it
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 98221
ROLE_ID: int = 98231
ASSIGNMENT_ID: int = 98241
FOREIGN_AUTHOR_ID: int = 98251
NAME_FIELD: str = 'name'
AUTHOR_IS_ME: list[dict[str, Any]] = [{'field': 'author_id', 'op': 'equals', 'value': {'user': 'me'}}]


@pytest.fixture(name='caller')
def fixture_caller(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[AccessCaller]:
    """The Type, the caller and its one conditional assignment; all removed after, with the objects created"""
    database: Database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': f'create-author-{TYPE_ID}', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': NAME_FIELD, 'label': 'Name'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': [NAME_FIELD]},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [NAME_FIELD]}]},
    })
    caller: AccessCaller = seed_access_caller(database)
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'create-author-{ROLE_ID}', 'description': '', 'types': [TYPE_ID],
        'operations': ['view', 'create'], 'write_regular_fields': True, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': caller.group_id, 'role_id': ROLE_ID, 'scope': AUTHOR_IS_ME,
        'description': ''})

    yield caller

    database[CmdbObject.COLLECTION].delete_many({'type_id': TYPE_ID})
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    remove_access_caller(database)


def test_a_claimed_author_is_replaced_by_the_caller(rest_api, monkeypatch: pytest.MonkeyPatch,
                                                    caller: AccessCaller, database_manager: MongoDatabaseManager,
                                                    database_name: str) -> None:
    """Created under the caller, judged by the caller's own condition, read back through it"""
    act_as(monkeypatch, rest_api, caller.user)

    response = rest_api.post('/objects/', json={
        'type_id': TYPE_ID, 'author_id': FOREIGN_AUTHOR_ID, 'active': True,
        'fields': [{'type': 'text', 'name': NAME_FIELD, 'value': 'mine'}]})

    assert response.status_code == HTTPStatus.OK, response.get_json()
    object_id: int = response.get_json()
    stored: dict[str, Any] = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one(
        {'public_id': object_id})
    assert stored['author_id'] == caller.user.public_id
    assert rest_api.get(f'/objects/{object_id}').status_code == HTTPStatus.OK
