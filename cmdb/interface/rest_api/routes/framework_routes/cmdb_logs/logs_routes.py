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
REST API endpoints for the ``/logs`` resource (CmdbObjectLog read + delete)

Exposes the single-log read, the list endpoints (logs by object, deleted-action logs, and the
object-still-exists vs object-deleted split via the framework.objects join) plus the
corresponding-edit-log lookup and single-log delete. Every handler delegates its query work to
``LogsManager``; the list handlers share ``logs_helper.build_object_logs_response``.

Two properties of the underlying collection shape these routes:

    - ``framework.logs`` is keyed by ``log_type`` and holds every log kind that is not stored in its
      own collection. In practice only ``CmdbObjectLog`` is written there today, but every query filters
      on ``log_type`` anyway - the lists in their match, the reads by id through
      ``LogsManager.get_object_log``, so a document of another kind is a 404 there - and a handler must
      still not assume an object-log field (such as ``object_id``) is present on what it read
    - every route answers a log in the model's shape (``logs_helper.serialize_object_log``), the single
      reads included, so a log looks the same wherever it is read - its snapshot masked for the caller
      (``logs_snapshot_helper.mask_log_snapshots``): what it shows of other objects as a live render would
    - it only ever grows - one document per object create / edit / delete, each carrying a rendered
      snapshot of the object - so the read paths depend on the indexes ``CmdbMetaLog`` declares
      (``object_id`` + ``log_time`` + ``public_id``, and ``log_type`` + ``action`` + ``log_time`` + ``public_id``)
      rather than on a scan, and a page in date order is read off the index instead of sorted in memory

**Every route reads through the caller's access rules for the logged object's type.** A log carries the ``type_id``
of the object it records (stamped by the writer, backfilled by ``updater_20261005``); the lists hand the caller's
view permission to the manager, whose access stage matches that ``type_id`` ahead of the paging, so a hidden log is
neither listed nor counted. A single read, ``/corresponding`` and the delete answer 403 for a log of a type the
caller may not read, and ``/object/<id>`` answers 403 for an existing object the caller may not read
(see ``logs_helper``).

Every list route accepts the standard collection parameters. NOTE that ``filter`` is currently parsed
but NOT applied to the query: the frontend's log-table search therefore has
no effect server-side.
"""
from logging import Logger, getLogger
from typing import Any
from flask import request, abort
from werkzeug import Response

from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import LogsManager, ObjectsManager

from cmdb.models.user_model import CmdbUser
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.models.log_model.object_log_constants import OBJECT_LOG_TYPE
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import DefaultResponse
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_constants import (
    LogRight,
    LogKey,
    LogQueryOperator,
    OBJECT_LOGS_ACCESS_DENIED_MSG,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_access_helper import read_object_or_abort
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_helper import (
    abort_unless_log_readable,
    build_object_log_existence_query,
    build_object_logs_response,
    serialize_object_log,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_snapshot_helper import mask_log_snapshots
from cmdb.models.access_model import AccessControlPermission

from cmdb.errors.manager import BaseManagerIterationError, BaseManagerGetError, BaseManagerDeleteError
from cmdb.errors.manager.objects_manager import ObjectsManagerGetError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

logs_blueprint = APIBlueprint('logs', __name__)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@logs_blueprint.route('/<int:public_id>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@handle_route_errors("when trying to retrieve the Log with ID:{public_id}")
def get_log(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET` route to retrieve a single log by its public_id

    Answers the log in the same shape a list row has (``serialize_object_log``). Only object logs are served: a
    document of another kind with the id is a 404, as it is absent from every list

    Args:
        public_id (int): public_id of the requested log
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if no log has the given public_id, 403 if the caller may not read the logged
                       object's type, 400 on a database read error, 500 on any unexpected failure

    Returns:
        Response: A DefaultResponse wrapping the serialized log
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        requested_log: dict[str, Any] | None = logs_manager.get_object_log(public_id)

        if not requested_log:
            abort(404, f"The Log with ID:{public_id} was not found!")

        abort_unless_log_readable(requested_log, request_user)

        answered: dict[str, Any] = serialize_object_log(requested_log)
        mask_log_snapshots([answered], request_user)

        return DefaultResponse(answered).make_response()
    except BaseManagerGetError as err:
        LOGGER.error("[get_log] BaseManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the requested log from database!")


@logs_blueprint.route('/object/exists', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@logs_blueprint.parse_collection_parameters()
@handle_route_errors("when trying to retrieve existing ObjectLogs")
def get_logs_with_existing_objects(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for object logs whose referenced object still exists

    Read through the caller's access rules: a log of a type the caller may not view is neither listed nor counted.
    Existence is decided once per object, then the page is a plain filter (``build_object_log_existence_query``)

    Args:
        params (CollectionParameters): Pagination/sort parameters for the query
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 400 on a database iteration error, 503 when a read runs past its time budget, 500 on any
                       unexpected failure

    Returns:
        Response: A GetMultiResponse with the object logs whose object still exists
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        query = build_object_log_existence_query(logs_manager)

        return build_object_logs_response(logs_manager, query, params, request, request_user)
    except BaseManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_logs_with_existing_objects] BaseManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve existing ObjectLogs from database!")


@logs_blueprint.route('/object/notexists', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@logs_blueprint.parse_collection_parameters()
@handle_route_errors("when trying to retrieve Logs of deleted Objects")
def get_logs_with_deleted_objects(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for object logs whose referenced object has been deleted

    Read through the caller's access rules: a log of a type the caller may not view is neither listed nor counted.
    Existence is decided once per object, then the page is a plain filter (``build_object_log_existence_query``)

    Args:
        params (CollectionParameters): Pagination/sort parameters for the query
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 400 on a database iteration error, 503 when a read runs past its time budget, 500 on any
                       unexpected failure

    Returns:
        Response: A GetMultiResponse with the object logs whose object no longer exists
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        query = build_object_log_existence_query(logs_manager, object_exists=False)

        return build_object_logs_response(logs_manager, query, params, request, request_user)
    except BaseManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_logs_with_deleted_objects] BaseManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve Logs of deleted Objects from database!")


@logs_blueprint.route('/object/deleted', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@logs_blueprint.parse_collection_parameters()
@handle_route_errors("when trying to retrieve deleted object logs")
def get_object_delete_logs(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for logs recording an object deletion (action DELETE)

    Read through the caller's access rules: a log of a type the caller may not view is neither listed nor counted

    Args:
        params (CollectionParameters): Pagination/sort parameters for the query
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 400 on a database iteration error, 500 on any unexpected failure

    Returns:
        Response: A GetMultiResponse with the object logs whose action is DELETE
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        query: dict[str, Any] = {
            LogKey.LOG_TYPE.value: OBJECT_LOG_TYPE,
            LogKey.ACTION.value: LogAction.DELETE.value,
        }

        return build_object_logs_response(logs_manager, query, params, request, request_user)
    except BaseManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_object_delete_logs] BaseManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve the deleted object logs from database!")


@logs_blueprint.route('/object/<int:object_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@logs_blueprint.parse_collection_parameters()
@handle_route_errors("while retrieving logs for Object with ID:{object_id}")
def get_logs_by_object(object_id: int, params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for all logs belonging to a single object

    An existing object the caller may not read is refused like ``GET /objects/<id>``; the logs of an object
    that no longer exists are judged one by one, by the type each is stamped with

    Args:
        object_id (int): public_id of the object whose logs are requested
        params (CollectionParameters): Pagination/sort parameters for the query
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 403 if the object exists and the caller may not read it, 400 on a database read or
                       iteration error, 500 on any unexpected failure

    Returns:
        Response: A GetMultiResponse with all object logs referencing the given object_id
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)

        # The logs outlive their object, so a deleted one is no refusal: its logs are judged one by one
        read_object_or_abort(
            object_id, request_user, objects_manager, OBJECT_LOGS_ACCESS_DENIED_MSG.format(object_id=object_id),
        )

        # Only object logs, like every other list: the collection is shared by log_type
        query: dict[str, Any] = {LogKey.LOG_TYPE.value: OBJECT_LOG_TYPE, LogKey.OBJECT_ID.value: object_id}

        return build_object_logs_response(logs_manager, query, params, request, request_user)
    except BaseManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_logs_by_object] BaseManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, f"Failed to retrieve logs for Object with ID:{object_id}!")
    except ObjectsManagerGetError as err:
        LOGGER.error("[get_logs_by_object] ObjectsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the Object with ID:{object_id} whose logs are requested!")


@logs_blueprint.route('/<int:public_id>/corresponding', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.VIEW.value)
@handle_route_errors("while retrieving corresponding logs for ID:{public_id}")
def get_corresponding_object_log(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for the other edit logs of the same object as the given log

    Looks up the source log, then returns every other EDIT log for that object (excluding the
    source log itself via the ``$nor`` clause). The source log is read and judged like a single read (404 for no
    object log with the id, 403), and the siblings are read through the caller's access rules like every list.

    Args:
        public_id (int): public_id of the source log whose siblings are requested
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if the source log does not exist, 403 if the caller may not read the logged
                       object's type, 400 on a database read/iteration error, 500 on any unexpected failure

    Returns:
        Response: A DefaultResponse wrapping the list of corresponding object logs
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        selected_log: dict[str, Any] | None = logs_manager.get_object_log(public_id)

        if not selected_log:
            abort(404, f"The Log with ID:{public_id} was not found!")

        abort_unless_log_readable(selected_log, request_user)

        source_object_id = selected_log.get(LogKey.OBJECT_ID.value)

        # The collection is shared by log_type, so a document read by public_id alone is not
        # guaranteed to be an object log. Without this the missing key would raise a KeyError into the
        # catch-all and answer 500 instead of naming the problem
        if source_object_id is None:
            abort(400, f"The Log with ID:{public_id} does not belong to an Object!")

        query: dict[str, Any] = {
            LogKey.LOG_TYPE.value: OBJECT_LOG_TYPE,
            LogKey.OBJECT_ID.value: source_object_id,
            LogKey.ACTION.value: LogAction.EDIT.value,
            LogQueryOperator.NOR.value: [{
                LogKey.PUBLIC_ID.value: public_id
            }]
        }

        builder_params = BuilderParameters(query)

        logs = logs_manager.iterate(builder_params, request_user, AccessControlPermission.READ)
        corresponding_logs = [serialize_object_log(log) for log in logs.results]
        mask_log_snapshots(corresponding_logs, request_user)

        return DefaultResponse(corresponding_logs).make_response()
    except BaseManagerGetError as err:
        LOGGER.error("[get_corresponding_object_logs] %s: %s", type(err).__name__, err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve corresponding logs for ID:{public_id}!")
    except BaseManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_corresponding_object_logs] BaseManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, f"Failed to iterate corresponding logs for ID:{public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@logs_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@logs_blueprint.protect(auth=True, right=LogRight.DELETE.value)
@handle_route_errors("while deleting Log with ID:{public_id}")
def delete_log(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `DELETE` route to delete a single log by its public_id

    Judged by READ on the logged object's type: whoever may not see a history may not erase it either. Only object
    logs are deleted here: a document of another kind with the id is a 404

    Args:
        public_id (int): public_id of the log which should be deleted
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if no log has the given public_id, 403 if the caller may not read the logged
                       object's type, 400 on a database read/delete error, 500 on any unexpected failure

    Returns:
        Response: A DefaultResponse wrapping True when the log was deleted (the manager reports the
                  acknowledged delete as a boolean, not as a count)
    """
    try:
        logs_manager: LogsManager = ManagerProvider.get_manager(ManagerType.LOGS, request_user)

        to_delete_log: dict[str, Any] | None = logs_manager.get_object_log(public_id)

        if not to_delete_log:
            abort(404, f"The Log with ID:{public_id} was not found!")

        abort_unless_log_readable(to_delete_log, request_user)

        deleted = logs_manager.delete({LogKey.PUBLIC_ID.value: public_id})

        return DefaultResponse(deleted).make_response()
    except BaseManagerGetError as err:
        LOGGER.error("[delete_log] %s: %s", type(err).__name__, err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the log with ID:{public_id} from database!")
    except BaseManagerDeleteError as err:
        LOGGER.error("[delete_log] BaseManagerDeleteError: %s", err, exc_info=True)
        abort(400, f"Failed to delete the log with the ID:{public_id}!")
