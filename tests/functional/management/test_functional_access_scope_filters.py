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
Functional tests: the /access/scope_filters routes - saved scope filters

Over HTTP: a filter is created (201, its conditions in the spelling an assignment stores), read, listed and searched,
updated (202, what the body leaves out kept) and deleted (202, the filter as it was); a malformed condition and a
taken name answer 400 - an update keeping its own name is fine; the schema refuses no name, no conditions and the
unconditional ``*``. Reads ask base.access.view, writes base.access.assignment.edit. A filter's writes leave no access
history, and an assignment made from a filter's conditions keeps them when the filter changes or goes
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessRouteMessage
from cmdb.manager import ScopeFiltersManager
from cmdb.models.access_model import (
    CmdbAccessAssignment,
    CmdbAccessHistory,
    CmdbScopeFilter,
    CmdbScopeRole,
)
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

FILTERS_URL: str = '/access/scope_filters'
ROLES_URL: str = '/access/scope_roles'
ASSIGNMENTS_URL: str = '/access/assignments'
TYPE_ID: int = 96501
MISSING_ID: int = 96599
NO_RIGHTS_GROUP_ID, NO_RIGHTS_USER_ID = 96511, 96512
VIEW_GROUP_ID, VIEW_USER_ID = 96513, 96514
EDIT_GROUP_ID, EDIT_USER_ID = 96515, 96516
VIEW_RIGHT: str = 'base.access.view'
EDIT_RIGHT: str = 'base.access.assignment.edit'
# Sent out of order - stored with the conditions and the in values sorted, each condition's keys sorted
SENT_SCOPE: list[dict[str, Any]] = [{'value': ['b', 'a'], 'op': 'in', 'field': 'site'},
                                    {'field': 'host', 'op': 'starts_with', 'value': 'srv'}]
CANONICAL_SCOPE: list[dict[str, Any]] = [{'field': 'host', 'op': 'starts_with', 'value': 'srv'},
                                         {'field': 'site', 'op': 'in', 'value': ['a', 'b']}]
FILTER: dict[str, Any] = {'name': 'Fulda servers', 'scope': SENT_SCOPE}
ROLE: dict[str, Any] = {'name': 'filter-operator', 'types': [TYPE_ID], 'operations': ['view']}
COLLECTIONS: list[str] = [CmdbScopeFilter.COLLECTION, CmdbScopeRole.COLLECTION, CmdbAccessAssignment.COLLECTION,
                          CmdbAccessHistory.COLLECTION]
GROUPS: list[tuple[int, int, list[str]]] = [(NO_RIGHTS_GROUP_ID, NO_RIGHTS_USER_ID, []),
                                            (VIEW_GROUP_ID, VIEW_USER_ID, [VIEW_RIGHT]),
                                            (EDIT_GROUP_ID, EDIT_USER_ID, [VIEW_RIGHT, EDIT_RIGHT])]


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """A Type with the fields the conditions name; three groups with a user each; the access rules empty"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': 'fn-scope-filter-type', 'label': 'T',
        'fields': [{'type': 'text', 'name': 'host', 'label': 'Host'}, {'type': 'text', 'name': 'site', 'label': 'S'}]})
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group_id, 'name': f'fn-scope-filter-{group_id}', 'label': 'G', 'rights': rights}
        for group_id, _, rights in GROUPS])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'fn-scope-filter-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)} for group_id, user_id, _ in GROUPS])

    yield database

    for collection in COLLECTIONS:
        database[collection].delete_many({})

    database[CmdbType.COLLECTION].delete_one({'public_id': TYPE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [group for group, _, _ in GROUPS]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [user for _, user, _ in GROUPS]}})


def _as(group_id: int, user_id: int) -> dict[str, Any]:
    """The client keywords of a group's member"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'fn-scope-filter-{user_id}', active=True,
                             group_ids=[group_id])}


def _created(rest_api: Any, url: str, body: dict[str, Any]) -> dict[str, Any]:
    """POST, expecting 201; the stored document"""
    response = rest_api.post(url, json=body)

    assert response.status_code == HTTPStatus.CREATED, response.get_json()

    return response.get_json()['raw']


def _message(response: Any) -> str:
    """A refusal's message"""
    return response.get_json()['message']


class TestTheLifecycle:
    """Create, read, list, update, delete"""

    def test_created_read_listed_updated_and_deleted(self, rest_api, db: Any) -> None:
        """The conditions stored canonical; a PUT of the description keeps the rest; no history written"""
        history_before: int = db[CmdbAccessHistory.COLLECTION].count_documents({})
        created: dict[str, Any] = _created(rest_api, FILTERS_URL, {**FILTER, 'description': 'Racks in Fulda'})
        public_id: int = created['public_id']

        assert created == {'public_id': public_id, 'name': FILTER['name'], 'description': 'Racks in Fulda',
                           'scope': CANONICAL_SCOPE}
        assert db[CmdbScopeFilter.COLLECTION].find_one({'public_id': public_id}, {'_id': 0}) == created
        assert rest_api.get(f'{FILTERS_URL}/{public_id}').get_json()['result'] == created
        assert rest_api.get(FILTERS_URL).get_json()['results'] == [created]

        updated = rest_api.put(f'{FILTERS_URL}/{public_id}', json={'description': 'Fulda'})
        assert (updated.status_code, updated.get_json()['result']) == (
            HTTPStatus.ACCEPTED, {**created, 'description': 'Fulda'})

        deleted = rest_api.delete(f'{FILTERS_URL}/{public_id}')
        assert (deleted.status_code, deleted.get_json()['raw']) == (
            HTTPStatus.ACCEPTED, {**created, 'description': 'Fulda'})
        assert rest_api.get(f'{FILTERS_URL}/{public_id}').status_code == HTTPStatus.NOT_FOUND
        assert db[CmdbAccessHistory.COLLECTION].count_documents({}) == history_before

    def test_the_search_looks_in_the_name_and_the_description(self, rest_api) -> None:
        """Two filters, each found by its own word"""
        first: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']
        second: int = _created(rest_api, FILTERS_URL, {**FILTER, 'name': 'Other', 'description': 'database hosts'})[
            'public_id']

        def _found(term: str) -> list[int]:
            return [item['public_id'] for item in rest_api.get(f'{FILTERS_URL}?search={term}').get_json()['results']]

        assert (_found('Fulda'), _found('database')) == ([first], [second])

    def test_new_conditions_replace_the_stored_ones(self, rest_api) -> None:
        """The name is kept, the conditions stored canonical"""
        public_id: int = _created(rest_api, FILTERS_URL, {**FILTER, 'scope': [{'field': 'host', 'op': 'exists'}]})[
            'public_id']

        updated = rest_api.put(f'{FILTERS_URL}/{public_id}', json={'scope': SENT_SCOPE})

        assert updated.get_json()['result'] == {'public_id': public_id, 'name': FILTER['name'], 'description': '',
                                                'scope': CANONICAL_SCOPE}

    @pytest.mark.parametrize('method', ['get', 'put', 'delete'])
    def test_a_missing_filter_is_a_404(self, rest_api, method: str) -> None:
        """Every route on one id"""
        kwargs: dict[str, Any] = {'json': {'description': 'x'}} if method == 'put' else {}

        assert getattr(rest_api, method)(f'{FILTERS_URL}/{MISSING_ID}', **kwargs).status_code == HTTPStatus.NOT_FOUND

    @pytest.mark.parametrize('method, writer', [('put', 'update_item'), ('delete', 'delete_item')])
    def test_a_filter_gone_between_the_read_and_the_write_is_a_404(self, rest_api, method: str, writer: str,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
        """The write finds no filter: 404, not a 202 for a write that changed nothing"""
        public_id: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']
        monkeypatch.setattr(ScopeFiltersManager, writer, lambda *_args: False)
        kwargs: dict[str, Any] = {'json': {'description': 'x'}} if method == 'put' else {}

        response = getattr(rest_api, method)(f'{FILTERS_URL}/{public_id}', **kwargs)

        assert response.status_code == HTTPStatus.NOT_FOUND
        assert response.get_json()['message'] == AccessRouteMessage.GONE.value.format(public_id=public_id)


class TestTheWriteRules:
    """The schema, the conditions' shape, the unique name"""

    @pytest.mark.parametrize('body', [
        {'scope': SENT_SCOPE}, {'name': 'x'}, {'name': '   ', 'scope': SENT_SCOPE}, {'name': 'x', 'scope': []},
        {'name': 'x', 'scope': '*'},
    ], ids=['no-name', 'no-scope', 'blank-name', 'no-condition', 'unconditional'])
    def test_an_unusable_filter_is_refused(self, rest_api, db: Any, body: dict[str, Any]) -> None:
        """The schema; nothing stored"""
        assert rest_api.post(FILTERS_URL, json=body).status_code == HTTPStatus.BAD_REQUEST
        assert db[CmdbScopeFilter.COLLECTION].count_documents({}) == 0

    def test_a_malformed_condition_is_refused_on_create_and_update(self, rest_api) -> None:
        """An unknown operator - the grammar's message, the stored filter unchanged"""
        malformed: list[dict[str, Any]] = [{'field': 'host', 'op': 'resembles', 'value': 'srv'}]
        created = rest_api.post(FILTERS_URL, json={**FILTER, 'scope': malformed})
        public_id: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']
        updated = rest_api.put(f'{FILTERS_URL}/{public_id}', json={'scope': malformed})

        assert (created.status_code, updated.status_code) == (HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST)
        assert 'resembles' in _message(created)
        assert rest_api.get(f'{FILTERS_URL}/{public_id}').get_json()['result']['scope'] == CANONICAL_SCOPE

    def test_a_condition_on_any_field_name_is_kept(self, rest_api) -> None:
        """No Type is named, so no field is checked - the assignment it is copied into judges it"""
        assert _created(rest_api, FILTERS_URL, {**FILTER, 'scope': [{'field': 'unknown', 'op': 'exists'}]})

    def test_a_taken_name_is_refused_but_a_filter_keeps_its_own(self, rest_api) -> None:
        """Create and rename into a taken name are refused; a PUT sending its own name is fine"""
        first: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']
        second: int = _created(rest_api, FILTERS_URL, {**FILTER, 'name': 'Other'})['public_id']
        taken: str = AccessRuleMessage.SCOPE_FILTER_NAME_TAKEN.value.format(name=FILTER['name'])

        created = rest_api.post(FILTERS_URL, json=FILTER)
        renamed = rest_api.put(f'{FILTERS_URL}/{second}', json={'name': FILTER['name']})

        assert (created.status_code, _message(created)) == (HTTPStatus.BAD_REQUEST, taken)
        assert (renamed.status_code, _message(renamed)) == (HTTPStatus.BAD_REQUEST, taken)
        assert rest_api.put(f'{FILTERS_URL}/{first}', json=FILTER).status_code == HTTPStatus.ACCEPTED


class TestTheRights:
    """Reads ask base.access.view, writes base.access.assignment.edit"""

    def test_without_the_view_right_nothing_is_read(self, rest_api) -> None:
        """403 naming the right"""
        public_id: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']

        for url in (FILTERS_URL, f'{FILTERS_URL}/{public_id}'):
            response = rest_api.get(url, **_as(NO_RIGHTS_GROUP_ID, NO_RIGHTS_USER_ID))
            assert (response.status_code, VIEW_RIGHT in _message(response)) == (HTTPStatus.FORBIDDEN, True)

    def test_the_view_right_reads_but_does_not_write(self, rest_api, db: Any) -> None:
        """200 for the reads; 403 naming the edit right for every write, nothing changed"""
        public_id: int = _created(rest_api, FILTERS_URL, FILTER)['public_id']
        viewer: dict[str, Any] = _as(VIEW_GROUP_ID, VIEW_USER_ID)

        assert rest_api.get(f'{FILTERS_URL}/{public_id}', **viewer).status_code == HTTPStatus.OK

        for response in (rest_api.post(FILTERS_URL, json={**FILTER, 'name': 'new'}, **viewer),
                         rest_api.put(f'{FILTERS_URL}/{public_id}', json={'description': 'x'}, **viewer),
                         rest_api.delete(f'{FILTERS_URL}/{public_id}', **viewer)):
            assert (response.status_code, EDIT_RIGHT in _message(response)) == (HTTPStatus.FORBIDDEN, True)

        assert db[CmdbScopeFilter.COLLECTION].find_one({'public_id': public_id})['description'] == ''

    def test_the_assignment_edit_right_writes(self, rest_api) -> None:
        """Create, update, delete as an editor of the assignments"""
        editor: dict[str, Any] = _as(EDIT_GROUP_ID, EDIT_USER_ID)
        created = rest_api.post(FILTERS_URL, json=FILTER, **editor)
        public_id: int = created.get_json()['raw']['public_id']

        assert created.status_code == HTTPStatus.CREATED
        assert rest_api.put(f'{FILTERS_URL}/{public_id}', json={'description': 'x'},
                            **editor).status_code == HTTPStatus.ACCEPTED
        assert rest_api.delete(f'{FILTERS_URL}/{public_id}', **editor).status_code == HTTPStatus.ACCEPTED


class TestTheCopy:
    """An assignment keeps the conditions copied from a filter"""

    def test_the_copied_conditions_are_stored_as_sent_and_outlive_the_filter(self, rest_api, db: Any) -> None:
        """The filter's spelling is the assignment's; editing and deleting the filter leave the assignment alone"""
        scope_filter: dict[str, Any] = _created(rest_api, FILTERS_URL, FILTER)
        role_id: int = _created(rest_api, ROLES_URL, ROLE)['public_id']
        # The administrators keep the Type - the guard refuses an assignment locking everybody out
        _created(rest_api, ASSIGNMENTS_URL, {'group_id': ADMIN_GROUP_ID, 'role_id': role_id, 'scope': '*'})
        assignment: dict[str, Any] = _created(rest_api, ASSIGNMENTS_URL, {
            'group_id': VIEW_GROUP_ID, 'role_id': role_id, 'scope': scope_filter['scope']})

        rest_api.put(f"{FILTERS_URL}/{scope_filter['public_id']}", json={'scope': [{'field': 'host', 'op': 'exists'}]})
        rest_api.delete(f"{FILTERS_URL}/{scope_filter['public_id']}")

        assert assignment['scope'] == scope_filter['scope'] == CANONICAL_SCOPE
        assert db[CmdbAccessAssignment.COLLECTION].find_one(
            {'public_id': assignment['public_id']})['scope'] == CANONICAL_SCOPE
