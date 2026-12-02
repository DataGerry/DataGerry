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
A whole access rule in one write - a scope role and the assignment granting it to a user group

The Rule Wizard collects both at once: the group, the Types and operations, the scope, the field rights. ``judge_rule``
judges the rule exactly as the two single routes would - with the role not stored yet: a role granting the same as a
stored one is that stored role (reused, never duplicated); a new one is judged under ``PENDING_ROLE_ID`` through a
``PendingRoleReader``, so the assignment payload, the Field Rule guard, the lock / open guard and the simulation see it
as it will be stored. ``write_rule`` stores the role (unless reused) and the assignment under one ledger with their
history entries - all or nothing. ``check_rule`` is the dry run: the save's 400s and the simulation, nothing written

Rights: a new role needs ``base.access.scoperole.edit`` and ``base.access.assignment.edit``; a reused role is an
assignment write like any other (an editor, or a delegate within its own access)
"""
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from cmdb.manager import (
    AccessAssignmentsManager,
    FieldClassesManager,
    GroupsManager,
    ScopeRolesManager,
    TypesManager,
)
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import (
    AccessAssignmentKey,
    CmdbAccessAssignment,
    CmdbScopeRole,
    HistoryAction,
    HistoryKind,
    HistorySource,
    ScopeRoleKey,
)
from cmdb.models.cmdb_dao import CmdbDAO
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import forget_grants
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.routes_helper import abort_if_duplicate, undone_on_failure
from cmdb.interface.rest_api.routes.access_routes.access_change_guard import guard_assignment_write
from cmdb.interface.rest_api.routes.access_routes.access_delegation import abort_unless_delegable
from cmdb.interface.rest_api.routes.access_routes.access_delete_cascade import abort_unless_right
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import ChangeContext, record_changes
from cmdb.interface.rest_api.routes.access_routes.access_payloads import (
    abort_if_beyond_own_reach,
    assignment_payload,
    scope_role_payload,
)
from cmdb.interface.rest_api.routes.access_routes.assignment_simulation_helper import simulate_assignment
from cmdb.interface.rest_api.routes.access_routes.field_rule_guard import guard_scope_rule_fields
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    PENDING_ROLE_ID,
    RULE_ROLE_KEY,
    AccessRightName,
    AccessRouteMessage,
    AccessRuleAnswerKey,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['JudgedRule', 'PendingRoleReader', 'check_rule', 'judge_rule', 'write_rule']


class PendingRoleReader:
    """
    The scope roles as they will be once a rule's new role is stored - the pending role answered under its id, every
    other read handed to the stored roles. Only the reads the judging code makes are answered
    """

    def __init__(self, roles: ScopeRolesManager, pending: dict[str, Any]) -> None:
        """
        Args:
            roles (ScopeRolesManager): The stored scope roles
            pending (dict[str, Any]): The new role as it will be stored, under ``PENDING_ROLE_ID``
        """
        self.roles: ScopeRolesManager = roles
        self.pending: dict[str, Any] = {**pending, ScopeRoleKey.PUBLIC_ID.value: PENDING_ROLE_ID}

    def get_item(self, public_id: int, as_dict: bool = False) -> Any:
        """
        One role - the pending one, or a stored one

        Args:
            public_id (int): The role's public_id
            as_dict (bool): Whether a stored role is answered as a dict. Defaults to False

        Raises:
            ScopeRolesManagerGetError: When a stored role could not be read

        Returns:
            Any: The role; None when it is neither pending nor stored
        """
        if public_id == PENDING_ROLE_ID:
            return dict(self.pending)

        return self.roles.get_item(public_id, as_dict=as_dict)

    def find_existing_public_ids(self, public_ids: Iterable[int]) -> set[int]:
        """
        Which of the roles exist - the pending one among them

        Args:
            public_ids (Iterable[int]): The roles' public_ids

        Raises:
            ScopeRolesManagerGetError: When the read fails

        Returns:
            set[int]: The existing ones
        """
        wanted: list[int] = list(public_ids)
        stored: set[int] = self.roles.find_existing_public_ids([role_id for role_id in wanted
                                                                if role_id != PENDING_ROLE_ID])

        return stored | ({PENDING_ROLE_ID} if PENDING_ROLE_ID in wanted else set())

    def roles_by_ids(self, public_ids: list[int]) -> list[dict[str, Any]]:
        """
        The roles of the given ids - the pending one among them, ascending by public_id

        Args:
            public_ids (list[int]): The roles' public_ids

        Raises:
            ScopeRolesManagerGetError: When the read fails

        Returns:
            list[dict[str, Any]]: The roles
        """
        stored: list[dict[str, Any]] = self.roles.roles_by_ids([role_id for role_id in public_ids
                                                                if role_id != PENDING_ROLE_ID])

        return ([dict(self.pending)] if PENDING_ROLE_ID in public_ids else []) + stored


@dataclass(frozen=True)
class JudgedRule:
    """
    A rule judged and ready to store

    Attributes:
        role (dict[str, Any]): The role as it will be stored - a reused one as stored
        reused (bool): Whether an identical stored role is granted instead of a new one
        assignment (dict[str, Any]): The assignment as it will be stored (a new role's under ``PENDING_ROLE_ID``)
        roles (ScopeRolesManager | PendingRoleReader): The roles the rule was judged against
    """
    role: dict[str, Any]
    reused: bool
    assignment: dict[str, Any]
    roles: ScopeRolesManager | PendingRoleReader

    @property
    def role_id(self) -> int:
        """The role's public_id - ``PENDING_ROLE_ID`` for a new one"""
        return self.role[ScopeRoleKey.PUBLIC_ID.value] if self.reused else PENDING_ROLE_ID


def judge_rule(request_user: CmdbUser, body: dict[str, Any], enforce_rights: bool = True) -> JudgedRule:
    """
    Judges a rule as the role and the assignment routes would judge its two halves - nothing written

    Args:
        request_user (CmdbUser): The caller
        body (dict[str, Any]): The validated body (its comment taken off already)
        enforce_rights (bool): Whether the 403s of a save are judged - the rights for a new role, the caller's own
            reach and a delegate's; the dry run judges the 400s only. Defaults to True

    Raises:
        HTTPException: 400 naming every problem of a half (the role first), or a Type the assignment locks or opens
            (unless ``?unrestrict=true``); 403 for a missing right or a role beyond the caller's own access
        BaseManagerGetError: When a read fails

    Returns:
        JudgedRule: The rule as it will be stored
    """
    roles: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    sent_role: dict[str, Any] = body[RULE_ROLE_KEY]
    identical: dict[str, Any] | None = roles.find_identical_role(sent_role)

    if identical is None and enforce_rights:
        abort_unless_right(request_user, AccessRightName.SCOPE_ROLE_EDIT)
        abort_unless_right(request_user, AccessRightName.ASSIGNMENT_EDIT)

    judged: JudgedRule = _with_assignment(request_user, body, types, identical if identical is not None else
                                          _new_role(request_user, roles, types, sent_role), identical is not None)

    if enforce_rights:
        _abort_if_beyond_caller(request_user, judged)

    return judged


def _new_role(request_user: CmdbUser, roles: ScopeRolesManager, types: TypesManager,
              sent_role: dict[str, Any]) -> dict[str, Any]:
    """
    A new role judged like a role create - its name free, its Types and field classes stored ones the caller reads

    Args:
        request_user (CmdbUser): The caller
        roles (ScopeRolesManager): The stored scope roles
        types (TypesManager): The Types
        sent_role (dict[str, Any]): The role as sent

    Raises:
        HTTPException: 400 naming every problem

    Returns:
        dict[str, Any]: The role as it will be stored, under ``PENDING_ROLE_ID``
    """
    classes: FieldClassesManager = ManagerProvider.get_manager(ManagerType.FIELD_CLASSES, request_user)

    return {**scope_role_payload(roles, types, classes, request_user, sent_role),
            ScopeRoleKey.PUBLIC_ID.value: PENDING_ROLE_ID}


def _with_assignment(request_user: CmdbUser, body: dict[str, Any], types: TypesManager, role: dict[str, Any],
                     reused: bool) -> JudgedRule:
    """
    The rule's assignment judged like an assignment create, against the role as it will be stored

    Args:
        request_user (CmdbUser): The caller
        body (dict[str, Any]): The validated body
        types (TypesManager): The Types
        role (dict[str, Any]): The role - a stored one, or the new one under ``PENDING_ROLE_ID``
        reused (bool): Whether the role is a stored one

    Raises:
        HTTPException: 400 naming every problem, or a Type locked or opened

    Returns:
        JudgedRule: The rule
    """
    stored_roles: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    reader: ScopeRolesManager | PendingRoleReader = stored_roles if reused else PendingRoleReader(stored_roles, role)
    assignments: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS, request_user)
    groups: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)
    role_id: int = role[ScopeRoleKey.PUBLIC_ID.value]
    sent: dict[str, Any] = {key: body[key] for key in (AccessAssignmentKey.GROUP_ID.value,
                                                       AccessAssignmentKey.SCOPE.value,
                                                       AccessAssignmentKey.DESCRIPTION.value) if key in body}
    payload: dict[str, Any] = assignment_payload(assignments, groups, reader,
                                                 {**sent, AccessAssignmentKey.ROLE_ID.value: role_id}, types=types)
    guard_scope_rule_fields(request_user, reader, role_id, payload[AccessAssignmentKey.SCOPE.value])

    return JudgedRule(role, reused, payload, reader)


def _abort_if_beyond_caller(request_user: CmdbUser, judged: JudgedRule) -> None:
    """
    Refuses a rule giving one of the caller's own groups more than the caller holds, and a delegate's reused role
    beyond its own access - what the assignment create refuses

    Args:
        request_user (CmdbUser): The caller
        judged (JudgedRule): The rule

    Raises:
        HTTPException: 403 naming what lies beyond
    """
    group_id: int = judged.assignment[AccessAssignmentKey.GROUP_ID.value]

    if group_id in request_user.group_ids:
        named: int | str = judged.role_id if judged.reused else f"'{judged.role[ScopeRoleKey.NAME.value]}'"
        abort_if_beyond_own_reach(request_user, named, judged.role, [group_id])

    if judged.reused:
        abort_unless_delegable(request_user, [judged.role_id])


def write_rule(request_user: CmdbUser, judged: JudgedRule, comment: str | None) -> dict[str, Any]:
    """
    Stores a judged rule - the lock / open guard first, then the role (unless reused), the assignment and their
    history entries in one ledger: a failure anywhere leaves nothing written

    Args:
        request_user (CmdbUser): The caller
        judged (JudgedRule): The rule (``judge_rule``)
        comment (str | None): The writer's comment, on both history entries

    Raises:
        HTTPException: 400 for a Type locked or opened (unless ``?unrestrict=true``), or a unique index refusing a
            half (a race on the role's name, or on the group / role / scope); 500 when the undo could not finish
        BaseManagerInsertError: The manager's error for any other failed write

    Returns:
        dict[str, Any]: The answer - the role's and the assignment's ids, whether the role was reused, both as stored
    """
    guard_assignment_write(request_user, None, judged.assignment, judged.roles)
    roles: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    assignments: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS, request_user)
    group_ids: set[int] = {judged.assignment[AccessAssignmentKey.GROUP_ID.value]}

    with undone_on_failure(AccessRouteMessage.RULE_UNDO_INCOMPLETE.value) as ledger:
        role_id: int = judged.role_id

        if not judged.reused:
            role_id = _insert(roles, {key: value for key, value in judged.role.items()
                                      if key != ScopeRoleKey.PUBLIC_ID.value},
                              AccessRuleMessage.SCOPE_ROLE_NAME_TAKEN.value.format(
                                  name=judged.role[ScopeRoleKey.NAME.value]))
            ledger.inserted(roles, role_id)

        assignment: dict[str, Any] = {**judged.assignment, AccessAssignmentKey.ROLE_ID.value: role_id}
        assignment_id: int = _insert(assignments, assignment, AccessRuleMessage.ASSIGNMENT_TAKEN.value.format(
            group_id=assignment[AccessAssignmentKey.GROUP_ID.value], role_id=role_id))
        ledger.inserted(assignments, assignment_id)
        stored_role: dict[str, Any] = _stored(CmdbScopeRole, {**judged.role, CmdbDAO.PUBLIC_ID_KEY: role_id})
        stored_assignment: dict[str, Any] = _stored(CmdbAccessAssignment,
                                                    {**assignment, CmdbDAO.PUBLIC_ID_KEY: assignment_id})

        if not judged.reused:
            record_changes(ChangeContext(request_user, HistoryKind.SCOPE_ROLE, comment, HistorySource.RULE_WIZARD),
                           [(HistoryAction.CREATE, role_id, None, stored_role, group_ids)], ledger)

        record_changes(ChangeContext(request_user, HistoryKind.ASSIGNMENT, comment, HistorySource.RULE_WIZARD),
                       [(HistoryAction.CREATE, assignment_id, None, stored_assignment, group_ids)], ledger)

    return {
        AccessRuleAnswerKey.ROLE_ID.value: role_id,
        AccessRuleAnswerKey.ROLE_REUSED.value: judged.reused,
        AccessRuleAnswerKey.ASSIGNMENT_ID.value: assignment_id,
        AccessRuleAnswerKey.RESULT.value: {AccessRuleAnswerKey.ROLE.value: stored_role,
                                           AccessRuleAnswerKey.ASSIGNMENT.value: stored_assignment},
    }


def _insert(manager: ScopeRolesManager | AccessAssignmentsManager, payload: dict[str, Any],
            duplicate_message: str) -> int:
    """
    Inserts one half of a rule - a unique index refusing it is the single route's 400; the request's grants are
    dropped after

    Args:
        manager (ScopeRolesManager | AccessAssignmentsManager): The half's manager
        payload (dict[str, Any]): The document without a public_id
        duplicate_message (str): What a lost uniqueness race says

    Raises:
        HTTPException: 400 when a unique index refused the document
        BaseManagerInsertError: The manager's error for any other failure

    Returns:
        int: The new public_id
    """
    try:
        public_id: int = manager.insert_item(payload)
    except manager.exceptions['insert'] as err:
        abort_if_duplicate(err, duplicate_message)

    # The request's access grants are stale now
    forget_grants()

    return public_id


def _stored(model: type[CmdbDAO], document: dict[str, Any]) -> dict[str, Any]:
    """
    A document as its model stores it

    Args:
        model (type[CmdbDAO]): The model
        document (dict[str, Any]): The document with its public_id

    Returns:
        dict[str, Any]: The stored form
    """
    return model.to_json(model.from_data(document))


def check_rule(request_user: CmdbUser, body: dict[str, Any]) -> dict[str, Any]:
    """
    The dry run of a rule - the save's 400s, then the simulation of the assignment with the role as it will be

    The lock / open guard is not run: the simulation names the Types the rule restricts, as the assignment
    simulation does

    Args:
        request_user (CmdbUser): The caller
        body (dict[str, Any]): The validated body

    Raises:
        HTTPException: 400 naming every problem; 503 past the query time budget
        BaseManagerGetError: When a read fails

    Returns:
        dict[str, Any]: Whether an identical stored role would be reused (and which), and the simulation
    """
    judged: JudgedRule = judge_rule(request_user, body, enforce_rights=False)
    simulated: dict[str, Any] = simulate_assignment(request_user, {
        AccessAssignmentKey.GROUP_ID.value: judged.assignment[AccessAssignmentKey.GROUP_ID.value],
        AccessAssignmentKey.ROLE_ID.value: judged.role_id,
        AccessAssignmentKey.SCOPE.value: body[AccessAssignmentKey.SCOPE.value],
    }, judged.roles)

    return {
        AccessRuleAnswerKey.ROLE_REUSED.value: judged.reused,
        AccessRuleAnswerKey.REUSED_ROLE_ID.value: judged.role_id if judged.reused else None,
        AccessRuleAnswerKey.SIMULATION.value: simulated,
    }
