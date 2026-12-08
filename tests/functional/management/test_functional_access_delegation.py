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
Functional tests: delegated assignments through the real REST app

A delegate (``base.access.view`` + ``base.access.assignment.delegate``, no edit right) views servers. They create,
change and delete assignments only whose scope role stays within that - before and after the write; a role editing
routers is beyond them, whichever group it is for. An administrator (an editor) is not judged. ``?within_reach=true``
lists only the roles the caller may hand out, each with its smallest scopes. Without either right an assignment write
is refused naming both. A delegate holding the router role only where the status is active hands it on with a scope
carrying that condition - never wider
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.interface.rest_api.routes.access_routes.access_route_constants import ASSIGNMENT_CONFIRM_WORD, CONFIRM_PARAM
from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_rules import AccessRuleMessage
# -------------------------------------------------------------------------------------------------------------------- #

CONFIRM: dict[str, str] = {CONFIRM_PARAM: ASSIGNMENT_CONFIRM_WORD}

DELEGATE_GROUP_ID: int = 9921
OTHER_GROUP_ID: int = 9922
PLAIN_GROUP_ID: int = 9923
DELEGATE_ID: int = 9924
PLAIN_ID: int = 9925
SERVER_TYPE_ID: int = 9926
ROUTER_TYPE_ID: int = 9927
VIEW_SERVERS_ROLE: int = 9931
EDIT_ROUTERS_ROLE: int = 9932
DELEGATE_ASSIGNMENT: int = 9941
OTHER_ROUTERS_ASSIGNMENT: int = 9942
DELEGATE_RIGHTS: list[str] = ['base.access.view', 'base.access.assignment.delegate']
ASSIGNMENTS_URL: str = '/access/assignments'
ROLES_URL: str = '/access/scope_roles'
BEYOND: str = AccessRuleMessage.BEYOND_DELEGATION.value.format(
    role_id=EDIT_ROUTERS_ROLE, beyond=f'view on Types [{ROUTER_TYPE_ID}]; edit on Types [{ROUTER_TYPE_ID}]')


def _role(public_id: int, types: list[int], operations: list[str]) -> dict[str, Any]:
    """A stored scope role"""
    return {'public_id': public_id, 'name': f'delegation-{public_id}', 'description': '', 'types': types,
            'operations': operations, 'write_regular_fields': False, 'field_classes': []}


def _assignment(public_id: int, group_id: int, role_id: int) -> dict[str, Any]:
    """A stored assignment"""
    return {'public_id': public_id, 'group_id': group_id, 'role_id': role_id, 'scope': '*', 'description': ''}


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The delegate views servers; the other group edits routers"""
    database = database_manager.connector.client[database_name]
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': DELEGATE_GROUP_ID, 'name': 'delegation-delegates', 'label': 'D', 'rights': DELEGATE_RIGHTS},
        {'public_id': OTHER_GROUP_ID, 'name': 'delegation-other', 'label': 'O', 'rights': []},
        {'public_id': PLAIN_GROUP_ID, 'name': 'delegation-plain', 'label': 'P', 'rights': ['base.access.view']},
    ])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'delegation-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)}
        for user_id, group_id in ((DELEGATE_ID, DELEGATE_GROUP_ID), (PLAIN_ID, PLAIN_GROUP_ID))
    ])
    database[CmdbType.COLLECTION].insert_many([{'public_id': type_id, 'name': f'delegation-{type_id}', 'label': 'T',
                                                'fields': []} for type_id in (SERVER_TYPE_ID, ROUTER_TYPE_ID)])
    database[CmdbScopeRole.COLLECTION].insert_many([_role(VIEW_SERVERS_ROLE, [SERVER_TYPE_ID], ['view']),
                                                    _role(EDIT_ROUTERS_ROLE, [ROUTER_TYPE_ID], ['view', 'edit'])])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        _assignment(DELEGATE_ASSIGNMENT, DELEGATE_GROUP_ID, VIEW_SERVERS_ROLE),
        _assignment(OTHER_ROUTERS_ASSIGNMENT, OTHER_GROUP_ID, EDIT_ROUTERS_ROLE),
    ])

    yield database

    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [DELEGATE_GROUP_ID, OTHER_GROUP_ID,
                                                                          PLAIN_GROUP_ID]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [DELEGATE_ID, PLAIN_ID]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER_TYPE_ID, ROUTER_TYPE_ID]}})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})


def _as(user_id: int, group_id: int) -> dict[str, Any]:
    """The request kwargs sending that user"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'delegation-{user_id}', active=True, group_ids=[group_id])}


def _delegate() -> dict[str, Any]:
    """The delegate"""
    return _as(DELEGATE_ID, DELEGATE_GROUP_ID)


def _assign(rest_api: Any, role_id: int, **kwargs: Any) -> Any:
    """POST an assignment of the role to the plain group (which holds none yet)"""
    return rest_api.post(ASSIGNMENTS_URL, json={'group_id': PLAIN_GROUP_ID, 'role_id': role_id, 'scope': '*'},
                         **kwargs)


class TestDelegateWrites:
    """Within the delegate's own access, before and after"""

    def test_a_role_within_is_assigned(self, rest_api) -> None:
        """Any group"""
        assert _assign(rest_api, VIEW_SERVERS_ROLE, **_delegate()).status_code == HTTPStatus.CREATED

    def test_a_role_beyond_is_refused(self, rest_api, database: Any) -> None:
        """Named with what it grants beyond; nothing stored"""
        response = _assign(rest_api, EDIT_ROUTERS_ROLE, **_delegate())

        assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, BEYOND)
        assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 2

    def test_an_assignment_beyond_is_untouchable(self, rest_api, database: Any) -> None:
        """Neither changed to a role within nor deleted"""
        changed = rest_api.put(f'{ASSIGNMENTS_URL}/{OTHER_ROUTERS_ASSIGNMENT}', json={'role_id': VIEW_SERVERS_ROLE},
                               **_delegate())
        deleted = rest_api.delete(f'{ASSIGNMENTS_URL}/{OTHER_ROUTERS_ASSIGNMENT}', query_string=CONFIRM,
                                  **_delegate())

        assert (changed.status_code, deleted.status_code) == (HTTPStatus.FORBIDDEN, HTTPStatus.FORBIDDEN)
        assert database[CmdbAccessAssignment.COLLECTION].find_one(
            {'public_id': OTHER_ROUTERS_ASSIGNMENT})['role_id'] == EDIT_ROUTERS_ROLE

    def test_changing_to_a_role_beyond_is_refused(self, rest_api) -> None:
        """The role after the write is judged too"""
        created: int = _assign(rest_api, VIEW_SERVERS_ROLE, **_delegate()).get_json()['result_id']

        response = rest_api.put(f'{ASSIGNMENTS_URL}/{created}', json={'role_id': EDIT_ROUTERS_ROLE}, **_delegate())

        assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, BEYOND)

    def test_an_assignment_within_is_deleted(self, rest_api) -> None:
        """Its own creation, gone again"""
        created: int = _assign(rest_api, VIEW_SERVERS_ROLE, **_delegate()).get_json()['result_id']

        assert rest_api.delete(f'{ASSIGNMENTS_URL}/{created}', query_string=CONFIRM,
                               **_delegate()).status_code == HTTPStatus.ACCEPTED


def test_an_administrator_is_not_judged(rest_api) -> None:
    """The edit right (base.*) hands out any role"""
    assert _assign(rest_api, EDIT_ROUTERS_ROLE).status_code == HTTPStatus.CREATED


def test_without_either_right_the_write_names_both(rest_api) -> None:
    """The view right alone"""
    response = _assign(rest_api, VIEW_SERVERS_ROLE, **_as(PLAIN_ID, PLAIN_GROUP_ID))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.get_json()['message'] == ('User has not the required right base.access.assignment.edit or '
                                              'base.access.assignment.delegate')


class TestWithinReach:
    """GET /access/scope_roles?within_reach=true"""

    def test_the_delegate_gets_the_roles_within(self, rest_api) -> None:
        """Ahead of the paging - the total counts them"""
        response = rest_api.get(ROLES_URL, query_string={'within_reach': 'true'}, **_delegate())

        assert [role['public_id'] for role in response.get_json()['results']] == [VIEW_SERVERS_ROLE]
        assert response.get_json()['total'] == 1

    def test_an_administrator_gets_every_role(self, rest_api) -> None:
        """Exempt"""
        response = rest_api.get(ROLES_URL, query_string={'within_reach': 'true'})

        assert {VIEW_SERVERS_ROLE, EDIT_ROUTERS_ROLE} <= {role['public_id'] for role in response.get_json()['results']}

    @pytest.mark.parametrize('value, expected', [('false', 2), ('maybe', None)], ids=['off', 'not-a-flag'])
    def test_the_flag(self, rest_api, value: str, expected: int | None) -> None:
        """Off lists every role; anything but true / false is a 400"""
        response = rest_api.get(ROLES_URL, query_string={'within_reach': value}, **_delegate())

        if expected is None:
            assert response.status_code == HTTPStatus.BAD_REQUEST
        else:
            assert response.get_json()['total'] == expected


ROLE_EDITOR_GROUP_ID: int = 9951
ROLE_EDITOR_ID: int = 9952
FULL_EDITOR_GROUP_ID: int = 9953
FULL_EDITOR_ID: int = 9954
PLAIN_SERVERS_ROLE: int = 9933
UNASSIGNED_ROLE: int = 9934
ROLE_EDITOR_ASSIGNMENT: int = 9943
PLAIN_SERVERS_ASSIGNMENT: int = 9944
FULL_EDITOR_ASSIGNMENT: int = 9945
ROLE_EDITOR_RIGHTS: list[str] = ['base.access.view', 'base.access.scoperole.edit']
FULL_EDITOR_RIGHTS: list[str] = [*ROLE_EDITOR_RIGHTS, 'base.access.assignment.edit']
WIDENED: dict[str, Any] = {'operations': ['view', 'edit'], 'write_regular_fields': True}
ASSIGNED_BEYOND: str = AccessRuleMessage.ASSIGNED_ROLE_BEYOND_REACH.value.format(
    role_id=PLAIN_SERVERS_ROLE, group_ids=[PLAIN_GROUP_ID],
    beyond=f'edit on Types [{SERVER_TYPE_ID}]; writing fields on Types [{SERVER_TYPE_ID}]')


@pytest.fixture(name='role_editors')
def fixture_role_editors(database: Any) -> Iterator[None]:
    """Two role editors viewing servers - one without, one with the right to edit assignments; a role on servers
    assigned to the plain group only, and one assigned to nobody"""
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': ROLE_EDITOR_GROUP_ID, 'name': 'delegation-role-editors', 'label': 'R',
         'rights': ROLE_EDITOR_RIGHTS},
        {'public_id': FULL_EDITOR_GROUP_ID, 'name': 'delegation-full-editors', 'label': 'F',
         'rights': FULL_EDITOR_RIGHTS},
    ])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'delegation-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)}
        for user_id, group_id in ((ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID), (FULL_EDITOR_ID, FULL_EDITOR_GROUP_ID))
    ])
    database[CmdbScopeRole.COLLECTION].insert_many([_role(PLAIN_SERVERS_ROLE, [SERVER_TYPE_ID], ['view']),
                                                    _role(UNASSIGNED_ROLE, [SERVER_TYPE_ID], ['view'])])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        _assignment(ROLE_EDITOR_ASSIGNMENT, ROLE_EDITOR_GROUP_ID, VIEW_SERVERS_ROLE),
        _assignment(PLAIN_SERVERS_ASSIGNMENT, PLAIN_GROUP_ID, PLAIN_SERVERS_ROLE),
        _assignment(FULL_EDITOR_ASSIGNMENT, FULL_EDITOR_GROUP_ID, VIEW_SERVERS_ROLE),
    ])

    yield

    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [ROLE_EDITOR_GROUP_ID,
                                                                          FULL_EDITOR_GROUP_ID]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [ROLE_EDITOR_ID, FULL_EDITOR_ID]}})


@pytest.mark.usefixtures('role_editors')
class TestAssignedRoleUpdate:
    """A role assigned to other groups hands out what it grants - widened only by an editor of assignments"""

    @staticmethod
    def _operations(database: Any, role_id: int) -> list[str]:
        """The role's stored operations"""
        return database[CmdbScopeRole.COLLECTION].find_one({'public_id': role_id})['operations']

    def test_widening_an_assigned_role_beyond_the_editor_is_refused(self, rest_api, database: Any) -> None:
        """The groups holding it and what it would grant beyond are named; nothing stored"""
        response = rest_api.put(f'{ROLES_URL}/{PLAIN_SERVERS_ROLE}', json=WIDENED,
                                **_as(ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID))

        assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, ASSIGNED_BEYOND)
        assert self._operations(database, PLAIN_SERVERS_ROLE) == ['view']

    def test_a_change_within_the_editor_is_stored(self, rest_api) -> None:
        """The assigned role stays within the editor's own access"""
        response = rest_api.put(f'{ROLES_URL}/{PLAIN_SERVERS_ROLE}', json={'description': 'servers, read only'},
                                **_as(ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()

    def test_an_unassigned_role_is_the_editor_s_to_shape(self, rest_api, database: Any) -> None:
        """No group holds it - nothing is handed out"""
        response = rest_api.put(f'{ROLES_URL}/{UNASSIGNED_ROLE}', json=WIDENED,
                                **_as(ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert self._operations(database, UNASSIGNED_ROLE) == ['view', 'edit']

    def test_an_editor_of_assignments_may_widen_it(self, rest_api, database: Any) -> None:
        """They could assign the wider role themselves"""
        response = rest_api.put(f'{ROLES_URL}/{PLAIN_SERVERS_ROLE}', json=WIDENED,
                                **_as(FULL_EDITOR_ID, FULL_EDITOR_GROUP_ID))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert self._operations(database, PLAIN_SERVERS_ROLE) == ['view', 'edit']


SCOPED_ASSIGNMENT: int = 9946
ACTIVE: dict[str, Any] = {'field': 'status', 'op': 'equals', 'value': 'active'}
IN_FULDA: dict[str, Any] = {'field': 'site', 'op': 'equals', 'value': 'fulda'}
ROUTER_FIELDS: list[dict[str, Any]] = [{'name': name, 'label': name, 'type': 'text'} for name in ('status', 'site')]


@pytest.fixture(name='scoped_delegate')
def fixture_scoped_delegate(database: Any) -> None:
    """The routers carry a status and a site; the delegate edits routers only where the status is active"""
    database[CmdbType.COLLECTION].update_one({'public_id': ROUTER_TYPE_ID}, {'$set': {'fields': ROUTER_FIELDS}})
    database[CmdbAccessAssignment.COLLECTION].insert_one(
        {**_assignment(SCOPED_ASSIGNMENT, DELEGATE_GROUP_ID, EDIT_ROUTERS_ROLE), 'scope': [ACTIVE]})


@pytest.mark.usefixtures('scoped_delegate')
class TestScopedDelegation:
    """A role held within a condition is handed on within it"""

    @staticmethod
    def _assign_within(rest_api: Any, scope: Any) -> Any:
        """The delegate assigns the router role to the plain group with a scope"""
        return rest_api.post(ASSIGNMENTS_URL, json={'group_id': PLAIN_GROUP_ID, 'role_id': EDIT_ROUTERS_ROLE,
                                                    'scope': scope}, **_delegate())

    @pytest.mark.parametrize('scope', [[ACTIVE], [ACTIVE, IN_FULDA]], ids=['same-condition', 'narrower'])
    def test_a_scope_carrying_the_condition_is_assigned(self, rest_api, scope: list[dict[str, Any]]) -> None:
        """Whatever it reaches, the delegate's condition matches"""
        response = self._assign_within(rest_api, scope)

        assert response.status_code == HTTPStatus.CREATED, response.get_json()

    @pytest.mark.parametrize('scope', ['*', [IN_FULDA]], ids=['every-object', 'other-condition'])
    def test_a_wider_scope_is_refused(self, rest_api, database: Any, scope: Any) -> None:
        """Named like any role beyond; nothing stored"""
        response = self._assign_within(rest_api, scope)

        assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, BEYOND)
        assert database[CmdbAccessAssignment.COLLECTION].count_documents({'group_id': PLAIN_GROUP_ID}) == 0

    def test_widening_a_scoped_assignment_is_refused(self, rest_api) -> None:
        """The scope after the write is judged too"""
        created: int = self._assign_within(rest_api, [ACTIVE]).get_json()['result_id']

        response = rest_api.put(f'{ASSIGNMENTS_URL}/{created}', json={'scope': '*'}, **_delegate())

        assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, BEYOND)

    def test_the_list_answers_the_scope_each_role_needs(self, rest_api) -> None:
        """The server role with any scope, the router role with its condition"""
        response = rest_api.get(ROLES_URL, query_string={'within_reach': 'true'}, **_delegate())

        assert {role['public_id']: role['delegable_scopes'] for role in response.get_json()['results']} == {
            VIEW_SERVERS_ROLE: ['*'], EDIT_ROUTERS_ROLE: [[ACTIVE]]}
