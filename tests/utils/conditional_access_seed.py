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
A conditional grant stored for real - for the tests of the paths that must show a conditionally granted user exactly
the objects its condition matches

``seed_conditional_access(database, ConditionalAccessSpec(...))`` stores a user group with the given rights, a user in
it, one scope role on the conditional Types granted through a conditional assignment (``field equals value``), one
scope role on the full Types granted unconditionally, a role on the hidden Types granted to another group only (so they
are restricted and reach nobody here), and the administrators' unconditional assignment over all of them (so an
administrator still sees everything). ``remove_conditional_access`` removes all of it.

The caller stores its own Types and objects; the seeded user is answered as a ``CmdbUser`` to send requests as
(``rest_api.get(..., user=access.user)``) or to hand to the engine
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

ADMIN_GROUP_ID: int = 1
ALL_OPERATIONS: tuple[str, ...] = ('view', 'create', 'edit', 'delete')
DEFAULT_RIGHTS: tuple[str, ...] = ('base.framework.*',)
NO_GROUP_ID_OFFSET: int = 1
ROLE_OFFSETS: tuple[int, int, int, int] = (10, 11, 12, 13)
ASSIGNMENT_OFFSETS: tuple[int, int, int, int] = (20, 21, 22, 23)
USER_OFFSET: int = 30


@dataclass(frozen=True)
class ConditionalAccessSpec:
    """
    What to store

    Attributes:
        base_id (int): The first public_id - the group; roles, assignments and the user take ids above it
        conditional_type_ids (tuple[int, ...]): The Types granted only where ``field`` equals ``value``
        field_name (str): The field the condition compares
        value (Any): The value it must equal
        full_type_ids (tuple[int, ...]): The Types granted in full
        hidden_type_ids (tuple[int, ...]): The Types granted to another group only
        operations (tuple[str, ...]): The operations every grant carries
        rights (tuple[str, ...]): The user group's rights
    """
    base_id: int
    conditional_type_ids: tuple[int, ...]
    field_name: str
    value: Any
    full_type_ids: tuple[int, ...] = ()
    hidden_type_ids: tuple[int, ...] = ()
    operations: tuple[str, ...] = ('view',)
    rights: tuple[str, ...] = DEFAULT_RIGHTS


@dataclass(frozen=True)
class ConditionalAccess:
    """
    What was stored

    Attributes:
        user (CmdbUser): The seeded user, in the seeded group
        group_id (int): The seeded group's public_id
        role_ids (tuple[int, ...]): The seeded roles
        assignment_ids (tuple[int, ...]): The seeded assignments
    """
    user: CmdbUser
    group_id: int
    role_ids: tuple[int, ...]
    assignment_ids: tuple[int, ...]


def _role(public_id: int, type_ids: tuple[int, ...], operations: tuple[str, ...]) -> dict[str, Any]:
    """A scope role writing regular fields"""
    return {'public_id': public_id, 'name': f'conditional-seed-{public_id}', 'description': '', 'types': list(type_ids),
            'operations': list(operations), 'write_regular_fields': True, 'field_classes': []}


def _assignment(public_id: int, group_id: int, role_id: int, scope: Any) -> dict[str, Any]:
    """An assignment of a role to a group"""
    return {'public_id': public_id, 'group_id': group_id, 'role_id': role_id, 'scope': scope, 'description': ''}


def seed_conditional_access(database: Any, spec: ConditionalAccessSpec) -> ConditionalAccess:
    """
    Stores the group, the user, the roles and the assignments of a conditional grant

    Args:
        database (Any): The test database (``database_manager.connector.client[database_name]``)
        spec (ConditionalAccessSpec): What to store

    Returns:
        ConditionalAccess: What was stored
    """
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    group_id: int = spec.base_id
    other_group_id: int = spec.base_id + NO_GROUP_ID_OFFSET
    conditional_role, full_role, hidden_role, admin_role = (spec.base_id + offset for offset in ROLE_OFFSETS)
    conditional_assignment, full_assignment, hidden_assignment, admin_assignment = (
        spec.base_id + offset for offset in ASSIGNMENT_OFFSETS)
    every_type: tuple[int, ...] = spec.conditional_type_ids + spec.full_type_ids + spec.hidden_type_ids

    roles: list[dict[str, Any]] = [_role(conditional_role, spec.conditional_type_ids, spec.operations),
                                   _role(admin_role, every_type, ALL_OPERATIONS)]
    assignments: list[dict[str, Any]] = [
        _assignment(conditional_assignment, group_id, conditional_role,
                    [{'field': spec.field_name, 'op': 'equals', 'value': spec.value}]),
        _assignment(admin_assignment, ADMIN_GROUP_ID, admin_role, '*'),
    ]

    if spec.full_type_ids:
        roles.append(_role(full_role, spec.full_type_ids, spec.operations))
        assignments.append(_assignment(full_assignment, group_id, full_role, '*'))

    if spec.hidden_type_ids:
        roles.append(_role(hidden_role, spec.hidden_type_ids, spec.operations))
        assignments.append(_assignment(hidden_assignment, other_group_id, hidden_role, '*'))

    user_id: int = spec.base_id + USER_OFFSET
    user_name: str = f'conditional-seed-{user_id}'
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': group_id, 'name': f'conditional-seed-{group_id}',
                                                   'label': 'Conditional', 'rights': list(spec.rights)})
    database[CmdbUser.COLLECTION].insert_one({'public_id': user_id, 'user_name': user_name, 'active': True,
                                              'group_ids': [group_id], 'registration_time': datetime.now(timezone.utc)})
    database[CmdbScopeRole.COLLECTION].insert_many(roles)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignments)

    return ConditionalAccess(
        user=CmdbUser(public_id=user_id, user_name=user_name, active=True, group_ids=[group_id]),
        group_id=group_id,
        role_ids=tuple(role['public_id'] for role in roles),
        assignment_ids=tuple(assignment['public_id'] for assignment in assignments),
    )


def remove_conditional_access(database: Any, access: ConditionalAccess) -> None:
    """
    Removes what ``seed_conditional_access`` stored

    Args:
        database (Any): The test database
        access (ConditionalAccess): What was stored
    """
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': {'$in': list(access.assignment_ids)}})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': list(access.role_ids)}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': access.user.public_id})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': access.group_id})
