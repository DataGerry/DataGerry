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
Integration tests for the access rule of the Rule Wizard against a real MongoDB

``ScopeRolesManager.find_identical_role`` finds the stored role granting the same - whatever order the lists were
stored in, a role stored without an empty list among them, the lowest id of several - and nothing for a role granting
one thing more. A rule losing the race on its role's name (another writer stored the name between the judging and the
write) answers the role create's 400 and leaves nothing of itself behind - the production unique index created for
the test, dropped after
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ScopeRolesManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbAccessHistory, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.access_routes.access_rule_helper import judge_rule, write_rule
# -------------------------------------------------------------------------------------------------------------------- #

FIRST_ROLE, SECOND_ROLE, BARE_ROLE = 9971, 9972, 9973
TYPE_ID, OTHER_TYPE_ID, GROUP_ID = 9974, 9975, 9976
RACE_INDEX: str = 'wizard_race_name'
ADMIN: CmdbUser = CmdbUser(public_id=1, user_name='wizard-int', active=True, group_ids=[ADMIN_GROUP_ID])


def _role(public_id: int, name: str, types: Any, operations: list[str], **extra: Any) -> dict[str, Any]:
    """A stored role"""
    return {'public_id': public_id, 'name': name, 'description': '', 'types': types, 'operations': operations,
            'write_regular_fields': False, 'field_classes': [], **extra}


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """Two roles granting the same (lists stored in another order), one stored without its empty keys"""
    database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_many([{'public_id': type_id, 'name': f'wizard-int-{type_id}', 'label': 'T',
                                                'fields': []} for type_id in (TYPE_ID, OTHER_TYPE_ID)])
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': 'wizard-int', 'label': 'G',
                                                   'rights': []})
    bare: dict[str, Any] = _role(BARE_ROLE, 'bare', [OTHER_TYPE_ID], ['view'])
    del bare['field_classes'], bare['write_regular_fields']
    database[CmdbScopeRole.COLLECTION].insert_many([
        _role(SECOND_ROLE, 'second', [OTHER_TYPE_ID, TYPE_ID], ['edit', 'view']),
        _role(FIRST_ROLE, 'first', [TYPE_ID, OTHER_TYPE_ID], ['view', 'edit']),
        bare])

    yield database

    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbAccessHistory.COLLECTION].delete_many({'group_ids': GROUP_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [TYPE_ID, OTHER_TYPE_ID]}})


@pytest.fixture(name='roles')
def fixture_roles(database_manager: MongoDatabaseManager, database_name: str) -> ScopeRolesManager:
    """The scope roles manager on the test database"""
    return ScopeRolesManager(database_manager, database_name)


def _sent(types: Any, operations: list[str], **extra: Any) -> dict[str, Any]:
    """A role as the wizard sends it"""
    return {'name': 'sent', 'description': 'x', 'types': types, 'operations': operations,
            'write_regular_fields': False, 'field_classes': [], **extra}


class TestFindIdenticalRole:
    """The same grants, whatever the stored order and name"""

    def test_the_lowest_id_of_the_same_grants(self, roles: ScopeRolesManager) -> None:
        """Both stored roles grant the same in another list order"""
        assert roles.find_identical_role(_sent([OTHER_TYPE_ID, TYPE_ID], ['edit', 'view']))['public_id'] == FIRST_ROLE

    def test_a_role_stored_without_its_empty_keys(self, roles: ScopeRolesManager) -> None:
        """No field classes, no regular-field right - as an empty list and false"""
        assert roles.find_identical_role(_sent([OTHER_TYPE_ID], ['view']))['public_id'] == BARE_ROLE

    @pytest.mark.parametrize('role', [
        _sent([TYPE_ID, OTHER_TYPE_ID], ['view', 'edit', 'delete']),
        _sent([TYPE_ID], ['view', 'edit']),
        _sent([TYPE_ID, OTHER_TYPE_ID], ['view', 'edit'], write_regular_fields=True),
        _sent('*', ['view', 'edit']),
    ], ids=['one-operation-more', 'one-type-less', 'regular-fields', 'every-type'])
    def test_one_grant_more_or_less_is_another_role(self, roles: ScopeRolesManager, role: dict[str, Any]) -> None:
        """Nothing found"""
        assert roles.find_identical_role(role) is None


def test_a_lost_race_on_the_name_leaves_nothing_behind(database: Any, rest_api: Any) -> None:
    """Judged free, taken before the write: the 400 of a role create; no role, assignment or entry of the rule"""
    roles = database[CmdbScopeRole.COLLECTION]
    roles.create_index('name', unique=True, name=RACE_INDEX)

    try:
        with rest_api.application.test_request_context():
            judged = judge_rule(ADMIN, {'group_id': GROUP_ID, 'scope': '*',
                                        'role': _sent([TYPE_ID], ['view'], name='raced')})
            roles.insert_one(_role(9979, 'raced', [OTHER_TYPE_ID], ['delete']))

            with pytest.raises(HTTPException) as raised:
                write_rule(ADMIN, judged, None)

        assert raised.value.code == HTTPStatus.BAD_REQUEST
        assert roles.count_documents({'name': 'raced'}) == 1
        assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0
        assert database[CmdbAccessHistory.COLLECTION].count_documents({'group_ids': GROUP_ID}) == 0
    finally:
        roles.drop_index(RACE_INDEX)
