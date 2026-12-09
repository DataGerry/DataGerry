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
Scope conditions on the object's own keys and on ``'${now}'`` through the real routes

A user group holds every operation on a Type through one conditional assignment; the administrators hold the Type
unconditionally. Objects of the user and of the administrator, created and edited at different times, with a due date
on either side of now. Pinned as the user: "author is me" lists, edits and creates only their own objects (a create
naming another author is still authored by them); "last editor is me" lists what they edited and stays theirs after an edit; "created
in the last week" lists the new ones; a due date before ``'${now}'`` lists the overdue ones; "last edited more than a
month ago" may still be edited - the edit is judged with the stored stamp, not the one it writes. As the
administrator: the assignment routes store the conditions as sent, refuse ``'${now}'`` with ``equals`` and ``me`` on a
Type field, the simulation counts by the object's keys, the catalogue lists them
"""
import json
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.scope_compiler import NOW_TOKEN, ScopeMessage
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 97801
USER_ID: int = 97811
TYPE_ID: int = 97821
ROLE_ID, ADMIN_ROLE_ID = 97831, 97832
ASSIGNMENT_ID, ADMIN_ASSIGNMENT_ID = 97841, 97842
MINE_NEW, MINE_OLD, THEIRS_NEW, THEIRS_OLD = 97851, 97852, 97853, 97854
CREATED_ID: int = 97861
ADMIN_ID, ADMIN_GROUP_ID = 1, 1
NOW: datetime = datetime.now(timezone.utc)
LONG_AGO: datetime = NOW - timedelta(days=60)
YESTERDAY: datetime = NOW - timedelta(days=1)
TOMORROW: datetime = NOW + timedelta(days=1)
OPERATIONS: list[str] = ['view', 'create', 'edit', 'delete']


def _object(public_id: int, author_id: int, created: datetime, editor_id: int | None = None,
            edited: datetime | None = None, due: datetime = YESTERDAY) -> dict[str, Any]:
    """A stored object of the Type"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': author_id, 'version': '1.0.0',
            'creation_time': created, 'editor_id': editor_id, 'last_edit_time': edited, 'multi_data_sections': [],
            'fields': [{'name': 'host', 'value': f'h{public_id}', 'type': 'text'},
                       {'name': 'due', 'value': due, 'type': 'date'}]}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The group, its user, the Type, the roles, both assignments (the user's scope set per test) and four objects"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': 'scope-keys', 'label': 'G',
                                                   'rights': ['base.framework.*', 'base.access.view']})
    database[CmdbUser.COLLECTION].insert_one({'public_id': USER_ID, 'user_name': 'scope-keys', 'active': True,
                                              'group_ids': [GROUP_ID], 'registration_time': NOW})
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': 'scope-keys', 'label': 'T', 'author_id': 1, 'active': True, 'version': '1.0.0',
        'creation_time': NOW, 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'host', 'label': 'Host'}, {'type': 'date', 'name': 'due', 'label': 'Due'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['host', 'due']}]}})
    database[CmdbScopeRole.COLLECTION].insert_many([
        {'public_id': role_id, 'name': f'scope-keys-{role_id}', 'description': '', 'types': [TYPE_ID],
         'operations': OPERATIONS, 'write_regular_fields': True, 'field_classes': []}
        for role_id in (ROLE_ID, ADMIN_ROLE_ID)])
    database[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': ADMIN_ASSIGNMENT_ID, 'group_id': ADMIN_GROUP_ID,
                                                          'role_id': ADMIN_ROLE_ID, 'scope': '*', 'description': ''})
    database[CmdbObject.COLLECTION].insert_many([
        _object(MINE_NEW, USER_ID, NOW, USER_ID, NOW, due=TOMORROW), _object(MINE_OLD, USER_ID, LONG_AGO),
        _object(THEIRS_NEW, ADMIN_ID, NOW, ADMIN_ID, NOW), _object(THEIRS_OLD, ADMIN_ID, LONG_AGO, USER_ID, LONG_AGO,
                                                                   due=TOMORROW)])

    yield database

    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})
    database[CmdbUser.COLLECTION].delete_many({'public_id': USER_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbObject.COLLECTION].delete_many({'type_id': TYPE_ID})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$gte': MINE_NEW, '$lte': CREATED_ID}})


def _scope(db: Any, *conditions: dict[str, Any]) -> None:
    """The user's assignment with these conditions, stored as the routes store them"""
    db[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': ASSIGNMENT_ID, 'group_id': GROUP_ID,
                                                    'role_id': ROLE_ID, 'scope': list(conditions), 'description': ''})


def _user() -> dict[str, Any]:
    """The request kwargs sending it as the group's user"""
    return {'user': CmdbUser(public_id=USER_ID, user_name='scope-keys', active=True, group_ids=[GROUP_ID])}


def _listed(rest_api: Any) -> list[int]:
    """The ids GET /objects/ answers the user for the Type"""
    response = rest_api.get('/objects/', query_string={'filter': json.dumps({'type_id': TYPE_ID}), 'view': 'native',
                                                       'limit': 0}, **_user())
    assert response.status_code == HTTPStatus.OK, response.get_json()

    return sorted(document['public_id'] for document in response.get_json()['results'])


def _body(public_id: int, author_id: int = USER_ID, host: str = 'changed') -> dict[str, Any]:
    """A whole-object write body"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': author_id, 'version': '1.0.0',
            'fields': [{'name': 'host', 'value': host}, {'name': 'due', 'value': TOMORROW.strftime('%Y-%m-%d')}]}


class TestAuthorIsMe:
    """``{field: author_id, op: equals, value: {user: me}}``"""

    @pytest.fixture(autouse=True)
    def _mine(self, db: Any) -> None:
        """The user's assignment"""
        _scope(db, {'field': 'author_id', 'op': 'equals', 'value': {'user': 'me'}})

    def test_the_list_answers_their_own_objects(self, rest_api) -> None:
        """Whoever edited them"""
        assert _listed(rest_api) == [MINE_NEW, MINE_OLD]

    def test_their_object_is_edited_another_is_a_403(self, rest_api, db: Any) -> None:
        """The other is untouched"""
        assert rest_api.put(f'/objects/{MINE_OLD}', json=_body(MINE_OLD), **_user()).status_code == \
            HTTPStatus.ACCEPTED
        assert rest_api.put(f'/objects/{THEIRS_NEW}', json=_body(THEIRS_NEW, ADMIN_ID),
                            **_user()).status_code == HTTPStatus.FORBIDDEN
        assert db[CmdbObject.COLLECTION].find_one({'public_id': THEIRS_NEW})['fields'][0]['value'] == f'h{THEIRS_NEW}'

    def test_a_create_is_authored_by_the_caller_whatever_it_names(self, rest_api, db: Any) -> None:
        """The server stamps the author: naming another one changes nothing - created as the caller's, so it passes"""
        created = rest_api.post('/objects/', json=_body(CREATED_ID, ADMIN_ID), **_user())

        assert created.status_code == HTTPStatus.OK, created.get_json()
        assert db[CmdbObject.COLLECTION].find_one({'public_id': CREATED_ID})['author_id'] == USER_ID


class TestTheEditStamp:
    """Judged as stored - the stamp the edit writes decides nothing"""

    def test_last_editor_is_me_lists_and_stays_theirs(self, rest_api, db: Any) -> None:
        """An edit of what they edited last passes and keeps it listed"""
        _scope(db, {'field': 'editor_id', 'op': 'in', 'value': {'user': 'me'}})

        assert _listed(rest_api) == [MINE_NEW, THEIRS_OLD]
        assert rest_api.put(f'/objects/{THEIRS_OLD}', json=_body(THEIRS_OLD, ADMIN_ID),
                            **_user()).status_code == HTTPStatus.ACCEPTED
        assert _listed(rest_api) == [MINE_NEW, THEIRS_OLD]

    def test_last_edited_long_ago_may_still_be_edited(self, rest_api, db: Any) -> None:
        """The edit writes now as the last edit time - the condition is judged on the stored one"""
        _scope(db, {'field': 'last_edit_time', 'op': 'lt', 'value': {'days_ago': 30}})

        assert _listed(rest_api) == [THEIRS_OLD]
        response = rest_api.put(f'/objects/{THEIRS_OLD}', json=_body(THEIRS_OLD, ADMIN_ID), **_user())

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert _listed(rest_api) == []

    def test_never_edited_is_empty(self, rest_api, db: Any) -> None:
        """No editor yet"""
        _scope(db, {'field': 'editor_id', 'op': 'is_empty'})

        assert _listed(rest_api) == [MINE_OLD]


class TestTheTimes:
    """Creation time and a Type date against the evaluation instant"""

    def test_created_in_the_last_week(self, rest_api, db: Any) -> None:
        """A relative date - day-granular"""
        _scope(db, {'field': 'creation_time', 'op': 'gte', 'value': {'days_ago': 7}})

        assert _listed(rest_api) == [MINE_NEW, THEIRS_NEW]

    def test_overdue_by_now(self, rest_api, db: Any) -> None:
        """A Type date field before the instant"""
        _scope(db, {'field': 'due', 'op': 'lt', 'value': NOW_TOKEN})

        assert _listed(rest_api) == [MINE_OLD, THEIRS_NEW]

    def test_created_between_a_day_and_now(self, rest_api, db: Any) -> None:
        """Both bounds, mixed"""
        _scope(db, {'field': 'creation_time', 'op': 'between',
                    'value': [(NOW - timedelta(days=90)).strftime('%Y-%m-%d'), NOW_TOKEN]})

        assert _listed(rest_api) == [MINE_NEW, MINE_OLD, THEIRS_NEW, THEIRS_OLD]


class TestTheAssignmentRoutes:
    """As the administrator"""

    def test_the_conditions_are_stored_as_sent(self, rest_api, db: Any) -> None:
        """Ids cast, tokens and dates kept, the list canonical"""
        response = rest_api.post('/access/assignments', json={'group_id': GROUP_ID, 'role_id': ROLE_ID, 'scope': [
            {'field': 'last_edit_time', 'op': 'lt', 'value': NOW_TOKEN},
            {'field': 'author_id', 'op': 'in', 'value': ['5']},
            {'field': 'editor_id', 'op': 'equals', 'value': {'user': 'me'}}]})

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        assert db[CmdbAccessAssignment.COLLECTION].find_one({'public_id': response.get_json()['result_id']})[
            'scope'] == [{'field': 'author_id', 'op': 'in', 'value': [5]},
                         {'field': 'editor_id', 'op': 'equals', 'value': {'user': 'me'}},
                         {'field': 'last_edit_time', 'op': 'lt', 'value': NOW_TOKEN}]

    def test_every_problem_is_one_400(self, rest_api, db: Any) -> None:
        """Now by equality, me on a Type field - nothing stored"""
        response = rest_api.post('/access/assignments', json={'group_id': GROUP_ID, 'role_id': ROLE_ID, 'scope': [
            {'field': 'creation_time', 'op': 'equals', 'value': NOW_TOKEN},
            {'field': 'host', 'op': 'equals', 'value': {'user': 'me'}}]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        message: str = response.get_json()['message']
        assert ScopeMessage.NOW_NOT_FOR_OPERATOR.value.format(field='creation_time', token=NOW_TOKEN) in message
        assert ScopeMessage.ME_NOT_FOR_FIELD.value.format(field='host') in message
        assert db[CmdbAccessAssignment.COLLECTION].count_documents({'group_id': GROUP_ID}) == 0

    def test_a_user_token_is_refused_with_its_own_rule(self, rest_api, db: Any) -> None:
        """me inside a list, me in contains - each named with the token's own operators; nothing stored"""
        response = rest_api.post('/access/assignments', json={'group_id': GROUP_ID, 'role_id': ROLE_ID, 'scope': [
            {'field': 'author_id', 'op': 'in', 'value': [{'user': 'me'}, 1]},
            {'field': 'editor_id', 'op': 'contains', 'value': {'user': 'me'}}]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        message: str = response.get_json()['message']
        assert ScopeMessage.TOKEN_IN_LIST.value.format(position=1, token='me') in message
        assert ScopeMessage.ME_NOT_FOR_OPERATOR.value.format(position=2) in message
        assert "'contains'" not in message.split('Condition 2:')[1]
        assert db[CmdbAccessAssignment.COLLECTION].count_documents({'group_id': GROUP_ID}) == 0

    def test_the_simulation_counts_by_the_objects_keys(self, rest_api) -> None:
        """The objects created in the last week"""
        response = rest_api.post('/access/assignments/simulate', json={
            'group_id': GROUP_ID, 'role_id': ROLE_ID,
            'scope': [{'field': 'creation_time', 'op': 'gte', 'value': {'days_ago': 7}}]})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json()['result']['total'] == 2

    def test_the_catalogue_lists_the_keys(self, rest_api) -> None:
        """With their labels, and the date token"""
        catalogue = rest_api.get('/access/scope_catalogue').get_json()['result']

        assert [(key['name'], key['label']) for key in catalogue['object_keys']] == [
            ('author_id', 'Author'), ('editor_id', 'Last editor'), ('creation_time', 'Created'),
            ('last_edit_time', 'Last edited')]
        assert catalogue['date_tokens'] == [NOW_TOKEN]
