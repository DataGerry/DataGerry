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
The confirmed, cascading deletes of the access rules

Every delete of a field class, a scope role and an assignment is confirmed with ``?confirm=``: the class's or the
role's name, the fixed word for an assignment - a missing or wrong text is a 400 before anything else is judged. A
scope role takes its assignments along, a field class is taken out of every role granting it and off every field
carrying it (those become regular fields) - refused with 400 while it is the only field choice of a role granting
create or edit. Each kind the cascade changes asks its own edit right (403), and the cascade runs in the delete's
ledger with one history entry per changed document - all or nothing
"""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from flask import abort, request

from cmdb.manager import AccessAssignmentsManager, ScopeRolesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import (
    AccessAssignmentKey,
    CmdbAccessAssignment,
    FieldClassKey,
    HistoryAction,
    HistoryKind,
    HistorySource,
    ScopeRoleKey,
)
from cmdb.models.user_model import CmdbUser
from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.access_engine import forget_grants
from cmdb.framework.access_rules import AccessRuleMessage, roles_left_without_field_choice
from cmdb.interface.route_utils import user_has_right
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import (
    ChangeContext,
    concerned_groups_each,
    record_changes,
)
from cmdb.interface.rest_api.routes.access_routes.access_routes_helper import as_model_json
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import (
    abort_unless_class_fields_within_reach,
    fields_carrying_class,
    strip_field_class,
)
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    ASSIGNMENT_CONFIRM_WORD,
    CONFIRM_PARAM,
    AccessCascadeKey,
    AccessRightName,
    AccessRouteMessage,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'abort_unless_confirmed',
    'abort_unless_assignment_confirmed',
    'abort_unless_right',
    'scope_role_cascade',
    'field_class_cascade',
    'Cascade',
]


@dataclass(frozen=True)
class Cascade:
    """
    What goes with a deleted document, judged - run in the delete's ledger

    Attributes:
        run (Callable[[WriteLedger], dict[str, Any]]): The writes, answering what the response adds
        group_ids (frozenset[int]): The groups the document's own delete concerns - read while judging, so the delete's
            history entry reads nothing again (``delete_response``'s ``group_ids``)
    """
    run: Callable[[WriteLedger], dict[str, Any]]
    group_ids: frozenset[int]

    def __call__(self, ledger: WriteLedger) -> dict[str, Any]:
        """
        Runs the writes

        Args:
            ledger (WriteLedger): The delete's ledger

        Returns:
            dict[str, Any]: What the response adds beside the deleted document
        """
        return self.run(ledger)

# What the ledger's residue calls the role's assignments
ROLE_ASSIGNMENTS_DESCRIPTION: str = "the assignments of scope role {role_id}"


def abort_unless_confirmed(label: str, public_id: int, name: str) -> None:
    """
    Refuses a delete whose ``?confirm=`` is not the document's name - exactly, case included

    Args:
        label (str): What the document is, for the message
        public_id (int): Its public_id
        name (str): Its name

    Raises:
        HTTPException: 400 when the confirmation is missing or another text
    """
    _abort_unless_text(label, public_id, name, AccessRouteMessage.CONFIRM_BY_NAME.value)


def abort_unless_assignment_confirmed(label: str, public_id: int) -> None:
    """
    Refuses an assignment delete whose ``?confirm=`` is not the fixed word - an assignment has no name

    Args:
        label (str): What the document is, for the message
        public_id (int): Its public_id

    Raises:
        HTTPException: 400 when the confirmation is missing or another text
    """
    _abort_unless_text(label, public_id, ASSIGNMENT_CONFIRM_WORD,
                       AccessRouteMessage.CONFIRM_BY_WORD.value.format(word=ASSIGNMENT_CONFIRM_WORD))


def _abort_unless_text(label: str, public_id: int, expected: str, hint: str) -> None:
    """
    Refuses a delete whose ``?confirm=`` is not the expected text

    Args:
        label (str): What the document is
        public_id (int): Its public_id
        expected (str): The text that confirms
        hint (str): What the message tells to send - never the name itself

    Raises:
        HTTPException: 400 when the confirmation is missing or another text
    """
    if request.args.get(CONFIRM_PARAM) != expected:
        abort(400, AccessRouteMessage.NOT_CONFIRMED.value.format(label=label, public_id=public_id, expected=hint))


def abort_unless_right(request_user: CmdbUser, right: AccessRightName) -> None:
    """
    Refuses a cascade into a kind of document the caller may not change - the answer ``protect`` gives

    Args:
        request_user (CmdbUser): The caller
        right (AccessRightName): The kind's edit right

    Raises:
        HTTPException: 403 naming the right
        GroupsManagerGetError: When the caller's groups could not be read
    """
    if not user_has_right(right.value, request_user):
        abort(403, AccessRouteMessage.MISSING_RIGHT.value.format(right=right.value))


def scope_role_cascade(request_user: CmdbUser, role_id: int, comment: str | None) -> Cascade | None:
    """
    Judges what deleting a scope role takes along - its assignments - and answers the cascade to run in the delete's
    ledger. Judged now: the assignment edit right

    Args:
        request_user (CmdbUser): The caller
        role_id (int): The role's public_id
        comment (str | None): The delete's comment, for the assignments' history entries

    Raises:
        HTTPException: 403 without ``base.access.assignment.edit``
        BaseManagerGetError: When a read fails

    Returns:
        Cascade | None: The cascade; None when no assignment grants the role
    """
    assignments: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS, request_user)
    priors: list[dict[str, Any]] = assignments.assignments_of_role(role_id, with_mongo_id=True)

    if not priors:
        return None

    abort_unless_right(request_user, AccessRightName.ASSIGNMENT_EDIT)
    context: ChangeContext = ChangeContext(request_user, HistoryKind.ASSIGNMENT, comment,
                                           HistorySource.SCOPE_ROLE_DELETE)
    documents: list[dict[str, Any]] = as_model_json(CmdbAccessAssignment, priors)
    ids: list[int] = [document[AccessAssignmentKey.PUBLIC_ID.value] for document in documents]

    def _cascade(ledger: WriteLedger) -> dict[str, Any]:
        ledger.deleted_many(assignments, priors, ROLE_ASSIGNMENTS_DESCRIPTION.format(role_id=role_id))
        assignments.delete_assignments(ids)
        groups: list[set[int]] = concerned_groups_each(context, [(document, None) for document in documents])
        record_changes(context, [(HistoryAction.DELETE, document[AccessAssignmentKey.PUBLIC_ID.value], document,
                                  None, group_ids) for document, group_ids in zip(documents, groups, strict=True)],
                       ledger)
        forget_grants()

        return {AccessCascadeKey.DELETED_ASSIGNMENT_IDS.value: ids}

    # The role concerns the groups holding it - its assignments' groups
    return Cascade(_cascade, frozenset(prior[AccessAssignmentKey.GROUP_ID.value] for prior in priors))


def field_class_cascade(request_user: CmdbUser, stored: dict[str, Any], comment: str | None) -> Cascade | None:
    """
    Judges what deleting a field class changes - the roles granting it and the fields carrying it - and answers the
    cascade to run in the delete's ledger. Judged now: the scope role and the field protection edit rights, that the
    caller could free every field carrying the class with a Field Protection update, then that no role granting create
    or edit is left without a field choice

    Args:
        request_user (CmdbUser): The caller
        stored (dict[str, Any]): The class as stored
        comment (str | None): The delete's comment, for the history entries

    Raises:
        HTTPException: 403 without ``base.access.scoperole.edit`` (roles grant it) or ``base.access.field.edit``
            (fields carry it), or naming the fields it would free beyond the caller's reach (an administrator is
            exempt); 400 when the class is the only field choice of a role granting create or edit
        BaseManagerGetError: When a read fails

    Returns:
        Cascade | None: The cascade; None when nothing references the class
    """
    name: str = stored[FieldClassKey.NAME.value]
    roles_manager: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    roles: list[dict[str, Any]] = roles_manager.roles_granting_class(name)
    carrying: list[dict[str, Any]] = fields_carrying_class(request_user, name, with_reach=True)

    if not roles and not carrying:
        return None

    if roles:
        abort_unless_right(request_user, AccessRightName.SCOPE_ROLE_EDIT)

    if carrying:
        abort_unless_right(request_user, AccessRightName.FIELD_EDIT)
        abort_unless_class_fields_within_reach(request_user, name, carrying)

    left_without_choice: list[int] = roles_left_without_field_choice(roles, name)

    if left_without_choice:
        abort(400, AccessRuleMessage.FIELD_CLASS_LAST_FIELD_CHOICE.value.format(name=name, ids=left_without_choice))

    context: ChangeContext = ChangeContext(request_user, HistoryKind.SCOPE_ROLE, comment,
                                           HistorySource.FIELD_CLASS_DELETE)
    role_groups: list[set[int]] = concerned_groups_each(context, [(role, None) for role in roles])
    role_changes: list[tuple[Any, ...]] = [
        (HistoryAction.UPDATE, role[ScopeRoleKey.PUBLIC_ID.value], role,
         {**role, ScopeRoleKey.FIELD_CLASSES.value: [granted for granted in role[ScopeRoleKey.FIELD_CLASSES.value]
                                                     if granted != name]},
         group_ids) for role, group_ids in zip(roles, role_groups, strict=True)]
    role_ids: list[int] = [role[ScopeRoleKey.PUBLIC_ID.value] for role in roles]

    def _cascade(ledger: WriteLedger) -> dict[str, Any]:
        # The fields first: who writes them is judged by the roles still granting the class
        changed_fields: list[dict[str, Any]] = strip_field_class(request_user, ledger, name, carrying, comment) \
            if carrying else []

        for role in roles:
            ledger.updated(roles_manager, role[ScopeRoleKey.PUBLIC_ID.value], role)

        roles_manager.pull_class_from_roles(name, role_ids)
        record_changes(context, role_changes, ledger)
        forget_grants()

        return {AccessCascadeKey.CHANGED_ROLE_IDS.value: role_ids,
                AccessCascadeKey.CHANGED_FIELDS.value: changed_fields}

    # The class concerns the groups holding a role granting it
    return Cascade(_cascade, frozenset(set().union(*role_groups)))
