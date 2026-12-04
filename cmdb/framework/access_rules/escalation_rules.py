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
Nobody gives a user group they are in more than they hold themselves - the escalation rule of assignments and scope
roles

A scope role assigned to one of the caller's own groups - by an assignment write, or by changing a role already
assigned to one - may grant only what the caller's own grants already allow: each operation on each of its Types,
and writing fields wherever it grants a writing operation with ``write_regular_fields``, and each field class it
grants wherever it grants a writing operation. A role on every Type needs the operation on every
restricted Type. Judged against the caller's grants before the write

An assignment is judged with its scope: inside it, the caller's conditional assignments whose every condition the
scope carries grant in full (``grants_within_scope``). So a role held only within a condition can be handed on
with a scope carrying that condition - never wider. ``delegable_scopes`` answers the smallest such scopes
"""
import json
from collections.abc import Collection, Mapping
from typing import Any

from cmdb.models.access_model import UNCONDITIONAL_SCOPE, ScopeOperation, ScopeRoleKey
from cmdb.framework.access_engine import (
    FIELD_WRITING_OPERATIONS,
    AccessGrants,
    TypeSet,
    grants_within_scope,
    role_operations,
)
from cmdb.framework.scope_compiler import scope_holds_conditions
from cmdb.framework.access_rules.access_rule_constants import AccessRuleMessage, ReachPart
# -------------------------------------------------------------------------------------------------------------------- #


def types_beyond(allowed: TypeSet, restricted: TypeSet, role_types: TypeSet) -> TypeSet:
    """
    The role's Types the caller is not allowed - an unrestricted Type is allowed to everyone

    Args:
        allowed (TypeSet): The restricted Types the caller holds the permission on
        restricted (TypeSet): The restricted Types
        role_types (TypeSet): The Types the role names

    Returns:
        TypeSet: Every Type when the role names every Type and the caller lacks a restricted one; else the role's
            restricted ids the caller lacks; empty when nothing is beyond
    """
    if role_types.every_type:
        return TypeSet() if allowed.covers(restricted) else TypeSet.everything()

    return TypeSet.of(type_id for type_id in role_types.ids
                      if restricted.contains(type_id) and not allowed.contains(type_id))


def beyond_reach(grants: AccessGrants, role: Mapping[str, Any]) -> list[str]:
    """
    What a scope role grants beyond the caller's own grants

    Args:
        grants (AccessGrants): The caller's grants
        role (Mapping[str, Any]): The scope role as it would be stored

    Returns:
        list[str]: Each operation, the field writing and each field class the role grants on Types the caller
            lacks it on, in that order; empty when the role stays within the caller's reach
    """
    role_types: TypeSet = TypeSet.from_role_types(role.get(ScopeRoleKey.TYPES.value))
    operations: frozenset[ScopeOperation] = role_operations(role)
    beyond: list[str] = []

    for operation in [member for member in ScopeOperation if member in operations]:
        lacking: TypeSet = types_beyond(grants.granted[operation], grants.restricted, role_types)

        if not lacking.is_empty():
            beyond.append(ReachPart.OPERATION.value.format(operation=operation.value, types=_types_text(lacking)))

    writing: set[ScopeOperation] = set(operations & FIELD_WRITING_OPERATIONS)

    if role.get(ScopeRoleKey.WRITE_REGULAR_FIELDS.value) is True and writing:
        lacking_fields: TypeSet = TypeSet.union_of(
            types_beyond(grants.regular_write[operation], grants.restricted, role_types) for operation in writing
        )

        if not lacking_fields.is_empty():
            beyond.append(ReachPart.REGULAR_FIELDS.value.format(types=_types_text(lacking_fields)))

    for field_class in (sorted(role.get(ScopeRoleKey.FIELD_CLASSES.value) or []) if writing else []):
        lacking_class: TypeSet = TypeSet.union_of(
            types_beyond(class_types(grants, operation, field_class), grants.restricted, role_types)
            for operation in writing
        )

        if not lacking_class.is_empty():
            beyond.append(ReachPart.FIELD_CLASS.value.format(name=field_class, types=_types_text(lacking_class)))

    return beyond


def class_types(grants: AccessGrants, operation: ScopeOperation, field_class: str) -> TypeSet:
    """
    The Types the caller's unconditional assignments let it write a field class on through an operation

    Args:
        grants (AccessGrants): The caller's grants
        operation (ScopeOperation): A writing operation
        field_class (str): The class

    Returns:
        TypeSet: Those Types
    """
    return TypeSet.union_of(entry.types for entry in grants.entries
                            if not entry.conditional and operation in entry.operations
                            and field_class in entry.field_classes)


def own_reach_problem(grants: AccessGrants, role_id: int | str, role: Mapping[str, Any], group_ids: Collection[int],
                      caller_group_ids: Collection[int], scope: Any = UNCONDITIONAL_SCOPE) -> str | None:
    """
    Refuses a scope role reaching one of the caller's own groups with more than the caller holds

    Args:
        grants (AccessGrants): The caller's grants, as they are before the write
        role_id (int | str): The role's public_id - a role not stored yet by its quoted name
        role (Mapping[str, Any]): The role as it would be stored
        group_ids (Collection[int]): The groups the role is (to be) assigned to
        caller_group_ids (Collection[int]): The caller's groups
        scope (Any): The scope the role is (to be) assigned with - measured within it (``grants_within_scope``).
            Defaults to the unconditional scope

    Returns:
        str | None: The problem, or None when no own group is reached or the role stays within reach
    """
    if not set(group_ids) & set(caller_group_ids):
        return None

    beyond: list[str] = beyond_reach(grants_within_scope(grants, scope), role)

    if not beyond:
        return None

    beyond_text: str = ReachPart.SEPARATOR.value.join(beyond)

    return AccessRuleMessage.BEYOND_OWN_REACH.value.format(role_id=role_id, beyond=beyond_text)


def delegation_problem(grants: AccessGrants, role_id: int, role: Mapping[str, Any],
                       scope: Any = UNCONDITIONAL_SCOPE) -> str | None:
    """
    Refuses a scope role a delegate may not hand out with a scope: it grants beyond the delegate's own access inside
    that scope - measured against everything the delegate's assignments grant together there, for any user group

    Args:
        grants (AccessGrants): The delegate's grants
        role_id (int): The role's public_id
        role (Mapping[str, Any]): The role as stored
        scope (Any): The scope the assignment carries (``grants_within_scope``). Defaults to the unconditional scope

    Returns:
        str | None: The problem, or None when the role stays within the delegate's access
    """
    beyond: list[str] = beyond_reach(grants_within_scope(grants, scope), role)

    if not beyond:
        return None

    return AccessRuleMessage.BEYOND_DELEGATION.value.format(role_id=role_id,
                                                            beyond=ReachPart.SEPARATOR.value.join(beyond))


def delegable_scopes(grants: AccessGrants, role: Mapping[str, Any]) -> list[Any]:
    """
    The smallest scopes the caller may hand a scope role on with: the unconditional scope when the role stays within
    the caller's unconditional grants; else each distinct condition list of the caller's conditional assignments
    within which the role stays (``grants_within_scope``) and that carries no other such list. A scope carrying all
    conditions of one of them is within reach as well - combining several lists may reach further than any of them,
    which the write judges

    Args:
        grants (AccessGrants): The caller's grants
        role (Mapping[str, Any]): The scope role as stored

    Returns:
        list[Any]: ``["*"]``, or the condition lists in the order of the caller's assignments; empty when the role is
            beyond the caller in every scope
    """
    if not beyond_reach(grants, role):
        return [UNCONDITIONAL_SCOPE]

    candidates: dict[str, list[dict[str, Any]]] = {}

    for entry in grants.entries:
        conditions: list[dict[str, Any]] = list(entry.scope or [])

        if scope_holds_conditions(conditions, conditions):
            candidates.setdefault(json.dumps(conditions, sort_keys=True, default=str), conditions)

    within: list[list[dict[str, Any]]] = [conditions for conditions in candidates.values()
                                          if not beyond_reach(grants_within_scope(grants, conditions), role)]

    return [conditions for conditions in within
            if not any(other is not conditions and scope_holds_conditions(conditions, other) for other in within)]


def _types_text(type_set: TypeSet) -> str:
    """
    A Type set as a refusal names it

    Args:
        type_set (TypeSet): The Types

    Returns:
        str: ``every Type`` or ``Types [ids]`` ascending
    """
    if type_set.every_type:
        return ReachPart.EVERY_TYPE.value

    return ReachPart.TYPE_IDS.value.format(ids=sorted(type_set.ids))
