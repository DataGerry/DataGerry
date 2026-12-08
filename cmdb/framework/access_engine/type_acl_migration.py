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
The type ACL migration's plan - its self-check and its report, pure, no reads

Before the migration writes a role, the translated roles and assignments are judged in memory and asked what the
stored ACLs answer: every Type, every permission, for each existing user group alone and for a user in no group. They
are judged by the access rules of the release the ACL was replaced in, frozen here (``translated_allows``): a Type no
translated role names allows everything, as a Type without an activated ACL did, and the administrator group holds
only what its assignments grant, as the ACL gave it only what it named. Deny by default and the administrators' full
access came later and are no part of what the translation must keep. Both sides grant a user the union of its groups
per permission, so a user in several groups is answered by these alone. Any Type where they differ stops the
migration (``acl_differences``). The report records, per Type whose ACL was activated, the ACL as stored, the roles and
assignments made from it and the groups it named that did not exist; the planned documents themselves ride along, so a
run stopped half-way finishes with exactly them
"""
from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from typing import Any

from cmdb.models.access_model import (
    AccessAssignmentKey,
    MigrationReportKey,
    MigrationReportStatus,
    MigrationReportTypeKey,
    ScopeOperation,
    ScopeRoleKey,
)
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.framework.access_engine.legacy_type_acl import ACL_FIELD, acl_grants_access, acl_group_ids
from cmdb.framework.access_engine.access_engine_constants import PERMISSION_OPERATIONS
from cmdb.framework.access_engine.access_grants import AccessGrants, assemble_grants, grant_entries
from cmdb.framework.access_engine.access_type_set import TypeSet
from cmdb.framework.access_engine.type_acl_translation import acl_is_activated
from cmdb.utils import is_strict_int
# -------------------------------------------------------------------------------------------------------------------- #


def type_id_of(type_document: Mapping[str, Any]) -> int | None:
    """
    A stored Type's public_id, when it is one - a Type without an int id cannot be decided by id and is passed over

    Args:
        type_document (Mapping[str, Any]): The stored Type

    Returns:
        int | None: The id, or None
    """
    type_id: Any = type_document.get(TypeSchemaKey.PUBLIC_ID.value)

    return type_id if is_strict_int(type_id) else None


def acl_allows(type_document: Mapping[str, Any], group_ids: Collection[int], permission: Any) -> bool:
    """
    What a Type's stored ACL answers a user in the given groups, by the ACL's own frozen reading

    Args:
        type_document (Mapping[str, Any]): The stored Type
        group_ids (Collection[int]): The user's groups
        permission (Any): An ``AccessControlPermission``

    Returns:
        bool: True when the ACL grants it
    """
    return acl_grants_access(type_document.get(ACL_FIELD), group_ids, permission)


def translated_allows(grants: AccessGrants, restricted: TypeSet, operation: ScopeOperation, type_id: int) -> bool:
    """
    What the translated roles and assignments answer, read as the release the type ACL was replaced in read them: a
    Type no translated role names is open to everyone

    Args:
        grants (AccessGrants): The user's grants from the translated assignments - no administrator exemption
        restricted (TypeSet): The Types the translated roles name
        operation (ScopeOperation): The operation
        type_id (int): The Type's public_id

    Returns:
        bool: True for a Type no role names, else when an assignment grants the operation
    """
    return not restricted.contains(type_id) or grants.allows(operation, type_id)


def acl_differences(type_documents: Iterable[Mapping[str, Any]], existing_group_ids: Collection[int],
                    roles: list[dict[str, Any]], assignments: list[dict[str, Any]]) -> list[int]:
    """
    The Types where the engine on the translated roles and assignments answers otherwise than the stored ACLs

    Asked for a user in no group and for each existing group alone, every permission

    Args:
        type_documents (Iterable[Mapping[str, Any]]): The stored Types (public_id and acl are read)
        existing_group_ids (Collection[int]): Every group that exists
        roles (list[dict[str, Any]]): The translated role documents - every one is assigned
        assignments (list[dict[str, Any]]): The translated assignment documents

    Returns:
        list[int]: The differing Types, ascending; empty when the translation decides alike
    """
    decided: list[tuple[int, Mapping[str, Any]]] = [
        (type_id, document) for document in type_documents if (type_id := type_id_of(document)) is not None]
    users: list[tuple[int, ...]] = [()] + [(group_id,) for group_id in sorted(existing_group_ids)]
    roles_by_id: dict[int, Mapping[str, Any]] = {role[ScopeRoleKey.PUBLIC_ID.value]: role for role in roles}
    restricted: TypeSet = TypeSet.union_of(TypeSet.from_role_types(role.get(ScopeRoleKey.TYPES.value))
                                           for role in roles)
    differing: set[int] = set()

    for group_ids in users:
        grants: AccessGrants = assemble_grants(grant_entries(assignments, roles_by_id, group_ids))

        for type_id, document in decided:
            if type_id in differing:
                continue

            for permission, operation in PERMISSION_OPERATIONS.items():
                if acl_allows(document, group_ids, permission) != translated_allows(grants, restricted, operation,
                                                                                    type_id):
                    differing.add(type_id)
                    break

    return sorted(differing)


def type_entries(type_documents: Iterable[Mapping[str, Any]], existing_group_ids: Collection[int],
                 roles: list[dict[str, Any]], assignments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The report's entry for each Type whose ACL was activated: the ACL, the roles and assignments made from it, the
    groups it named that did not exist

    Args:
        type_documents (Iterable[Mapping[str, Any]]): The stored Types
        existing_group_ids (Collection[int]): Every group that exists
        roles (list[dict[str, Any]]): The translated role documents
        assignments (list[dict[str, Any]]): The translated assignment documents

    Returns:
        list[dict[str, Any]]: One ``MigrationReportTypeKey`` entry per Type, ascending by Type
    """
    existing: set[int] = set(existing_group_ids)
    entries: list[dict[str, Any]] = []

    for document in type_documents:
        type_id: int | None = type_id_of(document)

        if type_id is None or not acl_is_activated(document):
            continue

        role_ids: list[int] = [role[ScopeRoleKey.PUBLIC_ID.value] for role in roles
                               if type_id in role[ScopeRoleKey.TYPES.value]]
        entries.append({
            MigrationReportTypeKey.TYPE_ID.value: type_id,
            MigrationReportTypeKey.ACL.value: document.get(ACL_FIELD),
            MigrationReportTypeKey.ROLE_IDS.value: role_ids,
            MigrationReportTypeKey.ASSIGNMENT_IDS.value: [
                assignment[AccessAssignmentKey.PUBLIC_ID.value] for assignment in assignments
                if assignment[AccessAssignmentKey.ROLE_ID.value] in role_ids],
            MigrationReportTypeKey.DROPPED_GROUP_IDS.value: [
                group_id for group_id in acl_group_ids(document.get(ACL_FIELD))
                if group_id not in existing],
        })

    return sorted(entries, key=lambda entry: entry[MigrationReportTypeKey.TYPE_ID.value])


def inactive_type_ids(type_documents: Iterable[Mapping[str, Any]]) -> list[int]:
    """
    The Types whose ACL is absent or not activated - open to everyone before the migration, and no translated role
    names them

    Args:
        type_documents (Iterable[Mapping[str, Any]]): The stored Types

    Returns:
        list[int]: Their ids, ascending
    """
    return sorted(type_id for document in type_documents
                  if (type_id := type_id_of(document)) is not None and not acl_is_activated(document))


def pending_report(type_documents: list[Mapping[str, Any]], existing_group_ids: Collection[int],
                   documents: tuple[list[dict[str, Any]], list[dict[str, Any]]], started_at: datetime
                   ) -> dict[str, Any]:
    """
    The report as it is written before any role is stored - pending, the planned documents in it

    Args:
        type_documents (list[Mapping[str, Any]]): The stored Types
        existing_group_ids (Collection[int]): Every group that exists
        documents (tuple[list[dict[str, Any]], list[dict[str, Any]]]): The planned role and assignment documents
        started_at (datetime): When the migration checked its translation (UTC)

    Returns:
        dict[str, Any]: The report, without its ``_id``
    """
    roles, assignments = documents

    return {
        MigrationReportKey.STATUS.value: MigrationReportStatus.PENDING.value,
        MigrationReportKey.STARTED_AT.value: started_at,
        MigrationReportKey.EXISTING_GROUP_IDS.value: sorted(existing_group_ids),
        MigrationReportKey.TYPES.value: type_entries(type_documents, existing_group_ids, roles, assignments),
        MigrationReportKey.INACTIVE_TYPE_IDS.value: inactive_type_ids(type_documents),
        MigrationReportKey.ROLES.value: roles,
        MigrationReportKey.ASSIGNMENTS.value: assignments,
    }
