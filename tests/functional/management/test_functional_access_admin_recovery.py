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
Functional tests: administrators never lose a Type - and nobody else can grant themselves one

Another group holds view on a Type and an empty role (as the old-ACL migration leaves one) is assigned to the
administrators: the administrators still read both Types without an assignment of their own, and a new assignment for
their group is refused (400). An access rule editor outside the administrator group holds neither Type: it may not
name one in a role (like a missing one), nor give its own group the other group's role (403)
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole, ScopeOperation
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_rules import AccessRuleMessage
from tests.utils.type_access_seed import SeededAccess, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

EDITOR_GROUP_ID: int = 9881
OTHER_GROUP_ID: int = 9882
EDITOR_ID: int = 9883
EDITOR_NAME: str = 'recovery-editor'
HIDDEN_TYPE_ID: int = 9884
LOCKED_TYPE_ID: int = 9885
LOCKED_ROLE_ID: int = 9886
LOCKED_ASSIGNMENT_ID: int = 9887
TYPE_IDS: list[int] = [HIDDEN_TYPE_ID, LOCKED_TYPE_ID]
ROLES_URL: str = '/access/scope_roles'
ASSIGNMENTS_URL: str = '/access/assignments'


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """Two Types; an editor holding the access rule rights; the empty role on the locked Type as the migration leaves
    it"""
    database = database_manager.connector.client[database_name]
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': EDITOR_GROUP_ID, 'name': 'recovery-editors', 'label': 'Editors', 'rights': ['base.access.*']},
        {'public_id': OTHER_GROUP_ID, 'name': 'recovery-other', 'label': 'Other', 'rights': []},
    ])
    database[CmdbUser.COLLECTION].insert_one({'public_id': EDITOR_ID, 'user_name': EDITOR_NAME, 'active': True,
                                              'group_ids': [EDITOR_GROUP_ID],
                                              'registration_time': datetime.now(timezone.utc)})
    database[CmdbType.COLLECTION].insert_many([{'public_id': type_id, 'name': f'recovery-{type_id}', 'label': 'T',
                                                'fields': []} for type_id in TYPE_IDS])
    database[CmdbScopeRole.COLLECTION].insert_one({'public_id': LOCKED_ROLE_ID, 'name': 'recovery-locked',
                                                   'description': '', 'types': [LOCKED_TYPE_ID], 'operations': [],
                                                   'write_regular_fields': True, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': LOCKED_ASSIGNMENT_ID,
                                                          'group_id': ADMIN_GROUP_ID, 'role_id': LOCKED_ROLE_ID,
                                                          'scope': '*', 'description': ''})

    yield database

    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [EDITOR_GROUP_ID, OTHER_GROUP_ID]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': EDITOR_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})


def _editor() -> dict[str, Any]:
    """The request kwargs sending the editor"""
    return {'user': CmdbUser(public_id=EDITOR_ID, user_name=EDITOR_NAME, active=True, group_ids=[EDITOR_GROUP_ID])}


def _role(rest_api: Any, operations: list[str], **kwargs: Any) -> Any:
    """Creates a role on the hidden Type, writing its regular fields"""
    return rest_api.post(ROLES_URL, json={'name': f'recovery-{operations}-{len(kwargs)}', 'types': [HIDDEN_TYPE_ID],
                                          'operations': operations, 'write_regular_fields': True}, **kwargs)


def _hide_from_everyone_else(database: Any) -> SeededAccess:
    """The other group holds view on the hidden Type"""
    return seed_type_access(database, OTHER_GROUP_ID, [HIDDEN_TYPE_ID], [ScopeOperation.VIEW])


def test_the_administrators_read_every_type_without_an_assignment(rest_api, database: Any) -> None:
    """The Type another group holds and the Type the empty role names - no assignment of group 1 needed or allowed"""
    _hide_from_everyone_else(database)

    assert rest_api.get(f'/types/{HIDDEN_TYPE_ID}').status_code == HTTPStatus.OK
    assert rest_api.get(f'/types/{LOCKED_TYPE_ID}').status_code == HTTPStatus.OK

    role = _role(rest_api, ['view', 'edit'])
    assigned = rest_api.post(ASSIGNMENTS_URL, json={'group_id': ADMIN_GROUP_ID,
                                                    'role_id': role.get_json()['result_id'], 'scope': '*'})

    assert (role.status_code, assigned.status_code) == (HTTPStatus.CREATED, HTTPStatus.BAD_REQUEST)
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({'group_id': OTHER_GROUP_ID}) == 1


def test_a_non_administrator_stays_refused(rest_api, database: Any) -> None:
    """The editor may not name the hidden Type (like a missing one), nor give its own group the role (403)"""
    seeded: SeededAccess = _hide_from_everyone_else(database)
    named = _role(rest_api, ['view', 'delete'], **_editor())
    assigned = rest_api.post(ASSIGNMENTS_URL, json={'group_id': EDITOR_GROUP_ID, 'role_id': seeded.role_ids[0],
                                                    'scope': '*'}, **_editor())

    assert named.status_code == HTTPStatus.BAD_REQUEST
    assert named.get_json()['message'] == AccessRuleMessage.UNKNOWN_TYPES.value.format(ids=[HIDDEN_TYPE_ID])
    assert assigned.status_code == HTTPStatus.FORBIDDEN
