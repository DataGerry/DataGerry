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
The permission matrix: every group kind x operation x field kind x Type state, through the
real object routes - and the explain route agreeing in every cell

Groups: a viewer (view), an editor (every operation, regular fields) and an auditor (view + edit, only the
``compliance`` class). Type states: open (no role names the Type), unconditional (``*``), conditional with the
condition met, conditional with it not met (one Type, two objects: ``host`` starts with ``srv`` or not), and an inactive
Type (``*``). Field kinds: a regular field, a field of the class ``compliance`` and a ``system`` field.

Every cell sends the request as a member of the group - ``GET`` / ``DELETE /objects/<id>``, the bulk
``DELETE /objects/delete/<ids>``, ``POST /objects/`` with
the field filled, ``PATCH /objects/<id>`` changing the field - and asks ``GET /access/explain`` for the same user and
object. The route's answer (allowed: 2xx, refused: 403) must equal the pinned table and the explain's verdict: the
operation allowed, and for a create / edit the field's access ``write``. Every write is undone after its cell
"""
from collections.abc import Iterator
from datetime import datetime, timezone
from enum import Enum
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbFieldClass, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser

# ------------------------------------------------------ CONSTANTS --------------------------------------------------- #

OPEN_TYPE, UNCONDITIONAL_TYPE, CONDITIONAL_TYPE, INACTIVE_TYPE = 96201, 96202, 96203, 96204
TYPE_IDS: list[int] = [OPEN_TYPE, UNCONDITIONAL_TYPE, CONDITIONAL_TYPE, INACTIVE_TYPE]
CLASS_ID: int = 96211
FIRST_ROLE_ID: int = 96221
FIRST_ASSIGNMENT_ID: int = 96241
FIRST_OBJECT_ID: int = 96261
COMPLIANCE: str = 'compliance'
SYSTEM: str = 'system'
HOST, AUDIT_NOTE, STAMP = 'host', 'audit_note', 'stamp'
MATCHING_PREFIX: str = 'srv'
CONDITION: list[dict[str, Any]] = [{'field': HOST, 'op': 'starts_with', 'value': MATCHING_PREFIX}]
OBJECT_RIGHTS: list[str] = ['base.framework.object.*']
EVERY_OPERATION: list[str] = ['view', 'create', 'edit', 'delete']
WRITE_ACCESS: str = 'write'
ALLOWED_STATUSES: frozenset[int] = frozenset({HTTPStatus.OK, HTTPStatus.CREATED, HTTPStatus.ACCEPTED})


class Group(Enum):
    """The group kinds - (group id, user id, operations, regular fields, field classes)"""
    VIEWER = (96231, 96236, ['view'], False, [])
    EDITOR = (96232, 96237, EVERY_OPERATION, True, [])
    AUDITOR = (96233, 96238, ['view', 'edit'], False, [COMPLIANCE])


class State(Enum):
    """The Type states - (Type, the object's host)"""
    OPEN = (OPEN_TYPE, 'srv-open')
    UNCONDITIONAL = (UNCONDITIONAL_TYPE, 'srv-plain')
    CONDITION_MET = (CONDITIONAL_TYPE, 'srv-match')
    CONDITION_NOT_MET = (CONDITIONAL_TYPE, 'db-nomatch')
    INACTIVE = (INACTIVE_TYPE, 'srv-inactive')


OBJECT_IDS: dict[State, int] = {state: FIRST_OBJECT_ID + index for index, state in enumerate(State)}
FIELDS: list[dict[str, Any]] = [
    {'type': 'text', 'name': HOST, 'label': 'Host'},
    {'type': 'text', 'name': AUDIT_NOTE, 'label': 'Audit note', 'protection': COMPLIANCE},
    {'type': 'text', 'name': STAMP, 'label': 'Stamp', 'protection': SYSTEM},
]

# The pinned matrix: per group, state and cell ('view', 'delete', '<create|edit>:<field>') whether it is allowed.
# Read it as the access rules' contract: an open Type is everyone's (only the system field is the server's), a role
# grants its operations, an edit / create writes only the fields the role may write, a condition decides per object,
# an inactive Type takes no writes
WRITE_CELLS: list[str] = [f'{operation}:{name}' for operation in ('create', 'edit') for name in (HOST, AUDIT_NOTE,
                                                                                               STAMP)]
BULK_DELETE: str = 'delete many'
CELLS: list[str] = ['view', 'delete', BULK_DELETE, *WRITE_CELLS]


def _row(view: bool, delete: bool, writes: dict[str, bool]) -> dict[str, bool]:
    """One pinned row"""
    return {'view': view, 'delete': delete, BULK_DELETE: delete,
            **{cell: writes.get(cell, False) for cell in WRITE_CELLS}}


_OPEN_ROW: dict[str, bool] = _row(True, True, {'create:host': True, 'create:audit_note': True, 'edit:host': True,
                                              'edit:audit_note': True})
_EDITOR_ROW: dict[str, bool] = _row(True, True, {'create:host': True, 'edit:host': True})
_AUDITOR_ROW: dict[str, bool] = _row(True, False, {'edit:audit_note': True})
_VIEWER_ROW: dict[str, bool] = _row(True, False, {})
_NOTHING: dict[str, bool] = _row(False, False, {})

EXPECTED: dict[tuple[Group, State], dict[str, bool]] = {
    **{(group, State.OPEN): _OPEN_ROW for group in Group},
    **{(Group.EDITOR, state): _EDITOR_ROW for state in (State.UNCONDITIONAL, State.CONDITION_MET)},
    **{(Group.AUDITOR, state): _AUDITOR_ROW for state in (State.UNCONDITIONAL, State.CONDITION_MET)},
    **{(Group.VIEWER, state): _VIEWER_ROW for state in (State.UNCONDITIONAL, State.CONDITION_MET)},
    **{(group, State.CONDITION_NOT_MET): _NOTHING for group in Group},
    (Group.EDITOR, State.INACTIVE): _row(True, False, {}),
    (Group.AUDITOR, State.INACTIVE): _row(True, False, {}),
    (Group.VIEWER, State.INACTIVE): _VIEWER_ROW,
}

# ------------------------------------------------------- SEEDS ------------------------------------------------------ #

def _type(type_id: int, active: bool = True) -> dict[str, Any]:
    """A Type with the three fields in one section"""
    return {'public_id': type_id, 'name': f'matrix-{type_id}', 'label': 'T', 'author_id': 1, 'active': active,
            'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
            'fields': FIELDS,
            'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': [HOST]},
                            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main',
                                          'fields': [field['name'] for field in FIELDS]}]},
            'acl': {'activated': False, 'groups': {'includes': {}}}}


def _object(state: State) -> dict[str, Any]:
    """The object of a state - the class field and the system field empty"""
    type_id, host = state.value
    return {'public_id': OBJECT_IDS[state], 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': HOST, 'value': host, 'type': 'text'},
                       {'name': AUDIT_NOTE, 'value': '', 'type': 'text'},
                       {'name': STAMP, 'value': None, 'type': 'text'}]}


def _roles_and_assignments() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Per group kind a role on the unconditional + inactive Types (``*``) and one on the conditional Type; the
    administrators everything on the three"""
    roles: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []
    grants: list[tuple[int, list[int], list[str], bool, list[str], Any]] = [
        (ADMIN_GROUP_ID, [UNCONDITIONAL_TYPE, CONDITIONAL_TYPE, INACTIVE_TYPE], EVERY_OPERATION, True, [COMPLIANCE],
         '*')]

    for group in Group:
        group_id, _, operations, regular, classes = group.value
        grants.append((group_id, [UNCONDITIONAL_TYPE, INACTIVE_TYPE], operations, regular, classes, '*'))
        grants.append((group_id, [CONDITIONAL_TYPE], operations, regular, classes, CONDITION))

    for index, (group_id, types, operations, regular, classes, scope) in enumerate(grants):
        role_id: int = FIRST_ROLE_ID + index
        roles.append({'public_id': role_id, 'name': f'matrix-{role_id}', 'description': '', 'types': types,
                      'operations': operations, 'write_regular_fields': regular, 'field_classes': classes})
        assignments.append({'public_id': FIRST_ASSIGNMENT_ID + index, 'group_id': group_id, 'role_id': role_id,
                            'scope': scope, 'description': ''})

    return roles, assignments


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The class, the Types, the groups and their users, the roles, the assignments and the objects; all removed
    after, every object put back after each cell"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    roles, assignments = _roles_and_assignments()
    database[CmdbFieldClass.COLLECTION].insert_one({'public_id': CLASS_ID, 'name': COMPLIANCE, 'label': 'Compliance',
                                                    'description': ''})
    database[CmdbType.COLLECTION].insert_many([_type(OPEN_TYPE), _type(UNCONDITIONAL_TYPE), _type(CONDITIONAL_TYPE),
                                               _type(INACTIVE_TYPE, active=False)])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group.value[0], 'name': f'matrix-{group.value[0]}', 'label': 'G', 'rights': OBJECT_RIGHTS}
        for group in Group])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': group.value[1], 'user_name': f'matrix-{group.value[1]}', 'active': True,
         'group_ids': [group.value[0]], 'registration_time': datetime.now(timezone.utc)} for group in Group])
    database[CmdbScopeRole.COLLECTION].insert_many(roles)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignments)
    database[CmdbObject.COLLECTION].insert_many([_object(state) for state in State])

    yield database

    database[CmdbFieldClass.COLLECTION].delete_many({'public_id': CLASS_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [group.value[0] for group in Group]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [group.value[1] for group in Group]}})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [role['public_id'] for role in roles]}})
    database[CmdbAccessAssignment.COLLECTION].delete_many(
        {'public_id': {'$in': [assignment['public_id'] for assignment in assignments]}})
    written: list[int] = [document['public_id'] for document in database[CmdbObject.COLLECTION].find(
        {'type_id': {'$in': TYPE_IDS}}, {'public_id': 1})]
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': TYPE_IDS}})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': written}})

# ------------------------------------------------------ THE CELLS --------------------------------------------------- #

def _user(group: Group) -> CmdbUser:
    """The member of a group kind"""
    group_id, user_id, *_ = group.value
    return CmdbUser(public_id=user_id, user_name=f'matrix-{user_id}', active=True, group_ids=[group_id])


def _host(state: State, suffix: str) -> str:
    """A host value keeping the object on its side of the condition"""
    return f"{'srv' if state != State.CONDITION_NOT_MET else 'db'}-{suffix}"


def _send(rest_api: Any, group: Group, state: State, cell: str) -> Any:
    """The cell's request, as the group's member"""
    object_id: int = OBJECT_IDS[state]
    user: dict[str, Any] = {'user': _user(group)}

    if cell == 'view':
        return rest_api.get(f'/objects/{object_id}', **user)

    if cell == 'delete':
        return rest_api.delete(f'/objects/{object_id}', **user)

    if cell == BULK_DELETE:
        return rest_api.delete(f'/objects/delete/{object_id}', **user)

    operation, name = cell.split(':')
    value: str = _host(state, operation) if name == HOST else f'{operation}-value'

    if operation == 'edit':
        return rest_api.patch(f'/objects/{object_id}', json={'fields': [{'name': name, 'value': value}]}, **user)

    fields: list[dict[str, Any]] = [{'name': HOST, 'value': _host(state, 'new'), 'type': 'text'}]

    if name != HOST:
        fields.append({'name': name, 'value': value, 'type': 'text'})

    body: dict[str, Any] = {'type_id': state.value[0], 'active': True, 'author_id': 1, 'version': '1.0.0',
                            'fields': fields}

    return rest_api.post('/objects/', json=body, **user)


def _explained(rest_api: Any, group: Group, state: State, cell: str) -> bool:
    """The explain route's verdict on the cell - the operation allowed, and the written field's access ``write``"""
    answer: dict[str, Any] = rest_api.get('/access/explain', query_string={
        'user_id': group.value[1], 'object_id': OBJECT_IDS[state]}).get_json()['result']
    operation, _, name = ('delete', '', '') if cell == BULK_DELETE else cell.partition(':')
    allowed: bool = next(entry['allowed'] for entry in answer['operations'] if entry['operation'] == operation)

    if not name:
        return allowed

    access: dict[str, str] = {entry['name']: entry['access'] for entry in answer['fields']}

    return allowed and access[name] == WRITE_ACCESS


@pytest.fixture(name='restored')
def fixture_restored(db: Any) -> Iterator[None]:
    """Puts every object back and removes created ones after a cell"""
    objects = db[CmdbObject.COLLECTION]

    yield

    objects.delete_many({'type_id': {'$in': TYPE_IDS}})
    objects.insert_many([_object(state) for state in State])


@pytest.mark.usefixtures('restored')
@pytest.mark.parametrize('cell', CELLS)
@pytest.mark.parametrize('state', list(State), ids=[state.name.lower() for state in State])
@pytest.mark.parametrize('group', list(Group), ids=[group.name.lower() for group in Group])
def test_the_cell(rest_api: Any, group: Group, state: State, cell: str) -> None:
    """The route answers as pinned, and the explain route agrees"""
    explained: bool = _explained(rest_api, group, state, cell)
    response = _send(rest_api, group, state, cell)

    assert response.status_code in ALLOWED_STATUSES | {HTTPStatus.FORBIDDEN}, response.get_json()

    answered: bool = response.status_code in ALLOWED_STATUSES

    assert answered == explained, f'route {response.status_code}, explain {explained}'
    assert answered == EXPECTED[(group, state)][cell], response.get_json()
