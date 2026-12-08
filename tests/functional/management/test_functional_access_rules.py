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
Functional tests: a whole access rule in one call - ``POST /access/rules`` and its dry run ``/access/rules/check``

A server Type with a ``site`` field, a stored role viewing servers, a delegate holding it, a viewer and a target group.
Pinned: a new role and its assignment stored together with two history entries (source ``rule_wizard``, one comment);
an identical stored role reused (no second role, one entry); a refusal of either half leaves nothing written - a taken
name, a scope the role's Types cannot resolve, a Type the rule would lock, a failed assignment insert (the role
removed again); the rights - a new role needs the role and the assignment edit rights (a role editor who only
delegates is refused too), a delegate may only reuse a role within its reach (a wider stored role is refused); the
check (``base.access.view``) answers the save's 400s and the simulation and writes nothing
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.errors.manager import BaseManagerInsertError
from cmdb.manager import AccessAssignmentsManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbAccessHistory, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessRouteMessage
# -------------------------------------------------------------------------------------------------------------------- #

RULES_URL: str = '/access/rules'
CHECK_URL: str = '/access/rules/check'
SERVER_TYPE_ID, FRESH_TYPE_ID = 9951, 9952
TARGET_GROUP_ID, DELEGATE_GROUP_ID, VIEWER_GROUP_ID = 9953, 9954, 9955
DELEGATE_ID, VIEWER_ID = 9956, 9957
VIEW_SERVERS_ROLE, DELEGATE_ASSIGNMENT = 9961, 9962
ROLE_EDITOR_GROUP_ID, ROLE_EDITOR_ID, EDIT_SERVERS_ROLE = 9963, 9964, 9965
COMMENT: str = 'via the wizard'
SITE_SCOPE: list[dict[str, Any]] = [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]
DELEGATE_RIGHTS: list[str] = ['base.access.view', 'base.access.assignment.delegate']
# Edits roles and delegates assignments - but cannot edit assignments outright
ROLE_EDITOR_RIGHTS: list[str] = [*DELEGATE_RIGHTS, 'base.access.scoperole.edit']
WIZARD_SOURCE: str = 'rule_wizard'
# The history entries this module's writes leave - other tests' entries stay
OWN_ENTRIES: dict[str, Any] = {'$or': [{'source': WIZARD_SOURCE},
                                       {'group_ids': {'$in': [TARGET_GROUP_ID, DELEGATE_GROUP_ID]}}]}


def _role(name: str = 'wizard-servers-edit', types: Any = None, operations: list[str] | None = None) -> dict[str, Any]:
    """A role as the wizard sends it"""
    return {'name': name, 'description': '', 'types': [SERVER_TYPE_ID] if types is None else types,
            'operations': operations or ['view', 'edit'], 'write_regular_fields': True, 'field_classes': []}


def _rule(role: dict[str, Any] | None = None, scope: Any = None, group_id: int = TARGET_GROUP_ID) -> dict[str, Any]:
    """A rule body"""
    return {'group_id': group_id, 'role': role or _role(), 'scope': SITE_SCOPE if scope is None else scope,
            'description': 'made by the wizard', 'comment': COMMENT}


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Types, the groups and users, the stored role the delegate holds; everything removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_many([
        {'public_id': SERVER_TYPE_ID, 'name': 'wizard-server', 'label': 'S',
         'fields': [{'type': 'text', 'name': 'site', 'label': 'Site'}]},
        {'public_id': FRESH_TYPE_ID, 'name': 'wizard-fresh', 'label': 'F', 'fields': []}])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': TARGET_GROUP_ID, 'name': 'wizard-target', 'label': 'T', 'rights': []},
        {'public_id': DELEGATE_GROUP_ID, 'name': 'wizard-delegates', 'label': 'D', 'rights': DELEGATE_RIGHTS},
        {'public_id': VIEWER_GROUP_ID, 'name': 'wizard-viewers', 'label': 'V', 'rights': ['base.access.view']},
        {'public_id': ROLE_EDITOR_GROUP_ID, 'name': 'wizard-role-editors', 'label': 'E', 'rights': ROLE_EDITOR_RIGHTS}])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'wizard-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)}
        for user_id, group_id in ((DELEGATE_ID, DELEGATE_GROUP_ID), (VIEWER_ID, VIEWER_GROUP_ID),
                                  (ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID))])
    database[CmdbScopeRole.COLLECTION].insert_one({**_role('wizard-view-servers', operations=['view']),
                                                   'public_id': VIEW_SERVERS_ROLE, 'write_regular_fields': False})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': DELEGATE_ASSIGNMENT, 'group_id': DELEGATE_GROUP_ID, 'role_id': VIEW_SERVERS_ROLE, 'scope': '*',
        'description': ''})

    yield database

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessHistory.COLLECTION].delete_many(OWN_ENTRIES)
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [DELEGATE_ID, VIEWER_ID, ROLE_EDITOR_ID]}})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [TARGET_GROUP_ID, DELEGATE_GROUP_ID,
                                                                          VIEWER_GROUP_ID, ROLE_EDITOR_GROUP_ID]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER_TYPE_ID, FRESH_TYPE_ID]}})


def _as(user_id: int, group_id: int) -> dict[str, Any]:
    """The request kwargs sending that user"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'wizard-{user_id}', active=True, group_ids=[group_id])}


def _counts(database: Any) -> tuple[int, int, int]:
    """Stored roles, assignments, this module's history entries"""
    return (database[CmdbScopeRole.COLLECTION].count_documents({}),
            database[CmdbAccessAssignment.COLLECTION].count_documents({}),
            database[CmdbAccessHistory.COLLECTION].count_documents(OWN_ENTRIES))


class TestANewRole:
    """The role and the assignment stored together"""

    def test_both_halves_are_stored_with_their_history(self, rest_api: Any, database: Any) -> None:
        """201; the assignment grants the new role; two entries from the wizard with the one comment"""
        response = rest_api.post(RULES_URL, json=_rule())

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        answer: dict[str, Any] = response.get_json()['raw']
        role: dict[str, Any] = database[CmdbScopeRole.COLLECTION].find_one({'public_id': answer['role_id']})
        assignment: dict[str, Any] = database[CmdbAccessAssignment.COLLECTION].find_one(
            {'public_id': answer['assignment_id']})
        assert answer['role_reused'] is False
        assert (role['name'], role['operations']) == ('wizard-servers-edit', ['view', 'edit'])
        assert (assignment['group_id'], assignment['role_id']) == (TARGET_GROUP_ID, answer['role_id'])
        assert response.get_json()['result_id'] == answer['assignment_id']
        entries = list(database[CmdbAccessHistory.COLLECTION].find(OWN_ENTRIES, {'_id': 0}).sort('kind', 1))
        assert [(entry['kind'], entry['action'], entry['source'], entry['comment'], entry['group_ids'])
                for entry in entries] == [('assignment', 'create', WIZARD_SOURCE, COMMENT, [TARGET_GROUP_ID]),
                                          ('scope_role', 'create', WIZARD_SOURCE, COMMENT, [TARGET_GROUP_ID])]

    def test_a_taken_name_writes_nothing(self, rest_api: Any, database: Any) -> None:
        """Another role (other grants) under the same name - the role create's 400"""
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(_role('wizard-view-servers', operations=['edit'])))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert AccessRuleMessage.SCOPE_ROLE_NAME_TAKEN.value.format(name='wizard-view-servers') in \
            response.get_json()['message']
        assert _counts(database) == before

    def test_a_writing_role_without_a_field_choice_writes_nothing(self, rest_api: Any, database: Any) -> None:
        """The check and the save answer the same 400"""
        before = _counts(database)
        body: dict[str, Any] = _rule({**_role('wizard-no-fields'), 'write_regular_fields': False})
        checked = rest_api.post(CHECK_URL, json=body)
        saved = rest_api.post(RULES_URL, json=body)

        assert (checked.status_code, saved.status_code) == (HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST)
        assert checked.get_json()['message'] == saved.get_json()['message'] == \
            AccessRuleMessage.SCOPE_ROLE_NO_FIELD_CHOICE.value
        assert _counts(database) == before

    def test_a_scope_the_role_cannot_resolve_writes_no_role(self, rest_api: Any, database: Any) -> None:
        """The assignment half refused - no orphan role stays behind"""
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(scope=[{'field': 'nope', 'op': 'equals', 'value': 'x'}]))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert _counts(database) == before

    def test_a_rule_no_group_may_view_a_type_by_is_written(self, rest_api: Any, database: Any) -> None:
        """Edit without view on a fresh Type: no lock guard - the Type stays the administrators' to view"""
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(_role(types=[FRESH_TYPE_ID], operations=['edit']), scope='*'))

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        assert _counts(database) != before

    def test_a_failed_assignment_insert_removes_the_role_again(self, rest_api: Any, database: Any,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
        """All or nothing - the ledger undoes the role"""
        before = _counts(database)

        def _fail(*_args: Any, **_kwargs: Any) -> None:
            raise BaseManagerInsertError('down')

        monkeypatch.setattr(AccessAssignmentsManager, 'insert_item', _fail)
        response = rest_api.post(RULES_URL, json=_rule())

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert _counts(database) == before


class TestAnIdenticalRole:
    """A role granting the same as a stored one is that role"""

    def test_the_stored_role_is_reused(self, rest_api: Any, database: Any) -> None:
        """Other name and description, same grants: no second role, one history entry"""
        identical: dict[str, Any] = {**_role('another-name', operations=['view']), 'write_regular_fields': False,
                                     'description': 'other'}
        response = rest_api.post(RULES_URL, json=_rule(identical, scope='*'))

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        answer: dict[str, Any] = response.get_json()['raw']
        assert (answer['role_id'], answer['role_reused']) == (VIEW_SERVERS_ROLE, True)
        assert answer['result']['role']['name'] == 'wizard-view-servers'
        assert database[CmdbScopeRole.COLLECTION].count_documents({}) == 1
        assert [entry['kind'] for entry in database[CmdbAccessHistory.COLLECTION].find(OWN_ENTRIES)] == ['assignment']


class TestRights:
    """A new role needs both edit rights; a delegate only reuses within its reach"""

    def test_a_delegate_may_not_create_a_role(self, rest_api: Any, database: Any) -> None:
        """403 naming the role edit right; nothing written"""
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(), **_as(DELEGATE_ID, DELEGATE_GROUP_ID))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.get_json()['message'] == AccessRouteMessage.MISSING_RIGHT.value.format(
            right='base.access.scoperole.edit')
        assert _counts(database) == before

    def test_a_delegate_reuses_a_role_within_its_reach(self, rest_api: Any) -> None:
        """The role it holds itself, for another group"""
        identical: dict[str, Any] = {**_role(operations=['view']), 'write_regular_fields': False}
        response = rest_api.post(RULES_URL, json=_rule(identical, scope='*'), **_as(DELEGATE_ID, DELEGATE_GROUP_ID))

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        assert response.get_json()['raw']['role_reused'] is True

    def test_a_viewer_may_not_write(self, rest_api: Any) -> None:
        """Neither assignment write right - protect's 403"""
        response = rest_api.post(RULES_URL, json=_rule(), **_as(VIEWER_ID, VIEWER_GROUP_ID))

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_a_role_editor_delegate_may_not_create_a_role(self, rest_api: Any, database: Any) -> None:
        """The role edit right is not enough: a new role needs the assignment edit right too - 403, nothing written"""
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(), **_as(ROLE_EDITOR_ID, ROLE_EDITOR_GROUP_ID))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.get_json()['message'] == AccessRouteMessage.MISSING_RIGHT.value.format(
            right='base.access.assignment.edit')
        assert _counts(database) == before

    def test_a_delegate_may_not_reuse_a_role_beyond_its_reach(self, rest_api: Any, database: Any) -> None:
        """A stored role editing servers, the delegate only viewing them - 403 naming the role, nothing written"""
        database[CmdbScopeRole.COLLECTION].insert_one({**_role(), 'public_id': EDIT_SERVERS_ROLE})
        before = _counts(database)
        response = rest_api.post(RULES_URL, json=_rule(_role(), scope='*'), **_as(DELEGATE_ID, DELEGATE_GROUP_ID))
        refusal: str = AccessRuleMessage.BEYOND_DELEGATION.value.format(role_id=EDIT_SERVERS_ROLE, beyond='')

        assert response.status_code == HTTPStatus.FORBIDDEN, response.get_json()
        assert response.get_json()['message'].startswith(refusal)
        assert _counts(database) == before


class TestTheCheck:
    """The dry run: the save's 400s and the simulation, nothing written"""

    def test_a_caller_without_a_write_right_checks_a_new_rule(self, rest_api: Any, database: Any) -> None:
        """The delegate may not create a role, but checks one: 200 with the simulation of the role not stored yet"""
        before = _counts(database)
        response = rest_api.post(CHECK_URL, json=_rule(), **_as(DELEGATE_ID, DELEGATE_GROUP_ID))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        answer: dict[str, Any] = response.get_json()['result']
        assert (answer['role_reused'], answer['reused_role_id']) == (False, None)
        assert 'total' in answer['simulation'] and 'warnings' in answer['simulation']
        assert _counts(database) == before

    def test_a_reused_role_is_named(self, rest_api: Any) -> None:
        """The stored role the save would grant"""
        identical: dict[str, Any] = {**_role(operations=['view']), 'write_regular_fields': False}
        response = rest_api.post(CHECK_URL, json=_rule(identical, scope='*'))
        answer = response.get_json()['result']

        assert response.status_code == HTTPStatus.OK, answer
        assert (answer['role_reused'], answer['reused_role_id']) == (True, VIEW_SERVERS_ROLE)

    def test_the_check_refuses_what_the_save_refuses(self, rest_api: Any, database: Any) -> None:
        """The same 400 message; nothing written by either"""
        body: dict[str, Any] = _rule(scope=[{'field': 'nope', 'op': 'equals', 'value': 'x'}])
        checked = rest_api.post(CHECK_URL, json=body)
        saved = rest_api.post(RULES_URL, json=body)

        assert (checked.status_code, saved.status_code) == (HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST)
        assert checked.get_json()['message'] == saved.get_json()['message']
        assert database[CmdbScopeRole.COLLECTION].count_documents({}) == 1
