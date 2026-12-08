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
Deny by default through the real routes

Two Types with an object each; a user group with the object rights and no assignment. Pinned as the group's user: a
Type no assignment of theirs names is invisible - empty lists, a 403 on the single object and the Type; one view
assignment opens exactly its Type for viewing, nothing else. As the administrator, with no assignment at all: every
object, the explanation's ``administrator`` step. The access-rule writes: no confirmation flag, no lock refusal - the
first assignment and the removal of the last one just pass; an assignment for the administrator group is a 400 (the
simulation too); the assignment usage route is gone; the role usage, the group usage, the simulation and the group
explanation carry no restricted / locked / opened key
"""
import json
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine import ExplainStep
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import ASSIGNMENT_CONFIRM_WORD, CONFIRM_PARAM
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 97901
USER_ID: int = 97911
SERVER_TYPE, ROUTER_TYPE = 97921, 97922
SERVER_OBJECT, ROUTER_OBJECT = 97931, 97932
VIEW_ROLE: int = 97941
VIEW_ASSIGNMENT: int = 97951
ADMIN_ID: int = 1
TYPE_IDS: list[int] = [SERVER_TYPE, ROUTER_TYPE]
OBJECT_IDS: list[int] = [SERVER_OBJECT, ROUTER_OBJECT]
GROUP_RIGHTS: list[str] = ['base.framework.*', 'base.access.view']
LOCKED_KEYS: set[str] = {'locked_type_ids', 'opened_type_ids'}


def _type(public_id: int) -> dict[str, Any]:
    """A stored Type with one text field"""
    return {'public_id': public_id, 'name': f'deny-{public_id}', 'label': f'Deny {public_id}', 'author_id': ADMIN_ID,
            'active': True, 'version': '1.0.0', 'global_template_ids': [],
            'fields': [{'type': 'text', 'name': 'host', 'label': 'Host'}],
            'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']},
                            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['host']}]}}


def _object(public_id: int, type_id: int) -> dict[str, Any]:
    """A stored object of a Type"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': ADMIN_ID, 'version': '1.0.0',
            'multi_data_sections': [], 'fields': [{'name': 'host', 'value': f'h{public_id}', 'type': 'text'}]}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The group and its user, both Types with an object each, the view role on servers - no assignment"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': 'deny-default', 'label': 'G',
                                                   'rights': GROUP_RIGHTS})
    database[CmdbUser.COLLECTION].insert_one({'public_id': USER_ID, 'user_name': 'deny-default', 'active': True,
                                              'group_ids': [GROUP_ID]})
    database[CmdbType.COLLECTION].insert_many([_type(type_id) for type_id in TYPE_IDS])
    database[CmdbObject.COLLECTION].insert_many([_object(SERVER_OBJECT, SERVER_TYPE),
                                                 _object(ROUTER_OBJECT, ROUTER_TYPE)])
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': VIEW_ROLE, 'name': 'deny-view', 'description': '', 'types': [SERVER_TYPE], 'operations': ['view'],
        'write_regular_fields': False, 'field_classes': []})

    yield database

    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})
    database[CmdbUser.COLLECTION].delete_many({'public_id': USER_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': TYPE_IDS}})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})


def _assign(db: Any) -> None:
    """The group's view assignment on servers"""
    db[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': VIEW_ASSIGNMENT, 'group_id': GROUP_ID,
                                                    'role_id': VIEW_ROLE, 'scope': '*', 'description': ''})


def _user() -> dict[str, Any]:
    """The request kwargs sending it as the group's user"""
    return {'user': CmdbUser(public_id=USER_ID, user_name='deny-default', active=True, group_ids=[GROUP_ID])}


def _listed(rest_api: Any, **kwargs: Any) -> list[int]:
    """The ids GET /objects/ answers for both Types"""
    response = rest_api.get('/objects/', query_string={'filter': json.dumps({'type_id': {'$in': TYPE_IDS}}),
                                                       'view': 'native', 'limit': 0}, **kwargs)
    assert response.status_code == HTTPStatus.OK, response.get_json()

    return sorted(document['public_id'] for document in response.get_json()['results'])


class TestAUserWithoutAssignment:
    """Nothing is granted, so nothing is seen"""

    def test_no_object_is_listed(self, rest_api) -> None:
        """Both Types are invisible"""
        assert not _listed(rest_api, **_user())

    @pytest.mark.parametrize('path', [f'/objects/{SERVER_OBJECT}', f'/types/{SERVER_TYPE}'],
                             ids=['object', 'type'])
    def test_a_single_read_is_a_403(self, rest_api, path: str) -> None:
        """The object and its Type"""
        assert rest_api.get(path, **_user()).status_code == HTTPStatus.FORBIDDEN

    def test_another_groups_assignment_grants_nothing(self, rest_api, db: Any) -> None:
        """Before, any assignment naming a Type restricted it for everyone - now it simply grants its own group"""
        db[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': VIEW_ASSIGNMENT, 'group_id': ADMIN_GROUP_ID + 1,
                                                        'role_id': VIEW_ROLE, 'scope': '*', 'description': ''})

        assert not _listed(rest_api, **_user())


class TestOneAssignment:
    """A view assignment on servers opens exactly that"""

    def test_only_its_type_is_listed(self, rest_api, db: Any) -> None:
        """The router stays invisible"""
        _assign(db)

        assert _listed(rest_api, **_user()) == [SERVER_OBJECT]
        assert rest_api.get(f'/objects/{ROUTER_OBJECT}', **_user()).status_code == HTTPStatus.FORBIDDEN

    def test_only_its_operation(self, rest_api, db: Any) -> None:
        """Viewed, not deleted"""
        _assign(db)

        assert rest_api.get(f'/objects/{SERVER_OBJECT}', **_user()).status_code == HTTPStatus.OK
        assert rest_api.delete(f'/objects/{SERVER_OBJECT}', **_user()).status_code == HTTPStatus.FORBIDDEN
        assert db[CmdbObject.COLLECTION].count_documents({'public_id': SERVER_OBJECT}) == 1


class TestTheAdministrator:
    """Every access without any assignment"""

    def test_every_object_is_listed(self, rest_api) -> None:
        """No assignment is stored at all"""
        assert _listed(rest_api) == OBJECT_IDS

    def test_the_explanation_names_the_administrator_step(self, rest_api) -> None:
        """Every operation allowed by it, no assignment named"""
        response = rest_api.get('/access/explain', query_string={'user_id': ADMIN_ID, 'object_id': ROUTER_OBJECT})
        assert response.status_code == HTTPStatus.OK, response.get_json()

        operations: list[dict[str, Any]] = response.get_json()['result']['operations']
        assert {row['step'] for row in operations} == {ExplainStep.ADMINISTRATOR.value}
        assert all(row['allowed'] for row in operations)

    def test_the_group_explanation_carries_no_restricted_flag(self, rest_api) -> None:
        """The administrator group's row is all administrator"""
        response = rest_api.get(f'/access/objects/{ROUTER_OBJECT}/explain')
        assert response.status_code == HTTPStatus.OK, response.get_json()

        result: dict[str, Any] = response.get_json()['result']
        admin_row: dict[str, Any] = next(row for row in result['groups'] if row['group_id'] == ADMIN_GROUP_ID)
        assert 'restricted' not in result
        assert {row['step'] for row in admin_row['operations']} == {ExplainStep.ADMINISTRATOR.value}


class TestTheAccessRuleWrites:
    """No confirmation, no lock refusal, no assignment for the administrators"""

    def test_the_first_assignment_and_the_removal_of_the_last_pass(self, rest_api, db: Any) -> None:
        """No confirmation needed: a delete may leave a Type readable by no group - administrators still see it"""
        created = rest_api.post('/access/assignments', json={'group_id': GROUP_ID, 'role_id': VIEW_ROLE, 'scope': '*'})
        assert created.status_code == HTTPStatus.CREATED, created.get_json()
        public_id: int = created.get_json()['result_id']

        deleted = rest_api.delete(f'/access/assignments/{public_id}',
                                  query_string={CONFIRM_PARAM: ASSIGNMENT_CONFIRM_WORD})
        assert deleted.status_code == HTTPStatus.ACCEPTED, deleted.get_json()
        assert db[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0

    @pytest.mark.parametrize('path', ['/access/assignments', '/access/assignments/simulate'],
                             ids=['create', 'simulate'])
    def test_an_assignment_for_the_administrators_is_a_400(self, rest_api, db: Any, path: str) -> None:
        """They hold every access without one"""
        response = rest_api.post(path, json={'group_id': ADMIN_GROUP_ID, 'role_id': VIEW_ROLE, 'scope': '*'})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert AccessRuleMessage.ADMINISTRATOR_GROUP.value.format(group_id=ADMIN_GROUP_ID) in \
            response.get_json()['message']
        assert db[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0

    def test_an_update_to_the_administrators_is_a_400(self, rest_api, db: Any) -> None:
        """Sending the administrator group as the new group"""
        _assign(db)

        response = rest_api.put(f'/access/assignments/{VIEW_ASSIGNMENT}', json={'group_id': ADMIN_GROUP_ID})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert db[CmdbAccessAssignment.COLLECTION].find_one({'public_id': VIEW_ASSIGNMENT})['group_id'] == GROUP_ID

    def test_the_assignment_usage_route_is_gone(self, rest_api, db: Any) -> None:
        """It only answered the locked and opened Types"""
        _assign(db)

        assert rest_api.get(f'/access/assignments/{VIEW_ASSIGNMENT}/usage').status_code == HTTPStatus.NOT_FOUND

    def test_the_usage_answers_name_no_locked_or_opened_types(self, rest_api, db: Any) -> None:
        """The role's usage lists its assignments, the group's its assignments - nothing else of the access rules"""
        _assign(db)

        role = rest_api.get(f'/access/scope_roles/{VIEW_ROLE}/usage').get_json()['result']
        group = rest_api.get(f'/groups/{GROUP_ID}/usage').get_json()['result']

        assert [row['public_id'] for row in role['assignments']] == [VIEW_ASSIGNMENT]
        assert not LOCKED_KEYS & set(role)
        assert group['assignment_ids'] == [VIEW_ASSIGNMENT]
        assert not LOCKED_KEYS & set(group) and group['blocks_delete'] is False

    def test_the_simulation_names_no_restricted_types(self, rest_api) -> None:
        """No key, no warning about Types every other group loses"""
        response = rest_api.post('/access/assignments/simulate',
                                 json={'group_id': GROUP_ID, 'role_id': VIEW_ROLE, 'scope': '*'})
        assert response.status_code == HTTPStatus.OK, response.get_json()

        result: dict[str, Any] = response.get_json()['result']
        assert 'newly_restricted_types' not in result
        assert result['total'] == 1
