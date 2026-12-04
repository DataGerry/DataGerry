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
Delegated assignments: a holder of ``base.access.assignment.delegate`` without ``base.access.assignment.edit`` creates,
changes and deletes assignments only whose scope role stays within their own access - judged on the role before AND
after the write, so an assignment reaching beyond the delegate stays untouchable for them. Measured against everything
the delegate's assignments grant together (``escalation_rules.delegation_problem``), for any user group. Each role is
measured within the scope its assignment carries: a role the delegate holds only within a condition is handed on with a
scope carrying that condition. A holder of the edit right and an administrator are not judged here; the own-reach check,
the lock / open guard and the hidden-Type rule apply to everyone as before.

The same measure holds a scope role update (``abort_unless_assigned_role_within_reach``): a role already assigned to
user groups hands its grants to them, so a caller who may not edit assignments may change such a role only within
their own access - otherwise widening an assigned role would hand out what they could not assign
"""
import json
from collections.abc import Iterable, Mapping
from typing import Any

from flask import abort

from cmdb.manager import ScopeRolesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import UNCONDITIONAL_SCOPE, AccessAssignmentKey, ScopeRoleKey
from cmdb.models.group_model import in_administrator_group
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import AccessGrants, load_grants
from cmdb.framework.access_rules import (
    AccessRuleMessage,
    ReachPart,
    RoleReader,
    beyond_reach,
    delegable_scopes,
    delegation_problem,
)
from cmdb.interface.rest_api.routes.access_routes.access_payloads import abort_if_beyond_own_reach
from cmdb.interface.route_utils import user_has_right
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessRightName
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'delegates_only',
    'abort_unless_delegable',
    'abort_if_assignment_beyond_caller',
    'abort_unless_assigned_role_within_reach',
    'delegable_role_scopes',
    'DelegatedRole',
]

# One role a delegate's assignment write is judged on: its public_id and the scope the assignment carries with it
DelegatedRole = tuple[int, Any]


def delegates_only(request_user: CmdbUser) -> bool:
    """
    Whether the caller writes assignments as a delegate - neither an administrator nor a holder of the edit right

    Args:
        request_user (CmdbUser): The caller

    Raises:
        GroupsManagerGetError: When the caller's groups could not be read

    Returns:
        bool: True when the delegation rule judges the caller's assignment writes
    """
    return not in_administrator_group(request_user.group_ids) and \
        not user_has_right(AccessRightName.ASSIGNMENT_EDIT.value, request_user)


def abort_if_assignment_beyond_caller(request_user: CmdbUser, assignment: Mapping[str, Any], role_id: int | str,
                                      role: Mapping[str, Any], delegated: Iterable[DelegatedRole],
                                      roles: ScopeRolesManager | RoleReader | None = None) -> None:
    """
    Refuses an assignment write beyond the caller - the one judgement of the assignment routes and the Rule Wizard:
    a role given to one of the caller's own groups must stay within what the caller holds
    (``abort_if_beyond_own_reach``), and a delegate's role - before and after the write - within the delegate's own
    access (``abort_unless_delegable``). Both measured within the assignment's scope

    Args:
        request_user (CmdbUser): The caller
        assignment (Mapping[str, Any]): The assignment as it will be stored - its group and scope are judged
        role_id (int | str): The role's public_id - a role not stored yet by its quoted name
        role (Mapping[str, Any]): The role as it will be stored
        delegated (Iterable[DelegatedRole]): The stored roles a delegate's write is judged on, each with its
            assignment's scope - before the write (update) and after it (create, update); none for a role not
            stored yet
        roles (ScopeRolesManager | RoleReader | None): Reads those roles - a ``RoleReader`` answers the one already
            read. Defaults to None (the stored roles)

    Raises:
        HTTPException: 403 naming what lies beyond
        ScopeRolesManagerGetError | AccessAssignmentsManagerGetError: When a read fails
    """
    group_id: Any = assignment.get(AccessAssignmentKey.GROUP_ID.value)

    if group_id in request_user.group_ids:
        abort_if_beyond_own_reach(request_user, role_id, dict(role), [group_id],
                                  assignment.get(AccessAssignmentKey.SCOPE.value, UNCONDITIONAL_SCOPE))

    abort_unless_delegable(request_user, delegated, roles)


def abort_unless_delegable(request_user: CmdbUser, delegated: Iterable[DelegatedRole],
                           roles_reader: ScopeRolesManager | RoleReader | None = None) -> None:
    """
    Refuses a delegate's assignment write whose scope role - before or after the write - grants beyond the delegate's
    own access within the scope its assignment carries. Reads nothing for an editor or an administrator; else the
    roles (one read) and the delegate's grants (request-cached). A role that does not exist is the reference rules' to
    refuse

    Args:
        request_user (CmdbUser): The caller
        delegated (Iterable[DelegatedRole]): The role and scope the assignment holds before the write (update,
            delete) and after it (create, update)
        roles_reader (ScopeRolesManager | RoleReader | None): Reads the roles. Defaults to None (the stored roles)

    Raises:
        HTTPException: 403 naming the first role beyond the delegate and what it grants beyond
        ScopeRolesManagerGetError | AccessAssignmentsManagerGetError: When a read fails
    """
    judged: list[DelegatedRole] = list({(role_id, json.dumps(scope, sort_keys=True, default=str)): (role_id, scope)
                                        for role_id, scope in delegated}.values())

    if not judged or not delegates_only(request_user):
        return

    reader: ScopeRolesManager | RoleReader = roles_reader if roles_reader is not None else \
        ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    roles: dict[int, dict[str, Any]] = {role[ScopeRoleKey.PUBLIC_ID.value]: role
                                        for role in reader.roles_by_ids(sorted({role_id for role_id, _ in judged}))}
    grants: AccessGrants = load_grants(request_user)

    for role_id, scope in judged:
        problem: str | None = delegation_problem(grants, role_id, roles[role_id], scope) if role_id in roles else None

        if problem:
            abort(403, problem)


def abort_unless_assigned_role_within_reach(request_user: CmdbUser, role_id: int, role: dict[str, Any],
                                            holder_group_ids: Iterable[int]) -> None:
    """
    Refuses a scope role update that would make an assigned role grant beyond the caller's own access, when the caller
    may not edit assignments. Reads nothing for an unassigned role, an editor of assignments or an administrator; else
    the caller's grants (request-cached)

    Args:
        request_user (CmdbUser): The caller
        role_id (int): The role's public_id
        role (dict[str, Any]): The role as it would be stored
        holder_group_ids (Iterable[int]): The user groups the role is assigned to

    Raises:
        HTTPException: 403 naming the holding groups and what the role would grant beyond the caller
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read
    """
    holders: list[int] = sorted(set(holder_group_ids))

    if not holders or not delegates_only(request_user):
        return

    beyond: list[str] = beyond_reach(load_grants(request_user), role)

    if beyond:
        abort(403, AccessRuleMessage.ASSIGNED_ROLE_BEYOND_REACH.value.format(
            role_id=role_id, group_ids=holders, beyond=ReachPart.SEPARATOR.value.join(beyond)))


def delegable_role_scopes(request_user: CmdbUser, roles: list[dict[str, Any]]) -> dict[int, list[Any]]:
    """
    The scope roles the caller may hand out, each with the smallest scopes it may carry (``delegable_scopes``) -
    every role with the unconditional scope for an administrator. An editor of assignments is measured the same way:
    the list answers what the caller's own access covers

    Args:
        request_user (CmdbUser): The caller
        roles (list[dict[str, Any]]): The stored scope roles

    Raises:
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read

    Returns:
        dict[int, list[Any]]: Per public_id of a role within reach, ``["*"]`` or the condition lists one of which the
            scope must carry; a role beyond the caller in every scope is absent
    """
    if in_administrator_group(request_user.group_ids):
        return {role[ScopeRoleKey.PUBLIC_ID.value]: [UNCONDITIONAL_SCOPE] for role in roles}

    grants: AccessGrants = load_grants(request_user)
    scopes: dict[int, list[Any]] = {role[ScopeRoleKey.PUBLIC_ID.value]: delegable_scopes(grants, role)
                                    for role in roles}

    return {role_id: within for role_id, within in sorted(scopes.items()) if within}
