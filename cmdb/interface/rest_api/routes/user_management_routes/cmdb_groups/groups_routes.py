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
HTTP routes for the CmdbUserGroup resource

Seven endpoints: POST / (create), GET|HEAD / (list), GET|HEAD /<id> (single), GET /<id>/usage (where the group is
still used - the delete's pre-check), PUT|PATCH /<id> (update), PATCH /<id>/members (add and remove users - the user
edit right at ApiLevel.SUPER_ADMIN, since it writes the users), DELETE /<id> (delete with optional
user-redistribution). The create and the update may carry the same members change under ``members`` - the group and
its users saved in one call, asking the members route's right and level only then. Every other endpoint requires an
authenticated user with API level ADMIN; per-route ``protect`` decorators check the matching
``base.user-management.group.*`` right. Both writes accept only right names the right tree knows
and store them in one form, as name strings in tree order (``GroupsManager.canonical_right_names`` on
create, ``hydrate_group`` + ``update_group`` on update). Every endpoint answers a group in one shape: its
``rights`` as full right dicts (``CmdbUserGroup.to_json``). The delete
endpoint additionally handles users that belonged to the deleted group via the ``action`` + ``group_id``
query parameters, and is all-or-nothing: the member redistribution and the group delete run under a
WriteLedger, so a failure part-way puts the members, their settings and the group back
"""
from logging import Logger, getLogger
from typing import Any
from flask import current_app, request, abort
from werkzeug import Response

from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager import (
    AccessAssignmentsManager,
    GroupsManager,
    SettingsManager,
    UserSettingsManager,
    UsersManager,
)

from cmdb.framework.results import IterationResult
from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.access_rules import delete_group_assignments
from cmdb.models.access_model import (
    AccessAssignmentKey,
    CmdbAccessAssignment,
    HistoryAction,
    HistoryKind,
    HistorySource,
)
from cmdb.interface.rest_api.routes.access_routes.access_routes_helper import as_model_json
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import ChangeContext, record_changes
from cmdb.framework.person_sync.sync_engine import (
    SyncContext,
    SyncResult,
    sync_user_group,
    sync_user_group_deleted,
)
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup, GroupDeleteMode, GroupKey
from cmdb.models.user_model import CmdbUser
from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.responses.response_parameters import (
    GroupDeletionParameters,
    CollectionParameters,
)
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    abort_if_too_large,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel

from cmdb.interface.rest_api.responses import (
    DefaultResponse,
    DeleteSingleResponse,
    UpdateSingleResponse,
    InsertSingleResponse,
    GetMultiResponse,
    GetSingleResponse,
)

from cmdb.errors.manager.groups_manager import (
    GroupsManagerGetError,
    GroupsManagerInsertError,
    GroupsManagerIterationError,
    GroupsManagerUpdateError,
)
from cmdb.errors.manager.users_manager import (
    UsersManagerAdminMemberError,
    UsersManagerGetError,
)

from cmdb.interface.rest_api.routes.user_management_routes.users_constants import (
    ASSIGN_ADMIN_GROUP_ACTION,
    UserAccessRight,
)
from cmdb.interface.rest_api.routes.user_management_routes.users_helper import abort_unless_administrator
from cmdb.interface.rest_api.routes.user_management_routes.person_sync_hook_helper import (
    sync_regrouped_users,
    write_with_person_sync,
)
from cmdb.interface.rest_api.routes.user_management_routes.group_membership_guard import abort_if_adding_groups_beyond
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import (
    GROUP_ADD_RIGHT,
    GROUP_VIEW_RIGHT,
    GROUP_EDIT_RIGHT,
    GROUP_DELETE_RIGHT,
    GROUPS_COLLECTION_ROUTE,
    GROUP_ITEM_ROUTE,
    GROUP_USAGE_ROUTE,
    GROUP_MEMBERS_ROUTE,
    GROUP_MEMBERS_SCHEMA,
    GROUP_MEMBERS_UNDO_INCOMPLETE_MSG,
    GROUP_WRITE_MEMBERS_RULE,
    GroupMembersKey,
    GROUP_ADMIN_MEMBER_MSG,
    GROUP_CREATED_NOT_READABLE_MSG,
    GROUP_DELETE_UNDO_INCOMPLETE_MSG,
    GROUP_NAME_TAKEN_MSG,
    ASSIGNMENTS_DELETED_KEY,
)
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.group_usage_helper import (
    GroupUsage,
    abort_if_group_in_use,
    add_access_usage,
    read_group_usage,
)
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.group_members_helper import (
    MembersChange,
    abort_if_removing_from_new_group,
    abort_unless_members_writable,
    members_ldap_managed,
    prepare_members_change,
    write_and_sync_members,
)
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_helper import (
    abort_if_protected_group,
    resolve_move_target,
    abort_if_admin_would_be_deleted,
    abort_if_unknown_rights,
    abort_if_members_would_be_stranded,
    abort_if_granting_unheld_rights,
    ensure_admin_group_keeps_master_right,
    redistribute_members,
)
from cmdb.interface.rest_api.routes.access_routes.access_change_guard import group_assignment_ids, guard_group_delete
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
from cmdb.interface.rest_api.routes.routes_helper import (
    abort_if_duplicate,
    abort_if_taken,
    build_searchable_builder_params,
    request_wants_body,
    pin_public_id,
    require_created_item,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: The CmdbUserGroup columns the group table offers a search box over
GROUP_SEARCHABLE_FIELDS: tuple[str, ...] = ('public_id', 'name', 'label')

groups_blueprint = APIBlueprint('groups', __name__)

#: The body of a group create or update: the group, and optionally its members change
GROUP_WRITE_SCHEMA: dict[str, Any] = {**build_write_schema(CmdbUserGroup.SCHEMA),
                                      GroupMembersKey.MEMBERS.value: GROUP_WRITE_MEMBERS_RULE}


def _members_answer(request_user: CmdbUser, group_id: int,
                    prepared: tuple[MembersChange, dict[int, CmdbUser]] | None) -> dict[str, Any]:
    """
    The ``members`` key a group create or update answers when its body carried members

    Args:
        request_user (CmdbUser): The caller
        group_id (int): The group written
        prepared (tuple[MembersChange, dict[int, CmdbUser]] | None): The judged change and its users; None when the
            body carried no members

    Returns:
        dict[str, Any]: ``{members: <the members route's answer>}``, or nothing
    """
    if prepared is None:
        return {}

    change, stored = prepared
    ldap_managed: list[int] = members_ldap_managed(request_user, group_id, change, stored)

    return {GroupMembersKey.MEMBERS.value: change.answer(group_id, ldap_managed)}

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

@groups_blueprint.route(GROUPS_COLLECTION_ROUTE, methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_ADD_RIGHT)
@groups_blueprint.validate(GROUP_WRITE_SCHEMA)
@handle_route_errors("while creating the new UserGroup")
def insert_cmdb_user_group(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP ``POST`` to insert a single CmdbUserGroup

    Validates the payload against ``CmdbUserGroup.SCHEMA`` (decorator), refuses a right the right tree
    does not know, stores the rights resolved through the tree (each name once, in tree order - the
    form the update stores), and immediately re-reads the row to return the persisted form. While the user and the
    user group sync are on, the group gets its person group in the sync's default Type in the same ledger - a failed
    sync undoes the group too (500)

    The name is unique, compared exactly as sent: a pre-check names the clash, and the unique index
    refuses a concurrent create of the same name with the same message

    An optional ``members: {add: [...]}`` puts users into the new group in the same call: it asks what
    ``PATCH /groups/<id>/members`` asks (the user edit right, ApiLevel.SUPER_ADMIN), is judged with the group before
    anything is written, and is written on the same ledger after the group - a refused user writes no group, a
    failed write or sync undoes both

    Status codes:
        201 CREATED: Group created; body is ``{ result_id, raw }``, plus ``members`` (the members route's answer)
            when the body carried members
        400 BAD_REQUEST: The body fails the schema (a ``rights`` entry that is not a string included),
            ``rights`` names a right that does not exist, the name is taken, or ``members`` removes users, names an
            unknown user or a user who cannot join (the group limit)
        403 FORBIDDEN: ``members`` without the user edit right or below ApiLevel.SUPER_ADMIN, or a non-administrator
            adds an administrator
        500: The insert failed for any other reason (an outage is never reported as a taken name), the
            created row could not be read back, the person sync failed (the group undone), or an unexpected error

    Args:
        data (CmdbUserGroup.SCHEMA): Validated body of the new CmdbUserGroup
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``InsertSingleResponse`` carrying the public_id and serialized group
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)
        members: dict[str, Any] | None = data.pop(GroupMembersKey.MEMBERS.value, None)

        if members is not None:
            abort_unless_members_writable(request_user)
            abort_if_removing_from_new_group(members)

        name: str = data[GroupKey.NAME.value]
        taken_message: str = GROUP_NAME_TAKEN_MSG.format(name=name)

        abort_if_unknown_rights(data, groups_manager.right_names)
        abort_if_granting_unheld_rights(request_user, data.get(GroupKey.RIGHTS.value))
        abort_if_taken(groups_manager, {GroupKey.NAME.value: name}, taken_message)

        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        # Nobody is in a group not stored yet: every named user joins it
        prepared: tuple[MembersChange, dict[int, CmdbUser]] | None = (
            None if members is None else prepare_members_change(request_user, users_manager, None, members))

        # Stored in the form the update stores: each name once, in the order of the right tree
        data[GroupKey.RIGHTS.value] = groups_manager.canonical_right_names(data.get(GroupKey.RIGHTS.value) or [])

        created: list[CmdbUserGroup] = []

        def _insert_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
            try:
                result_id: int = groups_manager.insert_group(data)
            except GroupsManagerInsertError as err:
                # The unique index is what stops a concurrent create of the same name; any other failure of the
                # insert is the server's (500), never a taken name
                abort_if_too_large(err)
                LOGGER.error("[insert_cmdb_user_group] %s", err, exc_info=True)
                abort_if_duplicate(err, taken_message)

            ledger.inserted(groups_manager, result_id)
            created.append(require_created_item(groups_manager.get_group(result_id), GROUP_CREATED_NOT_READABLE_MSG))

            # While both syncs are on, the new user group gets its person group in the default Type - first, so the
            # members' persons find it
            result: SyncResult = sync_user_group(context, ledger, created[0])

            if prepared is not None:
                result.merge(write_and_sync_members(context, ledger, users_manager, result_id, prepared[0]))

            return result

        write_with_person_sync(request_user, _insert_and_sync)

        return InsertSingleResponse(CmdbUserGroup.to_json(created[0]), created[0].public_id,
                                    extra=_members_answer(request_user, created[0].public_id, prepared),
                                    ).make_response()
    except UsersManagerGetError as err:
        LOGGER.error("[insert_cmdb_user_group] UsersManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the users named for the new UserGroup!")
    except GroupsManagerGetError as err:
        # The group was created; failing to re-read it is a server-side problem, not a client error
        LOGGER.error("[insert_cmdb_user_group] %s", err, exc_info=True)
        abort(500, "Failed to retrieve the created UserGroup from the database!")

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@groups_blueprint.route(GROUPS_COLLECTION_ROUTE, methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_VIEW_RIGHT)
@groups_blueprint.parse_collection_parameters()
@handle_route_errors("while iterating UserGroups")
def get_cmdb_user_groups(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP ``GET`` / ``HEAD`` route for listing CmdbUserGroups with filter / sort / pagination

    Every listed group carries its rights in the shape the single read answers - full right dicts,
    resolved through the right tree (``GroupsManager.iterate``). ``?filter=`` matches the stored right
    names, so ``{"rights": "<name>"}`` lists the groups holding that exact name

    Status codes:
        200 OK: Returns ``GetMultiResponse`` envelope ``{ results, total, count, ... }``
        400 BAD_REQUEST: Iteration failed at the manager layer
        500: Unexpected error

    Args:
        params (CollectionParameters): Filter / sort / page parameters parsed from the query string
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``GetMultiResponse`` envelope; body is omitted on HEAD
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

        builder_params: BuilderParameters = build_searchable_builder_params(params, GROUP_SEARCHABLE_FIELDS)

        iteration_result: IterationResult[CmdbUserGroup] = groups_manager.iterate(builder_params)
        groups: list[dict[str, Any]] = [CmdbUserGroup.to_json(group) for group in iteration_result.results]

        api_response = GetMultiResponse(
            groups,
            total=iteration_result.total,
            params=params,
            url=request.url,
            body=request_wants_body()
        )

        return api_response.make_response()
    except GroupsManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_user_groups] %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to iterate the UserGroups!")


@groups_blueprint.route(GROUP_ITEM_ROUTE, methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_VIEW_RIGHT)
@handle_route_errors("while retrieving UserGroup with ID:{public_id}")
def get_cmdb_user_group(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP ``GET`` / ``HEAD`` route to retrieve a single CmdbUserGroup by id

    Status codes:
        200 OK: Returns ``GetSingleResponse`` with the serialized group as ``result``
        500 INTERNAL_SERVER_ERROR: Lookup failed at the manager layer
        404 NOT_FOUND: No group with the given public_id exists
        500: Unexpected error

    Args:
        public_id (int): public_id of the requested CmdbUserGroup
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``GetSingleResponse`` carrying the serialized group; body omitted on HEAD
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

        requested_group: CmdbUserGroup | None = groups_manager.get_group(public_id)

        if not requested_group:
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        return GetSingleResponse(
            CmdbUserGroup.to_json(requested_group),
            body=request_wants_body()
        ).make_response()
    except GroupsManagerGetError as err:
        LOGGER.error("[get_cmdb_user_group] %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the UserGroup with ID:{public_id}!")

@groups_blueprint.route(GROUP_USAGE_ROUTE, methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_VIEW_RIGHT)
@handle_route_errors("while reading where the UserGroup with ID:{public_id} is used")
def get_cmdb_user_group_usage(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP ``GET`` route answering where a CmdbUserGroup is still used - the pre-check of its delete

    The same census the delete judges: the members, whether the LDAP provider's default group or a mapping row
    names the group (``read_group_usage``) and the access assignments granting to it (``assignment_ids`` - deleted
    with the group). ``blocks_delete`` is True exactly when the delete would be refused
    whatever is confirmed, for a holder other than the members, which the delete's ``action`` handles

    Status codes:
        200 OK: ``GetSingleResponse`` carrying the census (``GroupUsageKey``)
        404 NOT_FOUND: No group with the given public_id exists
        500 INTERNAL_SERVER_ERROR: The group could not be read at the manager layer
        500: The access rules could not be read, or an unexpected error

    Args:
        public_id (int): public_id of the CmdbUserGroup
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``GetSingleResponse`` carrying the census
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

        if not groups_manager.group_exists(public_id):
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        usage: GroupUsage = read_group_usage(public_id, _usage_managers(request_user))
        add_access_usage(usage, group_assignment_ids(request_user, public_id))

        return GetSingleResponse(usage.to_json()).make_response()
    except GroupsManagerGetError as err:
        LOGGER.error("[get_cmdb_user_group_usage] %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the UserGroup with ID:{public_id}!")


def _usage_managers(request_user: CmdbUser) -> tuple[UsersManager, SettingsManager]:
    """
    The managers the group usage census reads through, for the request's tenant

    Args:
        request_user (CmdbUser): User making the request

    Returns:
        tuple[UsersManager, SettingsManager]: In ``read_group_usage``'s order
    """
    users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
    settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)

    return users_manager, settings_manager

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@groups_blueprint.route(GROUP_ITEM_ROUTE, methods=['PUT', 'PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_EDIT_RIGHT)
@groups_blueprint.validate(GROUP_WRITE_SCHEMA)
@handle_route_errors("while updating the UserGroup with ID:{public_id}")
def update_cmdb_user_group(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP ``PUT`` / ``PATCH`` route to update a single CmdbUserGroup

    Validates the payload against ``CmdbUserGroup.SCHEMA``, refuses a right the right tree does not
    know (with the create's message), pins the identity to the URL public_id
    (so a payload ``public_id`` can never rewrite the document's id), builds the group from the payload
    with its right names resolved through the manager's cached right tree (``hydrate_group``), and
    stores it with its rights as name strings (``update_group``). The existence check reads only the id
    (``group_exists``)

    The response is the group as stored, in the shape every other group route answers: ``rights`` as
    full right dicts, each once, in tree order - what a following ``GET`` returns

    The administrator group keeps one hard invariant: its payload must still carry the master
    right (see ``ensure_admin_group_keeps_master_right``), so it can never be edited into a state
    where nobody can administrate DataGerry. Everything else about it stays editable, and the
    bootstrap groups are otherwise not protected against editing here (unlike the delete route,
    which refuses them outright via ``is_protected_group``).

    An optional ``members: {add: [...], remove: [...]}`` changes the group's users in the same call: it asks what
    ``PATCH /groups/<id>/members`` asks (the user edit right, ApiLevel.SUPER_ADMIN) and is judged as that route
    judges it - against the group as this update saves it - before anything is written; the group and the members
    are written on one ledger, a failed write or sync undoes both

    Status codes:
        202 ACCEPTED: Update applied; body is the stored group, ``rights`` as full right dicts, plus ``members``
            (the members route's answer) when the body carried members
        400 BAD_REQUEST: The body fails the schema (a ``rights`` entry that is not a string included),
            ``rights`` names a right that does not exist, the administrator group's master right was
            dropped, the name is taken by
            another group (by the pre-check or, under a concurrent write, by the unique index), the
            lookup failed at the manager layer, or ``members`` is refused as the members route refuses it
        403 FORBIDDEN: ``members`` without the user edit right or below ApiLevel.SUPER_ADMIN, or refused as the
            members route refuses it (the administrator group or an administrator, a group beyond the caller)
        404 NOT_FOUND: No group with the given public_id exists
        500: The update failed for any other reason, or an unexpected error

    Args:
        public_id (int): public_id of the CmdbUserGroup to update
        data (CmdbUserGroup.SCHEMA): Validated new payload for the group
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``UpdateSingleResponse`` carrying the stored group
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)
        members: dict[str, Any] | None = data.pop(GroupMembersKey.MEMBERS.value, None)

        if members is not None:
            abort_unless_members_writable(request_user)

        # The stored document: whether it exists, the rights it grants already, the undo should the sync fail
        group_snapshot: dict[str, Any] | None = groups_manager.get_item(public_id, as_dict=True)

        if not group_snapshot:
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        # The administrator group may never lose the master right (it would lock everyone out)
        ensure_admin_group_keeps_master_right(public_id, data)
        abort_if_unknown_rights(data, groups_manager.right_names)
        abort_if_granting_unheld_rights(request_user, data.get(GroupKey.RIGHTS.value),
                                        group_snapshot.get(GroupKey.RIGHTS.value) or [])
        pin_public_id(data, public_id)

        name: str = data[GroupKey.NAME.value]
        taken_message: str = GROUP_NAME_TAKEN_MSG.format(name=name)

        abort_if_taken(groups_manager, {GroupKey.NAME.value: name}, taken_message, exclude_id=public_id)

        group: CmdbUserGroup = groups_manager.hydrate_group(data)
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        # Judged against the group as this update saves it
        prepared: tuple[MembersChange, dict[int, CmdbUser]] | None = (
            None if members is None else prepare_members_change(
                request_user, users_manager, public_id, members, [right.name for right in group.rights]))

        def _update_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
            try:
                groups_manager.update_group(public_id, group)
            except GroupsManagerUpdateError as err:
                # A rename that loses the race to a concurrent write is refused by the same unique index; any
                # other failure of the update is the server's (500)
                abort_if_too_large(err)
                LOGGER.error("[update_cmdb_user_group] %s", err, exc_info=True)
                abort_if_duplicate(err, taken_message)

            ledger.updated(groups_manager, public_id, group_snapshot or {})

            # A mapped person group takes the group's label as its name
            result: SyncResult = sync_user_group(context, ledger, group)

            if prepared is not None:
                result.merge(write_and_sync_members(context, ledger, users_manager, public_id, prepared[0]))

            return result

        write_with_person_sync(request_user, _update_and_sync)

        return UpdateSingleResponse(CmdbUserGroup.to_json(group),
                                    extra=_members_answer(request_user, public_id, prepared)).make_response()
    except UsersManagerGetError as err:
        LOGGER.error("[update_cmdb_user_group] UsersManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the users named for the UserGroup with ID:{public_id}!")
    except GroupsManagerGetError as err:
        LOGGER.error("[update_cmdb_user_group] %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the UserGroup with ID:{public_id}!")

# ------------------------------------------------------ MEMBERS -------------------------------------------------------

@groups_blueprint.route(GROUP_MEMBERS_ROUTE, methods=['PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@groups_blueprint.protect(auth=True, right=UserAccessRight.EDIT.value)
@groups_blueprint.validate(GROUP_MEMBERS_SCHEMA)
@handle_route_errors("while changing the members of the UserGroup with ID:{public_id}")
def patch_cmdb_user_group_members(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP ``PATCH`` route adding users to a CmdbUserGroup and taking users out of it - ``{add: [...], remove: [...]}``

    Writes the users' ``group_ids``, so it asks what changing a user's groups asks: the user edit right and
    ApiLevel.SUPER_ADMIN. All or nothing: the whole change is judged first (``judge_members_change``) and every
    refused user named in one answer; the writes touch only this group in each list and are taken back, with the
    users' persons, when the person sync fails. A user already where the change would put them is reported, not
    refused, so a retry is harmless

    Status codes:
        200 OK: ``{group_id, added, removed, unchanged, ldap_managed}`` - ``ldap_managed`` names the changed users
            whose membership their next LDAP login replaces
        400 BAD_REQUEST: The body fails the schema, names a user both to add and to remove or a user that does not
            exist, a user cannot take the change (its only group, the group limit, the bootstrap administrator), or
            the administrator group would be left without an active member
        403 FORBIDDEN: A non-administrator adds to the administrator group or changes an administrator's groups, or
            the group holds more than the caller
        404 NOT_FOUND: No group with the given public_id exists
        500: A read or write failed, the person sync failed (everything taken back), or an unexpected error

    Args:
        public_id (int): public_id of the CmdbUserGroup
        data (dict[str, Any]): The users to add and to remove
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``DefaultResponse`` carrying what changed
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)

        if not groups_manager.group_exists(public_id):
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        change, stored = prepare_members_change(request_user, users_manager, public_id, data)
        ldap_managed: list[int] = members_ldap_managed(request_user, public_id, change, stored)

        if change.added or change.removed:
            def _change_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
                return write_and_sync_members(context, ledger, users_manager, public_id, change)

            write_with_person_sync(request_user, _change_and_sync, GROUP_MEMBERS_UNDO_INCOMPLETE_MSG)

        return DefaultResponse(change.answer(public_id, ldap_managed)).make_response()
    except UsersManagerGetError as err:
        LOGGER.error("[patch_cmdb_user_group_members] UsersManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the users named for the UserGroup with ID:{public_id}!")
    except GroupsManagerGetError as err:
        LOGGER.error("[patch_cmdb_user_group_members] GroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the UserGroup with ID:{public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@groups_blueprint.route(GROUP_ITEM_ROUTE, methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@groups_blueprint.protect(auth=True, right=GROUP_DELETE_RIGHT)
@groups_blueprint.parse_parameters(GroupDeletionParameters)
@handle_route_errors("while deleting the UserGroup with ID:{public_id}")
def delete_cmdb_user_group(public_id: int, params: GroupDeletionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP ``DELETE`` route to remove a CmdbUserGroup with optional user redistribution

    Protected bootstrap groups (admin / user group) are refused up front, before any member
    redistribution, so a rejected delete never leaves users half-moved or half-deleted.
    Every member loses the group. A member in other groups too keeps them and nothing else happens to them; the
    ``params.action`` decides about the **sole** members, whose only group it is:
      * ``MOVE`` — they are put into the group named by ``params.group_id``; that target group must exist
      * ``DELETE`` — they are deleted alongside the group, with their settings; the bootstrap admin user is
        protected and the request is refused if it would be deleted
      * ``None`` — allowed only while the group is nobody's only group; otherwise refused (400), since those
        members would be left with no group
    ``GET /groups/<id>/usage`` counts both (``members``, ``sole_members``)

    Whatever the action, the delete is refused (400) while the LDAP settings name the group (its default group or a
    mapping row). The access assignments granting to the group are deleted (counted in the answer's
    ``assignments_deleted``), inside the same ledger - which needs the assignment edit right (403).
    ``GET /groups/<id>/usage`` answers the same census beforehand

    Every refusal runs before anything is written. The writes - the redistribution
    (``redistribute_members``), then the group delete - are recorded in a WriteLedger first, so a failure
    part-way is undone: every changed group list written back, deleted members and their settings re-inserted, the
    group re-inserted. A user put into the group between the redistribution and the group delete is not
    redistributed (an accepted, admin-only race)

    Status codes:
        202 ACCEPTED: Deleted; body is the serialized deleted group and ``assignments_deleted``
        403 FORBIDDEN: ``MOVE`` into the administrator group by a caller outside it, or assignments to delete
            without the assignment edit right
        400 BAD_REQUEST: Protected group (the administrator group; in every cloud build the default user group
            too), ``action`` is not a ``GroupDeleteMode`` member (refused by
            the parameter parsing, before any side effect), no ``action`` while the group is some member's only
            group, the group
            still named by the LDAP settings,
            ``MOVE`` requested without a target ``group_id`` or into the group being deleted, the admin
            user is a member on ``DELETE``, or a read failed at the manager layer
        404 NOT_FOUND: Source group not found, or ``MOVE`` target group not found
        500: A write failed (after its undo), the undo could not finish (naming what is still in
            effect), or an unexpected error

    Args:
        public_id (int): public_id of the CmdbUserGroup to delete
        params (GroupDeletionParameters): ``action`` + optional ``group_id``, parsed from the query string
        request_user (CmdbUser): User making the request (injected by ``@insert_request_user``)

    Returns:
        Response: ``DeleteSingleResponse`` carrying the serialization of the deleted group
    """
    try:
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        settings_manager: UserSettingsManager = ManagerProvider.get_manager(ManagerType.USER_SETTINGS,
                                                                            request_user)

        to_delete_group: CmdbUserGroup | None = groups_manager.get_group(public_id)

        if not to_delete_group:
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        # Refuse protected bootstrap groups up front, before any user-redistribution side effects
        abort_if_protected_group(groups_manager, public_id, current_app.cloud_mode)

        # For a MOVE this validates the target id is present, exists and is not this group (400 / 404)
        resolve_move_target(groups_manager, params.action, params.group_id, public_id)

        # Moving the members into the administrator group makes them administrators - an administrator's decision
        if params.action == GroupDeleteMode.MOVE and params.group_id == ADMIN_GROUP_ID:
            abort_unless_administrator(request_user, ASSIGN_ADMIN_GROUP_ACTION)
        # Nor into a group holding more than the caller - judged when the move adds anyone (its sole members)
        if params.action == GroupDeleteMode.MOVE and users_manager.read_group_members(public_id)[1]:
            abort_if_adding_groups_beyond(request_user, [params.group_id])

        # No action leaves the members as they are - refused while there are any, before anything is written
        abort_if_members_would_be_stranded(users_manager, public_id, params.action)
        abort_if_admin_would_be_deleted(users_manager, public_id, params.action)
        # Its access assignments go with it - which needs the assignment edit right
        guard_group_delete(request_user, public_id)

        # The LDAP settings naming the group keep it - members are the action's
        auth_settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)
        abort_if_group_in_use(read_group_usage(public_id, (users_manager, auth_settings_manager)), public_id)

        # The stored document, for the undo to re-insert: the model above resolves the rights, the store keeps names
        group_snapshot: dict[str, Any] | None = groups_manager.get_item(public_id, as_dict=True)

        if not group_snapshot:
            abort(404, f"The UserGroup with ID:{public_id} was not found!")

        assignments_manager: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS,
                                                                                    request_user)
        deleted_assignments: list[int] = []

        def _delete_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
            member_ids, sole_ids = users_manager.read_group_members(public_id)
            deleted_ids: list[int] = sole_ids if params.action == GroupDeleteMode.DELETE else []

            # Every member loses the group; the action decides about those whose only group it is
            redistribute_members(ledger, (users_manager, settings_manager), public_id, params.action, params.group_id)

            # Its access assignments grant to no one once it is gone - each recorded in the access change history, from
            # the one read the delete made, in the shape every assignment entry records
            priors: list[dict[str, Any]] = as_model_json(
                CmdbAccessAssignment, delete_group_assignments(ledger, assignments_manager, public_id))
            deleted_assignments.append(len(priors))
            record_changes(ChangeContext(request_user, HistoryKind.ASSIGNMENT, source=HistorySource.GROUP_DELETE),
                           [(HistoryAction.DELETE, prior[AccessAssignmentKey.PUBLIC_ID.value], prior, None,
                             [public_id]) for prior in priors], ledger)

            ledger.deleted(groups_manager, public_id, group_snapshot)
            groups_manager.delete_group(public_id, cloud_mode=current_app.cloud_mode)

            # Its person group is unmapped; the members' persons follow their new groups, a deleted one's is unlinked
            result: SyncResult = sync_user_group_deleted(context, ledger, public_id)
            result.merge(sync_regrouped_users(
                context, ledger, sorted(set(member_ids) - set(deleted_ids)), sorted(deleted_ids),
            ))

            return result

        write_with_person_sync(request_user, _delete_and_sync, GROUP_DELETE_UNDO_INCOMPLETE_MSG)

        return DeleteSingleResponse(CmdbUserGroup.to_json(to_delete_group),
                                    extra={ASSIGNMENTS_DELETED_KEY: sum(deleted_assignments)}).make_response()
    except UsersManagerAdminMemberError as err:
        # The backstop of the pre-check: the admin was put into the group after it ran. Nothing was written
        LOGGER.error("[delete_cmdb_user_group] UsersManagerAdminMemberError: %s", err, exc_info=True)
        abort(400, GROUP_ADMIN_MEMBER_MSG)
    except UsersManagerGetError as err:
        LOGGER.error("[delete_cmdb_user_group] UsersManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve users which are in the UserGroup with ID: {public_id}!")
    except GroupsManagerGetError as err:
        LOGGER.error("[delete_cmdb_user_group] GroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the UserGroup with ID:{public_id}!")
