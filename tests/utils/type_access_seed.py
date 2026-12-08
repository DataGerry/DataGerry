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
Stores the access rules that grant a test's Types - scope roles and assignments, as an administrator would

Every Type is denied by default to a user outside the administrator group. ``seed_type_access(database, group_id,
type_ids, operations)`` stores one role over the Types with the operations and assigns it to the group (unconditional
scope): the group holds the operations on them from then on; ``lock_types(database, type_ids)`` stores a role without
operations on Types, assigned to the administrator group - it grants nothing and changes no decision, it only names the
Types in a role (what a test of the access-rule writes may need). Each answers a ``SeededAccess``;
``SeededAccess.merged`` joins several, and ``remove_type_access`` removes them in the clean-up -
``remove_type_access_of_types`` removes every seeded role naming the given Types instead, for a clean-up that keeps no
``SeededAccess``.

``store_translated_type_access`` is for the tests whose subject is the type ACL translation itself: such a test seeds
Types with an activated ``acl``, calls ``store_translated_type_access`` after storing them and
``remove_type_access`` in its clean-up - a seed helper whose clean-up keeps no state calls
``remove_type_access_of_types`` with the Types it stored instead. The Types are read back from the collection and
translated (``access_engine.translate_type_acls``); every group an ACL names counts as existing - a test's groups often
are not stored, and the type ACL never asked. The roles and assignments get ids from a seed range and names marked with
it, so neither clashes with what a test stores itself, nor with another seed
"""
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from pymongo.database import Database

from cmdb.framework.access_engine import assignment_documents, role_documents, translate_type_acls
from cmdb.models.access_model import (
    ALL_TYPES,
    AccessAssignmentKey,
    CmdbAccessAssignment,
    CmdbScopeRole,
    ScopeOperation,
    ScopeRoleKey,
)
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.type_model import CmdbType
from cmdb.framework.access_engine.legacy_type_acl import acl_group_ids
# -------------------------------------------------------------------------------------------------------------------- #

# Seeded ids start here - far above what any test stores itself
SEED_ID_FLOOR: int = 8_000_000

# Appended to every seeded role's name, with the role's id
SEED_NAME_MARK: str = ' [seed {role_id}]'
# The name and description of a role seed_type_access stores
SEEDED_ROLE_NAME: str = 'seeded role [seed {role_id}]'
SEEDED_DESCRIPTION: str = 'Seeded by a test'

ACL_KEY: str = 'acl'
PUBLIC_ID_KEY: str = 'public_id'


@dataclass
class SeededAccess:
    """
    What one seed stored

    Attributes:
        role_ids (list[int]): The scope roles' public_ids
        assignment_ids (list[int]): The assignments' public_ids
    """
    role_ids: list[int] = field(default_factory=list)
    assignment_ids: list[int] = field(default_factory=list)

    def merged(self, *others: 'SeededAccess') -> 'SeededAccess':
        """
        This seed joined with others, for one clean-up

        Args:
            *others (SeededAccess): Further seeds

        Returns:
            SeededAccess: Every role and assignment of all of them
        """
        return SeededAccess(role_ids=self.role_ids + [role_id for other in others for role_id in other.role_ids],
                            assignment_ids=self.assignment_ids + [assignment_id for other in others
                                                                  for assignment_id in other.assignment_ids])


def _next_id(collection: Any) -> int:
    """The first free id at or above the seed floor"""
    highest: dict[str, Any] | None = collection.find_one({PUBLIC_ID_KEY: {'$gte': SEED_ID_FLOOR}},
                                                         sort=[(PUBLIC_ID_KEY, -1)])

    return SEED_ID_FLOOR if highest is None else highest[PUBLIC_ID_KEY] + 1


def seed_type_access(database: Database, group_id: int, type_ids: Iterable[int],
                     operations: Iterable[ScopeOperation]) -> SeededAccess:
    """
    Stores one scope role over the Types with the operations, assigned to the group without a condition - the group
    holds them on the Types from then on; no operations grant the group nothing

    Args:
        database (Database): The test database
        group_id (int): The CmdbUserGroup the role is assigned to
        type_ids (Iterable[int]): The Types the role names
        operations (Iterable[ScopeOperation]): The operations the group holds on them

    Returns:
        SeededAccess: The role and the assignment, for ``remove_type_access``
    """
    role_id: int = _next_id(database[CmdbScopeRole.COLLECTION])
    assignment_id: int = _next_id(database[CmdbAccessAssignment.COLLECTION])
    held: list[str] = [operation.value for operation in ScopeOperation if operation in set(operations)]
    database[CmdbScopeRole.COLLECTION].insert_one({
        ScopeRoleKey.PUBLIC_ID.value: role_id,
        ScopeRoleKey.NAME.value: SEEDED_ROLE_NAME.format(role_id=role_id),
        ScopeRoleKey.DESCRIPTION.value: SEEDED_DESCRIPTION,
        ScopeRoleKey.TYPES.value: sorted(set(type_ids)),
        ScopeRoleKey.OPERATIONS.value: held,
        ScopeRoleKey.WRITE_REGULAR_FIELDS.value: True,
        ScopeRoleKey.FIELD_CLASSES.value: [],
    })
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        AccessAssignmentKey.PUBLIC_ID.value: assignment_id,
        AccessAssignmentKey.GROUP_ID.value: group_id,
        AccessAssignmentKey.ROLE_ID.value: role_id,
        AccessAssignmentKey.SCOPE.value: ALL_TYPES,
        AccessAssignmentKey.DESCRIPTION.value: SEEDED_DESCRIPTION,
    })

    return SeededAccess(role_ids=[role_id], assignment_ids=[assignment_id])


def lock_types(database: Database, type_ids: Iterable[int]) -> SeededAccess:
    """
    Names Types in a role that grants nothing - a role without operations, assigned to the administrator group, which
    holds every access anyway

    Args:
        database (Database): The test database
        type_ids (Iterable[int]): The Types

    Returns:
        SeededAccess: The role and the assignment, for ``remove_type_access``
    """
    return seed_type_access(database, ADMIN_GROUP_ID, type_ids, [])


def store_translated_type_access(database: Database, type_ids: Iterable[int]) -> SeededAccess:
    """
    Stores the roles and assignments the given stored Types' ACLs translate to - only for a test whose subject is the
    type ACL translation itself (how a stored ACL shape translates, the engine agreeing with the frozen reading); every
    other test seeds its rules with ``seed_type_access`` / ``lock_types``

    Args:
        database (Database): The test database
        type_ids (Iterable[int]): The seeded Types - read back as stored

    Returns:
        SeededAccess: What was stored, for ``remove_type_access``
    """
    types: list[dict[str, Any]] = list(database[CmdbType.COLLECTION].find({PUBLIC_ID_KEY: {'$in': list(type_ids)}}))
    named_groups: set[int] = {group_id for document in types for group_id in acl_group_ids(document.get(ACL_KEY))}
    roles = translate_type_acls(types, named_groups | {ADMIN_GROUP_ID}, ADMIN_GROUP_ID)

    if not roles:
        return SeededAccess()

    first_role_id: int = _next_id(database[CmdbScopeRole.COLLECTION])
    first_assignment_id: int = _next_id(database[CmdbAccessAssignment.COLLECTION])
    role_docs: list[dict[str, Any]] = role_documents(roles, first_role_id)

    for document in role_docs:
        document[ScopeRoleKey.NAME.value] += SEED_NAME_MARK.format(role_id=document[ScopeRoleKey.PUBLIC_ID.value])

    assignment_docs: list[dict[str, Any]] = assignment_documents(roles, first_role_id, first_assignment_id)
    database[CmdbScopeRole.COLLECTION].insert_many(role_docs)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignment_docs)

    return SeededAccess(role_ids=[document[PUBLIC_ID_KEY] for document in role_docs],
                        assignment_ids=[document[PUBLIC_ID_KEY] for document in assignment_docs])


def remove_type_access(database: Database, seeded: SeededAccess) -> None:
    """
    Removes what a seed stored

    Args:
        database (Database): The test database
        seeded (SeededAccess): What was stored
    """
    database[CmdbAccessAssignment.COLLECTION].delete_many({PUBLIC_ID_KEY: {'$in': seeded.assignment_ids}})
    database[CmdbScopeRole.COLLECTION].delete_many({PUBLIC_ID_KEY: {'$in': seeded.role_ids}})


def remove_type_access_of_types(database: Database, type_ids: Iterable[int]) -> None:
    """
    Removes every seeded role naming one of the given Types, with its assignments - for a clean-up that keeps no
    ``SeededAccess``; roles and assignments a test stored itself (below the seed floor) are left alone

    Args:
        database (Database): The test database
        type_ids (Iterable[int]): The seeded Types
    """
    role_ids: list[int] = [document[PUBLIC_ID_KEY] for document in database[CmdbScopeRole.COLLECTION].find(
        {PUBLIC_ID_KEY: {'$gte': SEED_ID_FLOOR}, ScopeRoleKey.TYPES.value: {'$in': list(type_ids)}},
        {PUBLIC_ID_KEY: 1})]

    if not role_ids:
        return

    database[CmdbAccessAssignment.COLLECTION].delete_many({PUBLIC_ID_KEY: {'$gte': SEED_ID_FLOOR},
                                                           AccessAssignmentKey.ROLE_ID.value: {'$in': role_ids}})
    database[CmdbScopeRole.COLLECTION].delete_many({PUBLIC_ID_KEY: {'$in': role_ids}})
