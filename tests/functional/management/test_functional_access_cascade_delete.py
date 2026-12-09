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
Functional tests: the confirmed, cascading deletes of the access rules

A Type with a field carrying a class; a view role and an edit role on it, each assigned to a group; editors holding
only one kind's edit right. Pinned over HTTP: every delete needs ``?confirm=`` - the name, case included, or the word
for an assignment - and a refused one changes nothing; a scope role takes its assignments along (the assignment right
asked, the lock guard judging them), a field class leaves its roles and fields (the role and field rights asked, and
every field it frees judged on the caller's reach like a Field Protection update); each cascade writes one history
entry per changed document, and a failing delete puts everything back
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import FieldClassesManager, ScopeRolesManager
from cmdb.models.access_model import (
    CmdbAccessAssignment,
    CmdbAccessHistory,
    CmdbFieldClass,
    CmdbScopeRole,
)
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    ASSIGNMENT_CONFIRM_WORD,
    CONFIRM_PARAM,
)
# -------------------------------------------------------------------------------------------------------------------- #

CLASSES_URL: str = '/access/field_classes'
ROLES_URL: str = '/access/scope_roles'
ASSIGNMENTS_URL: str = '/access/assignments'
TYPE_ID: int = 96601
CLASS_ID: int = 96602
VIEW_ROLE, EDIT_ROLE, ADMIN_ROLE = 96603, 96604, 96605
VIEWERS, EDITORS = 96606, 96607
VIEW_ASSIGNMENT, EDIT_ASSIGNMENT, ADMIN_ASSIGNMENT = 96608, 96609, 96610
CLASS_EDITORS, ROLE_EDITORS = 96611, 96612
CLASS_EDITOR, ROLE_EDITOR = 96613, 96614
CLASS_NAME: str = 'audit'
VIEW_ROLE_NAME: str = 'cascade-view'
EDIT_ROLE_NAME: str = 'cascade-edit'
EDITOR_GROUPS: list[tuple[int, int, list[str]]] = [
    (CLASS_EDITORS, CLASS_EDITOR, ['base.access.view', 'base.access.fieldclass.edit']),
    (ROLE_EDITORS, ROLE_EDITOR, ['base.access.view', 'base.access.scoperole.edit']),
]


def _role(public_id: int, name: str, operations: list[str], classes: list[str]) -> dict[str, Any]:
    """A stored scope role on the Type"""
    return {'public_id': public_id, 'name': name, 'description': '', 'types': [TYPE_ID], 'operations': operations,
            'write_regular_fields': True, 'field_classes': classes}


def _assignment(public_id: int, group_id: int, role_id: int) -> dict[str, Any]:
    """A stored unconditional assignment"""
    return {'public_id': public_id, 'group_id': group_id, 'role_id': role_id, 'scope': '*', 'description': ''}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Type, the class, the roles, the groups and their assignments, the editors; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': 'cascade-type', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'host', 'label': 'Host'},
                   {'type': 'text', 'name': 'iso', 'label': 'ISO', 'protection': CLASS_NAME}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['host', 'iso']}]},
        'acl': {'activated': False, 'groups': {'includes': {}}}})
    database[CmdbFieldClass.COLLECTION].insert_one({'public_id': CLASS_ID, 'name': CLASS_NAME,
                                                    'description': ''})
    database[CmdbScopeRole.COLLECTION].insert_many([
        _role(VIEW_ROLE, VIEW_ROLE_NAME, ['view'], [CLASS_NAME]), _role(EDIT_ROLE, EDIT_ROLE_NAME, ['edit'], []),
        _role(ADMIN_ROLE, 'cascade-admin', ['view', 'create', 'edit', 'delete'], [CLASS_NAME])])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        _assignment(VIEW_ASSIGNMENT, VIEWERS, VIEW_ROLE), _assignment(EDIT_ASSIGNMENT, EDITORS, EDIT_ROLE),
        _assignment(ADMIN_ASSIGNMENT, ADMIN_GROUP_ID, ADMIN_ROLE)])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group_id, 'name': f'cascade-{group_id}', 'label': 'G', 'rights': rights}
        for group_id, _, rights in EDITOR_GROUPS] + [
        {'public_id': group_id, 'name': f'cascade-{group_id}', 'label': 'G', 'rights': []}
        for group_id in (VIEWERS, EDITORS)])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'cascade-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)} for group_id, user_id, _ in EDITOR_GROUPS])

    yield database

    for collection in (CmdbAccessAssignment, CmdbScopeRole, CmdbFieldClass, CmdbAccessHistory):
        database[collection.COLLECTION].delete_many({})

    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [CLASS_EDITORS, ROLE_EDITORS, VIEWERS,
                                                                          EDITORS]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [CLASS_EDITOR, ROLE_EDITOR]}})


def _as(group_id: int, user_id: int) -> dict[str, Any]:
    """The client keywords of a group's member"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'cascade-{user_id}', active=True, group_ids=[group_id])}


def _assignment_ids(db: Any) -> list[int]:
    """The stored assignments"""
    return sorted(document['public_id'] for document in db[CmdbAccessAssignment.COLLECTION].find())


def _iso_class(db: Any) -> Any:
    """The class the Type's iso field carries"""
    return next(field for field in db[CmdbType.COLLECTION].find_one({'public_id': TYPE_ID})['fields']
                if field['name'] == 'iso').get('protection')


def _role_classes(db: Any) -> list[list[str]]:
    """The classes of the view and the admin role"""
    return [role['field_classes'] for role in db[CmdbScopeRole.COLLECTION].find(
        {'public_id': {'$in': [VIEW_ROLE, ADMIN_ROLE]}}, sort=[('public_id', 1)])]


def _message(response: Any) -> str:
    """A refusal's message"""
    return response.get_json()['message']


class TestTheConfirmation:
    """Every delete needs its text - exactly"""

    @pytest.mark.parametrize('url, text', [
        (f'{CLASSES_URL}/{CLASS_ID}', None), (f'{CLASSES_URL}/{CLASS_ID}', CLASS_NAME.upper()),
        (f'{ROLES_URL}/{EDIT_ROLE}', None), (f'{ROLES_URL}/{EDIT_ROLE}', VIEW_ROLE_NAME),
        (f'{ASSIGNMENTS_URL}/{EDIT_ASSIGNMENT}', None), (f'{ASSIGNMENTS_URL}/{EDIT_ASSIGNMENT}', 'delete'),
    ], ids=['class-none', 'class-case', 'role-none', 'role-other-name', 'assignment-none', 'assignment-case'])
    def test_a_missing_or_wrong_text_is_refused_and_changes_nothing(self, rest_api, db: Any, url: str,
                                                                    text: str | None) -> None:
        """400 telling what to send - never the name itself; every document stays"""
        query: dict[str, str] = {CONFIRM_PARAM: text} if text is not None else {}
        response = rest_api.delete(url, query_string=query)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert CONFIRM_PARAM in _message(response)
        assert _assignment_ids(db) == [VIEW_ASSIGNMENT, EDIT_ASSIGNMENT, ADMIN_ASSIGNMENT]
        assert db[CmdbScopeRole.COLLECTION].count_documents({}) == 3
        assert (_iso_class(db), db[CmdbFieldClass.COLLECTION].count_documents({})) == (CLASS_NAME, 1)

    def test_the_name_message_does_not_reveal_the_name(self, rest_api) -> None:
        """It says what kind of text, not which"""
        assert CLASS_NAME not in _message(rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}'))

    def test_an_assignment_with_the_word_is_deleted(self, rest_api, db: Any) -> None:
        """The fixed word"""
        response = rest_api.delete(f'{ASSIGNMENTS_URL}/{EDIT_ASSIGNMENT}',
                                   query_string={CONFIRM_PARAM: ASSIGNMENT_CONFIRM_WORD})

        assert response.status_code == HTTPStatus.ACCEPTED
        assert _assignment_ids(db) == [VIEW_ASSIGNMENT, ADMIN_ASSIGNMENT]


class TestTheScopeRoleCascade:
    """A role takes its assignments along"""

    def test_the_role_and_its_assignments_go_with_one_entry_each(self, rest_api, db: Any) -> None:
        """The answer names them; the history records the role and the assignment, the cascade by its source"""
        response = rest_api.delete(f'{ROLES_URL}/{EDIT_ROLE}', query_string={CONFIRM_PARAM: EDIT_ROLE_NAME})

        assert (response.status_code, response.get_json()['deleted_assignment_ids']) == (HTTPStatus.ACCEPTED,
                                                                                         [EDIT_ASSIGNMENT])
        assert _assignment_ids(db) == [VIEW_ASSIGNMENT, ADMIN_ASSIGNMENT]
        assert sorted((entry['kind'], entry['source'], entry['document_id']) for entry in db[
            CmdbAccessHistory.COLLECTION].find({'action': 'delete'})) == [
            ('assignment', 'scope_role_delete', EDIT_ASSIGNMENT), ('scope_role', 'route', EDIT_ROLE)]

    def test_a_role_without_assignments_answers_none(self, rest_api, db: Any) -> None:
        """No cascade, no key"""
        db[CmdbAccessAssignment.COLLECTION].delete_one({'public_id': EDIT_ASSIGNMENT})
        response = rest_api.delete(f'{ROLES_URL}/{EDIT_ROLE}', query_string={CONFIRM_PARAM: EDIT_ROLE_NAME})

        assert response.status_code == HTTPStatus.ACCEPTED
        assert 'deleted_assignment_ids' not in response.get_json()

    def test_the_assignment_right_is_asked(self, rest_api, db: Any) -> None:
        """A role editor without base.access.assignment.edit: 403 naming it, nothing deleted"""
        response = rest_api.delete(f'{ROLES_URL}/{EDIT_ROLE}', query_string={CONFIRM_PARAM: EDIT_ROLE_NAME},
                                   **_as(ROLE_EDITORS, ROLE_EDITOR))

        assert (response.status_code, 'base.access.assignment.edit' in _message(response)) == (
            HTTPStatus.FORBIDDEN, True)
        assert db[CmdbScopeRole.COLLECTION].count_documents({'public_id': EDIT_ROLE}) == 1
        assert _assignment_ids(db) == [VIEW_ASSIGNMENT, EDIT_ASSIGNMENT, ADMIN_ASSIGNMENT]

    def test_a_role_editor_deletes_a_role_nobody_holds(self, rest_api, db: Any) -> None:
        """Nothing goes along - the role right is enough"""
        db[CmdbAccessAssignment.COLLECTION].delete_one({'public_id': EDIT_ASSIGNMENT})

        assert rest_api.delete(f'{ROLES_URL}/{EDIT_ROLE}', query_string={CONFIRM_PARAM: EDIT_ROLE_NAME},
                               **_as(ROLE_EDITORS, ROLE_EDITOR)).status_code == HTTPStatus.ACCEPTED

    def test_a_cascade_taking_the_last_view_is_not_refused(self, rest_api, db: Any) -> None:
        """No lock guard: the Type is simply left to the administrators"""
        db[CmdbAccessAssignment.COLLECTION].delete_one({'public_id': ADMIN_ASSIGNMENT})
        response = rest_api.delete(f'{ROLES_URL}/{VIEW_ROLE}', query_string={CONFIRM_PARAM: VIEW_ROLE_NAME})

        assert response.status_code == HTTPStatus.ACCEPTED, _message(response)
        assert _assignment_ids(db) == [EDIT_ASSIGNMENT]

    def test_the_usage_names_the_assignments_only(self, rest_api, db: Any) -> None:
        """What the confirmation box shows"""
        db[CmdbAccessAssignment.COLLECTION].delete_one({'public_id': ADMIN_ASSIGNMENT})
        usage: dict[str, Any] = rest_api.get(f'{ROLES_URL}/{VIEW_ROLE}/usage').get_json()['result']

        assert list(usage) == ['assignments']
        assert [item['public_id'] for item in usage['assignments']] == [VIEW_ASSIGNMENT]

    def test_a_failing_delete_puts_the_assignments_back(self, rest_api, db: Any,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
        """The role's own delete fails after the cascade: 500, the assignments and their history undone"""
        def _down(*_args: Any) -> bool:
            raise RuntimeError('down')

        monkeypatch.setattr(ScopeRolesManager, 'delete_item', _down)
        response = rest_api.delete(f'{ROLES_URL}/{EDIT_ROLE}', query_string={CONFIRM_PARAM: EDIT_ROLE_NAME})

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert _assignment_ids(db) == [VIEW_ASSIGNMENT, EDIT_ASSIGNMENT, ADMIN_ASSIGNMENT]
        assert db[CmdbAccessHistory.COLLECTION].count_documents({}) == 0


class TestTheFieldClassCascade:
    """A class leaves its roles and its fields"""

    def test_the_roles_lose_it_and_the_field_becomes_regular(self, rest_api, db: Any) -> None:
        """Both answered; one entry per role and per field"""
        response = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME})
        answer: dict[str, Any] = response.get_json()

        assert response.status_code == HTTPStatus.ACCEPTED
        assert (answer['changed_role_ids'], answer['changed_fields']) == (
            [VIEW_ROLE, ADMIN_ROLE], [{'source': 'type', 'source_id': TYPE_ID, 'name': 'iso'}])
        assert (_role_classes(db), _iso_class(db)) == ([[], []], None)
        assert sorted((entry['kind'], entry['source']) for entry in db[CmdbAccessHistory.COLLECTION].find()) == [
            ('field_class', 'route'), ('field_protection', 'field_class_delete'),
            ('scope_role', 'field_class_delete'), ('scope_role', 'field_class_delete')]

    def test_an_unreferenced_class_answers_no_cascade(self, rest_api, db: Any) -> None:
        """Neither key"""
        db[CmdbScopeRole.COLLECTION].update_many({}, {'$set': {'field_classes': []}})
        db[CmdbType.COLLECTION].update_one({'public_id': TYPE_ID}, {'$unset': {'fields.1.protection': ''}})
        answer: dict[str, Any] = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}',
                                                 query_string={CONFIRM_PARAM: CLASS_NAME}).get_json()

        assert not {'changed_role_ids', 'changed_fields'} & set(answer)

    @pytest.mark.parametrize('roles_grant, fields_carry, right', [
        (True, False, 'base.access.scoperole.edit'), (False, True, 'base.access.field.edit'),
    ], ids=['roles', 'fields'])
    def test_each_touched_kind_asks_its_right(self, rest_api, db: Any, roles_grant: bool, fields_carry: bool,
                                              right: str) -> None:
        """A class editor alone: 403 naming the missing right, nothing changed"""
        if not roles_grant:
            db[CmdbScopeRole.COLLECTION].update_many({}, {'$set': {'field_classes': []}})

        if not fields_carry:
            db[CmdbType.COLLECTION].update_one({'public_id': TYPE_ID}, {'$unset': {'fields.1.protection': ''}})

        response = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME},
                                   **_as(CLASS_EDITORS, CLASS_EDITOR))

        assert (response.status_code, right in _message(response)) == (HTTPStatus.FORBIDDEN, True)
        assert db[CmdbFieldClass.COLLECTION].count_documents({}) == 1

    def test_a_class_editor_deletes_an_unreferenced_class(self, rest_api, db: Any) -> None:
        """Nothing else changes - the class right is enough"""
        db[CmdbScopeRole.COLLECTION].update_many({}, {'$set': {'field_classes': []}})
        db[CmdbType.COLLECTION].update_one({'public_id': TYPE_ID}, {'$unset': {'fields.1.protection': ''}})

        assert rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME},
                               **_as(CLASS_EDITORS, CLASS_EDITOR)).status_code == HTTPStatus.ACCEPTED

    def test_a_field_beyond_the_caller_s_reach_refuses_the_delete(self, rest_api, db: Any) -> None:
        """A class editor holding the field right but writing nothing on the Type: 403 naming the field, nothing
        changed - the delete would make the field writable to every role writing regular fields"""
        db[CmdbScopeRole.COLLECTION].update_many({}, {'$set': {'field_classes': []}})
        db[CmdbUserGroup.COLLECTION].update_one({'public_id': CLASS_EDITORS},
                                                {'$push': {'rights': 'base.access.field.edit'}})
        response = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME},
                                   **_as(CLASS_EDITORS, CLASS_EDITOR))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert "'iso'" in _message(response) and str(TYPE_ID) in _message(response)
        assert (db[CmdbFieldClass.COLLECTION].count_documents({}), _iso_class(db)) == (1, CLASS_NAME)

    def test_a_caller_writing_the_field_both_ways_deletes_the_class(self, rest_api, db: Any) -> None:
        """The class editors edit the Type under the class and as regular fields: the field is freed"""
        db[CmdbScopeRole.COLLECTION].update_many({}, {'$set': {'field_classes': []}})
        db[CmdbUserGroup.COLLECTION].update_one({'public_id': CLASS_EDITORS},
                                                {'$push': {'rights': 'base.access.field.edit'}})
        db[CmdbScopeRole.COLLECTION].update_one({'public_id': EDIT_ROLE}, {'$set': {'field_classes': [CLASS_NAME]}})
        db[CmdbAccessAssignment.COLLECTION].update_one({'public_id': EDIT_ASSIGNMENT},
                                                       {'$set': {'group_id': CLASS_EDITORS}})
        db[CmdbUserGroup.COLLECTION].update_one({'public_id': CLASS_EDITORS},
                                                {'$push': {'rights': 'base.access.scoperole.edit'}})
        response = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME},
                                   **_as(CLASS_EDITORS, CLASS_EDITOR))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert _iso_class(db) is None

    def test_a_failing_delete_puts_the_roles_and_the_field_back(self, rest_api, db: Any,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
        """The class's own delete fails after the cascade: 500, roles, field and history as before"""
        def _down(*_args: Any) -> bool:
            raise RuntimeError('down')

        monkeypatch.setattr(FieldClassesManager, 'delete_item', _down)
        response = rest_api.delete(f'{CLASSES_URL}/{CLASS_ID}', query_string={CONFIRM_PARAM: CLASS_NAME})

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert (_role_classes(db), _iso_class(db)) == ([[CLASS_NAME], [CLASS_NAME]], CLASS_NAME)
        assert db[CmdbAccessHistory.COLLECTION].count_documents({}) == 0
