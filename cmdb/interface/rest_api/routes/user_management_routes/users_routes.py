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
Implementation of all API routes for CmdbUsers

The user rights manage users; they do not make the caller an administrator. Only a member of the administrator
group may create a user in it, move a user into it, change an administrator's administrative fields or password, or
delete an administrator (**403** otherwise), and the group never loses its last active member (**400**) - see
``users_helper``
"""
from logging import Logger, getLogger
from typing import Any
from datetime import datetime, timezone

from flask import abort, request, current_app
from werkzeug import Response

from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager import (
    GroupsManager,
    SecurityManager,
    UsersManager,
)

from cmdb.framework.results import IterationResult
from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.person_sync.sync_engine import SyncContext, SyncResult, sync_user, sync_user_deleted
from cmdb.models.group_model import EffectiveRights
from cmdb.models.user_model import CmdbUser, CmdbUserKey
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    abort_if_too_large,
    handle_manager_errors,
    handle_route_errors,
    insert_request_user,
    user_has_right,
    verify_api_access,
)
from cmdb.interface.rest_api.routes.user_management_routes.group_membership_guard import (
    abort_if_adding_groups_beyond,
    added_group_ids,
)
from cmdb.interface.rest_api.routes.user_management_routes.users_helper import (
    abort_unless_administrator,
    complete_user_update,
    guard_administrator_create,
    guard_administrator_update,
    guard_bootstrap_administrator,
    guard_last_administrator,
    guard_user_update,
    is_administrator,
    prepare_cloud_user,
    with_canonical_group_ids,
    with_retired_user_keys,
)
from cmdb.interface.rest_api.routes.user_management_routes.users_constants import (
    CHANGE_ADMINISTRATOR_PASSWORD_ACTION,
    USER_NOT_READABLE_MESSAGE,
    DELETE_ADMINISTRATOR_ACTION,
    ROUTE_HANDLED_FIELDS,
    USER_CREATED_NOT_READABLE_MESSAGE,
    USER_NAME_TAKEN_MESSAGE,
    USER_GROUPS_NOT_READABLE_MESSAGE,
    USER_NOT_FOUND_MESSAGE,
    UserAccessRight,
    UserRightsKey,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.class_schema.write_schema_helper import build_update_schema, build_write_schema
from cmdb.security.auth.auth_module import AuthModule
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.responses import (
    DeleteSingleResponse,
    UpdateSingleResponse,
    InsertSingleResponse,
    GetMultiResponse,
    GetSingleResponse,
)

from cmdb.errors.manager.groups_manager import GroupsManagerGetError
from cmdb.errors.manager.users_manager import (
    UsersManagerGetError,
    UsersManagerInsertError,
    UsersManagerIterationError,
    UsersManagerUpdateError,
    UsersManagerDeleteError,
)
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import USER_GROUP_LABEL
from cmdb.interface.rest_api.routes.user_management_routes.person_sync_hook_helper import write_with_person_sync
from cmdb.interface.iteration_error_answer import abort_on_iteration_error
from cmdb.interface.rest_api.routes.routes_helper import (
    abort_on_unknown_references,
    abort_if_duplicate,
    abort_if_taken,
    build_searchable_builder_params,
    request_wants_body,
    pin_public_id,
    require_created_item,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: The CmdbUser columns the user table offers a search box over
USER_SEARCHABLE_FIELDS: tuple[str, ...] = ('public_id', 'user_name', 'first_name', 'last_name', 'email')

users_blueprint = APIBlueprint('users', __name__)

# The request schema of the update: no defaults and no required keys - a key the body leaves out keeps the stored
# value (``complete_user_update``) - and without the keys the route takes from elsewhere (``ROUTE_HANDLED_FIELDS``)
USER_UPDATE_SCHEMA: dict[str, Any] = with_retired_user_keys(build_update_schema(
    CmdbUser.SCHEMA, {field.value for field in ROUTE_HANDLED_FIELDS}, all_optional=True,
))

# The request schema of the create - both refuse the retired single ``group_id`` (400) rather than dropping it
USER_CREATE_SCHEMA: dict[str, Any] = with_retired_user_keys(build_write_schema(CmdbUser.SCHEMA))

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

@users_blueprint.route('/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.ADD.value)
@users_blueprint.validate(USER_CREATE_SCHEMA)
@handle_route_errors("while creating the new User")
def insert_cmdb_user(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route to insert a CmdbUser into the database

    The user_name is unique, compared exactly as sent: a pre-check names the clash, and the unique index
    refuses a concurrent create of the same name with the same message

    Args:
        data (CmdbUser.SCHEMA): Data of a new CmdbUser

    Raises:
        HTTPException: 400 when the body fails the schema, a group id names no UserGroup or the user_name is
            taken; 403 when a non-administrator names the administrator group; 500 when the insert
            fails for any other reason (an outage is never reported as a taken name), when the created
            user cannot be read back, or on an unexpected error

    Returns:
        InsertSingleResponse: Insert response with the new CmdbUser and the corresponding public_id
    """
    try:
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        security_manager: SecurityManager = ManagerProvider.get_manager(ManagerType.SECURITY, request_user)
        groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

        data = with_canonical_group_ids(data)

        # A user in a group that does not exist authenticates and is refused every right, without a word why
        abort_on_unknown_references(groups_manager, data[CmdbUserKey.GROUP_IDS.value], USER_GROUP_LABEL)

        # Only an administrator creates an administrator
        guard_administrator_create(request_user, data)
        # Nor puts a user into a group holding more than the caller - a new account is no way around it
        abort_if_adding_groups_beyond(request_user, data[CmdbUserKey.GROUP_IDS.value])

        user_password = data['password']
        data['password'] = security_manager.generate_hmac(data['password'])
        data[CmdbUserKey.REGISTRATION_TIME.value] = datetime.now(timezone.utc)

        # Cloud-mode-only preparation (database binding, unique email, local users file). No-op otherwise
        prepare_cloud_user(
            data,
            user_password,
            request_user,
            users_manager,
            current_app.cloud_mode,
            current_app.local_mode,
        )

        user_name: str = data[CmdbUserKey.USER_NAME.value]
        taken_message: str = USER_NAME_TAKEN_MESSAGE.format(user_name=user_name)

        abort_if_taken(users_manager, {CmdbUserKey.USER_NAME.value: user_name}, taken_message)
        created: list[CmdbUser] = []

        def _insert_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
            try:
                result_id: int = users_manager.insert_user(data)
            except UsersManagerInsertError as err:
                # The unique index is what stops a concurrent create of the same name; any other failure of the
                # insert is the server's (500), never a taken name
                abort_if_too_large(err)
                LOGGER.error("[insert_cmdb_user] %s", err, exc_info=True)
                abort_if_duplicate(err, taken_message)

            ledger.inserted(users_manager, result_id)
            created.append(require_created_item(users_manager.get_user(result_id), USER_CREATED_NOT_READABLE_MESSAGE))

            # The user is mirrored into its person in the same breath - a failed sync takes the user back
            return sync_user(context, ledger, created[0])

        write_with_person_sync(request_user, _insert_and_sync)
        created_user: CmdbUser = created[0]
        result_id: int = created_user.public_id

        return InsertSingleResponse(CmdbUser.to_public_json(created_user), result_id).make_response()
    except UsersManagerGetError as err:
        LOGGER.error("[insert_cmdb_user] %s", err, exc_info=True)
        abort(500, "Failed to retrieve the created User from the database!")

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@users_blueprint.route('/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.VIEW.value)
@users_blueprint.parse_collection_parameters()
@handle_route_errors("while iterating the requested Users")
def get_cmdb_users(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for retrieving multiple CmdbUsers with a filter

    Args:
        params (CollectionParameters): Passed parameters over the http query string
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 500 if the CmdbUsers could not be read (400 for a malformed filter), 503 when the read ran
                       past its time budget, 500 on any
                       unexpected error - a lost connection (503) or a lock timeout (423) is answered by the app's
                       handlers

    Returns:
        GetMultiResponse: The CmdbUsers matching the given filter
    """
    try:
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)

        builder_params: BuilderParameters = build_searchable_builder_params(params, USER_SEARCHABLE_FIELDS)

        iteration_result: IterationResult[CmdbUser] = users_manager.iterate(builder_params)
        users = [CmdbUser.to_public_json(user) for user in iteration_result.results]

        api_response = GetMultiResponse(users,
                                        total=iteration_result.total,
                                        params=params,
                                        url=request.url,
                                        body=request_wants_body())

        return api_response.make_response()
    except UsersManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_users] %s", err, exc_info=True)
        abort_on_iteration_error(err, "Could not iterate the requested Users!")


@users_blueprint.route('/<int:public_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.VIEW.value, excepted={'public_id': 'public_id'})
@handle_route_errors("while retrieving User with ID: {public_id}")
@handle_manager_errors({UsersManagerGetError: USER_NOT_READABLE_MESSAGE})
def get_cmdb_user(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for a single CmdbUser

    Args:
        public_id (int): public_id of the requested CmdbUser
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 500 when the stored user cannot be read (the read failed or the model refuses the document);
                       404 when the user does not exist; 500 on an unexpected error

    Returns:
        GetSingleResponse: Raw data of the requested CmdbUser
    """
    users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)

    requested_user = users_manager.get_user(public_id)

    if not requested_user:
        abort(404, USER_NOT_FOUND_MESSAGE.format(public_id=public_id))

    return GetSingleResponse(CmdbUser.to_public_json(requested_user), body=request_wants_body()).make_response()


@users_blueprint.route('/<int:public_id>/rights', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.VIEW.value, excepted={'public_id': 'public_id'})
@handle_route_errors("while retrieving the rights of the User with ID: {public_id}")
@handle_manager_errors({UsersManagerGetError: USER_NOT_READABLE_MESSAGE})
def get_cmdb_user_rights(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for the rights a CmdbUser holds through all of its groups

    The union ``protect`` judges that user's requests by (``EffectiveRights``): every right any of the user's groups
    holds, each once, in the shape ``GET /groups/<id>`` answers a group's rights in - a wildcard right stays a
    wildcard. Readable like the user itself: by a holder of ``base.user-management.user.view``, or by the user for
    their own record. A group the user names that does not exist adds nothing and is not among the ``group_ids``

    Args:
        public_id (int): public_id of the CmdbUser
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 500 when the stored user cannot be read; 403 when the caller neither holds the right nor reads
            themselves; 404 when the user does not exist; 500 when the user's groups cannot be read, or on an
            unexpected error

    Returns:
        GetSingleResponse: ``public_id``, ``group_ids`` (the groups the rights come from) and ``rights``
    """
    users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
    groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

    requested_user: CmdbUser | None = users_manager.get_user(public_id)

    if not requested_user:
        abort(404, USER_NOT_FOUND_MESSAGE.format(public_id=public_id))

    try:
        rights: EffectiveRights = EffectiveRights(groups_manager.get_groups(requested_user.group_ids))
    except GroupsManagerGetError as err:
        LOGGER.error("[get_cmdb_user_rights] %s", err, exc_info=True)
        abort(500, USER_GROUPS_NOT_READABLE_MESSAGE.format(public_id=public_id))

    return GetSingleResponse({
        UserRightsKey.PUBLIC_ID.value: public_id,
        UserRightsKey.GROUP_IDS.value: rights.group_ids,
        UserRightsKey.RIGHTS.value: rights.rights_json(),
    }, body=request_wants_body()).make_response()

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@users_blueprint.route('/<int:public_id>', methods=['PUT', 'PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.EDIT.value, excepted={'public_id': 'public_id'})
@users_blueprint.validate(USER_UPDATE_SCHEMA)
@handle_route_errors("while updating the User with ID:{public_id}")
@handle_manager_errors({UsersManagerGetError: USER_NOT_READABLE_MESSAGE})
def update_cmdb_user(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `PUT`/`PATCH` route to update a single CmdbUser

    A key the body leaves out keeps the stored value - every key, ``user_name`` and ``group_ids`` included, none is
    required (``USER_UPDATE_SCHEMA`` has no defaults and no required keys, and ``complete_user_update`` fills the rest
    from the stored user before any guard runs); a key the body sends replaces the stored value. The
    ``registration_time`` and the ``public_id`` are never taken from the body. PUT and PATCH behave alike. Two kinds of
    caller reach it: a holder of
    ``base.user-management.user.edit``, and a user editing their OWN record without that right (the
    ``excepted`` carve-out on the decorator). `guard_user_update` decides which fields each may change:
    a self-edit may change only the profile fields (names, email, image); nobody changes the tenant
    ``database``, the ``config_items_limit`` or the ``password`` here, and the stored digest is kept. In cloud mode
    the ``email`` and the ``user_name`` are the Service Portal's and nobody changes them here either; the groups and
    ``active`` stay editable by a holder of the right, under the same guards as on premise.
    A body that sends the user back unchanged apart from what the caller may edit is accepted

    Args:
        public_id (int): public_id of the CmdbUser which should be updated
        data (CmdbUser.SCHEMA): New values for the CmdbUser
        request_user (CmdbUser): The user issuing the request

    Raises:
        HTTPException: 400 when the body changes a field the caller may not change (in cloud mode also the email or
            the user_name), carries a password,
            names a group id no UserGroup carries (the stored ones included - a user left in a deleted group
            is refused on every save until an administrator picks existing groups),
            or renames the user onto a user_name another user holds (by the pre-check or, under a
            concurrent write, by the unique index), or would take the bootstrap administrator (public_id 1) out
            of the administrator group, or would demote / deactivate the last active administrator,
            or when the stored user - or a user the rules read - cannot be read;
            403 when the caller neither holds the right nor edits themselves, or is no administrator and assigns
            the administrator group or changes an administrator's administrative field; 404 when the user does not
            exist; 500 when the update fails for any other reason,
            or on an unexpected error

    Returns:
        UpdateSingleResponse: The updated raw data of the CmdbUser
    """
    users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
    groups_manager: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

    to_update_user = users_manager.get_user(public_id)

    if not to_update_user:
        abort(404, USER_NOT_FOUND_MESSAGE.format(public_id=public_id))

    # Before every guard: each judges a whole user, so an omitted key is never a change (nor a demotion), and the
    # groups in their stored order, so a reordered list is no change either
    data = with_canonical_group_ids(complete_user_update(data, to_update_user))

    guard_user_update(
        to_update_user,
        data,
        # The question protect asked before its carve-out - answered from the group it already read
        may_administer=user_has_right(UserAccessRight.EDIT.value, request_user),
        cloud_mode=current_app.cloud_mode,
    )
    # The administrator group is administered by administrators, never left by the bootstrap administrator, and
    # never left without an active member
    guard_administrator_update(request_user, to_update_user, data)
    guard_bootstrap_administrator(to_update_user, data)
    guard_last_administrator(users_manager, to_update_user, data)
    pin_public_id(data, public_id)

    # Every group the user is written into must exist - a self-edit keeps the stored ones, which are checked too
    abort_on_unknown_references(groups_manager, data[CmdbUserKey.GROUP_IDS.value], USER_GROUP_LABEL)
    # No group added beyond the caller - the groups the user keeps are not judged
    abort_if_adding_groups_beyond(request_user,
                                  added_group_ids(to_update_user.group_ids, data[CmdbUserKey.GROUP_IDS.value]))

    # After the guard: a self-edit has had its user_name pinned to the stored one, which excludes itself
    user_name: str = data[CmdbUserKey.USER_NAME.value]
    taken_message: str = USER_NAME_TAKEN_MESSAGE.format(user_name=user_name)

    abort_if_taken(users_manager, {CmdbUserKey.USER_NAME.value: user_name}, taken_message, exclude_id=public_id)

    user = CmdbUser.from_data(data=data)
    # The stored document, digest included, for the undo should the sync fail
    stored_document: dict[str, Any] | None = users_manager.get_one(public_id)

    def _update_and_sync(ledger: WriteLedger, context: SyncContext) -> SyncResult:
        try:
            users_manager.update_user(public_id, user)
        except UsersManagerUpdateError as err:
            # A rename that loses the race to a concurrent write is refused by the same unique index; any
            # other failure of the update is the server's (500)
            abort_if_too_large(err)
            LOGGER.error("[update_cmdb_user] %s", err, exc_info=True)
            abort_if_duplicate(err, taken_message)

        ledger.updated(users_manager, public_id, stored_document or {})

        # The person follows its user - a failed sync takes the update back
        return sync_user(context, ledger, require_created_item(users_manager.get_user(public_id),
                                                               USER_NOT_READABLE_MESSAGE))

    write_with_person_sync(request_user, _update_and_sync)

    return UpdateSingleResponse(CmdbUser.to_public_json(user)).make_response()


@users_blueprint.route('/<int:public_id>/password', methods=['PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.EDIT.value, excepted={'public_id': 'public_id'})
@handle_route_errors("while changing the password for User with ID: {public_id}")
@handle_manager_errors({UsersManagerGetError: USER_NOT_READABLE_MESSAGE})
def change_cmdb_user_password(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `PATCH` route for changing the password of a CmdbUser

    Only for a user whose password DataGerry OWNS. A user authenticated by an external directory is
    refused with a 400: its provider never reads a stored digest, so the change would not affect that
    user's login - and storing one would create a SECOND way in, because the local provider only
    refuses such a user while it carries no password, and the login falls back through every active
    provider (``AuthModule.authenticate_with_any_provider``)

    Args:
        public_id (int): public_id of the CmdbUser

    Raises:
        HTTPException: 400 when no password is supplied, the user's provider owns its passwords elsewhere or the
            stored user cannot be read; 403 when a non-administrator changes an administrator's password; 404 when
            the user does not exist

    Returns:
        UpdateSingleResponse: The CmdbUser with new password
    """
    try:
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)
        security_manager: SecurityManager = ManagerProvider.get_manager(ManagerType.SECURITY, request_user)

        to_update_user = users_manager.get_user(public_id)

        if not to_update_user:
            abort(404, USER_NOT_FOUND_MESSAGE.format(public_id=public_id))

        # An administrator's password is set by an administrator only - else it is the way to become one
        if is_administrator(to_update_user):
            abort_unless_administrator(request_user, CHANGE_ADMINISTRATOR_PASSWORD_ACTION)

        if not AuthModule.provider_owns_passwords(to_update_user.authenticator):
            abort(
                400,
                f"The password of User with ID: {public_id} is managed by "
                f"{to_update_user.authenticator} and cannot be changed here!"
            )

        new_password = (request.json or {}).get('password')

        if not new_password:
            abort(400, "A new password is required to change the password!")

        to_update_user.password = security_manager.generate_hmac(new_password)
        users_manager.update_user(public_id, to_update_user)

        return UpdateSingleResponse(CmdbUser.to_public_json(to_update_user)).make_response()
    except UsersManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[change_cmdb_user_password] %s", err, exc_info=True)
        abort(400, f"Failed to change the password for User with ID: {public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@users_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@users_blueprint.protect(auth=True, right=UserAccessRight.DELETE.value)
@handle_route_errors("while trying to delete the User with ID: {public_id}")
@handle_manager_errors({UsersManagerGetError: USER_NOT_READABLE_MESSAGE})
def delete_cmdb_user(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `DELETE` route to delete a single CmdbUser

    Args:
        public_id (int): public_id of the CmdbUser

    Raises:
        HTTPException: 400 when the user is the bootstrap administrator or the last active administrator, the
            delete fails, or the stored user - or the other administrators the last-administrator rule counts -
            cannot be read; 403 when a non-administrator deletes an administrator; 404 when the user does not
            exist (a user that exists but cannot be read is the 500, never this 404)

    Returns:
        DeleteSingleResponse: Raw data of the deleted CmdbUser
    """
    try:
        users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, request_user)

        to_delete_user = users_manager.get_user(public_id)

        if not to_delete_user:
            abort(404, USER_NOT_FOUND_MESSAGE.format(public_id=public_id))

        # Only an administrator deletes an administrator, and never the last active one
        if is_administrator(to_delete_user):
            abort_unless_administrator(request_user, DELETE_ADMINISTRATOR_ACTION)

        guard_last_administrator(users_manager, to_delete_user, None)

        def _sync_and_delete(ledger: WriteLedger, context: SyncContext) -> SyncResult:
            # The person is unlinked first: the delete is the last write, so a failed delete undoes the sync, and a
            # deleted user has nothing to undo
            result: SyncResult = sync_user_deleted(context, ledger, public_id)
            users_manager.delete_user(public_id)

            return result

        write_with_person_sync(request_user, _sync_and_delete)

        return DeleteSingleResponse(raw=CmdbUser.to_public_json(to_delete_user)).make_response()
    except UsersManagerDeleteError as err:
        LOGGER.error("[delete_cmdb_user] %s", err, exc_info=True)
        abort(400, f"Failed to delete User with ID: {public_id}!")
