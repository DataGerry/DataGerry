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
Implementation of all API routes for the CmdbObjectGroups

Every route here is ADMIN-level and rights-protected. Two things are worth knowing before changing
them:

**``group_type`` decides what ``assigned_ids`` holds** - CmdbObject ids for a STATIC group, CmdbType
ids for a DYNAMIC one - and the schema now refuses any third value, because the two cleanup paths that
keep ``assigned_ids`` free of deleted ids each select the groups they maintain by mode.

**Deleting a group deletes ISMS documents.** ``ObjectGroupsManager.delete_with_follow_up`` removes every
IsmsRiskAssessment that assesses the group and every IsmsControlMeasureAssignment belonging to those
assessments. The route neither warns nor reports how many went with it
"""
from logging import Logger, getLogger
from typing import Any

from flask import request, abort
from werkzeug import Response

from cmdb.manager import ObjectGroupsManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType

from cmdb.models.user_model import CmdbUser
from cmdb.models.object_group_model import CmdbObjectGroup
from cmdb.framework.results import IterationResult
from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    abort_if_too_large,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.rest_api.responses import (
    InsertSingleResponse,
    GetMultiResponse,
    GetSingleResponse,
    UpdateSingleResponse,
    DeleteSingleResponse,
)

from cmdb.errors.manager.object_groups_manager import (
    ObjectGroupsManagerInsertError,
    ObjectGroupsManagerGetError,
    ObjectGroupsManagerUpdateError,
    ObjectGroupsManagerDeleteError,
    ObjectGroupsManagerIterationError,
)
from cmdb.interface.rest_api.routes.routes_helper import request_wants_body, update_item_from_payload, pin_public_id
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

object_group_blueprint = APIBlueprint('object_group', __name__)

# ---------------------------------------------------- CRUD-CREATE --------------------------------------------------- #

@object_group_blueprint.route('/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@object_group_blueprint.protect(auth=True, right='base.framework.objectGroup.add')
@object_group_blueprint.validate(build_write_schema(CmdbObjectGroup.SCHEMA))
@handle_route_errors("while creating the ObjectGroup")
def insert_cmdb_object_group(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route to insert an CmdbObjectGroup into the database

    Args:
        data (CmdbObjectGroup.SCHEMA): Data of the CmdbObjectGroup which should be inserted
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 400 if the CmdbObjectGroup could not be written, 500 if it could not be read back
                       back, 500 on any unexpected error

    Returns:
        InsertSingleResponse: The new CmdbObjectGroup and its public_id
    """
    try:
        object_groups_manager: ObjectGroupsManager = ManagerProvider.get_manager(
            ManagerType.OBJECT_GROUP,
            request_user
        )

        result_id: int = object_groups_manager.insert_item(data)

        created_object_group: dict[str, Any] = object_groups_manager.get_item(result_id, as_dict=True)

        if not created_object_group:
            abort(404, "Could not retrieve the created ObjectGroup from the database!")

        return InsertSingleResponse(created_object_group, result_id).make_response()
    except ObjectGroupsManagerInsertError as err:
        abort_if_too_large(err)
        LOGGER.error("[insert_cmdb_object_group] ObjectGroupsManagerInsertError: %s", err, exc_info=True)
        abort(400, "Could not insert the new ObjectGroup in the database!")
    except ObjectGroupsManagerGetError as err:
        LOGGER.error("[insert_cmdb_object_group] ObjectGroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the created ObjectGroup from the database!")

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@object_group_blueprint.route('/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@object_group_blueprint.protect(auth=True, right='base.framework.objectGroup.view')
@object_group_blueprint.parse_collection_parameters()
@handle_route_errors("while retrieving the ObjectGroups")
def get_cmdb_object_groups(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for getting multiple CmdbObjectGroups

    Args:
        params (CollectionParameters): Filter for requested CmdbObjectGroups
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 500 if the CmdbObjectGroups could not be read (400 for a malformed filter) or on any
            unexpected error. A database
            outage is answered by the app's handlers (503 / 423)

    Returns:
        GetMultiResponse: All the CmdbObjectGroups matching the CollectionParameters
    """
    try:
        body: bool = request_wants_body()

        object_groups_manager: ObjectGroupsManager = ManagerProvider.get_manager(
            ManagerType.OBJECT_GROUP,
            request_user
        )

        builder_params = BuilderParameters(**CollectionParameters.get_builder_params(params))
        iteration_result: IterationResult[CmdbObjectGroup] = object_groups_manager.iterate_items(builder_params)

        object_groups_list: list[dict[str, Any]] = [
            CmdbObjectGroup.to_json(object_group) for object_group in iteration_result.results
        ]

        api_response = GetMultiResponse(
            object_groups_list,
            iteration_result.total,
            params,
            request.url,
            body
        )

        return api_response.make_response()
    except ObjectGroupsManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_object_groups] ObjectGroupsManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve ObjectGroups from the database!")


@object_group_blueprint.route('/<int:public_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@object_group_blueprint.protect(auth=True, right='base.framework.objectGroup.view')
@handle_route_errors("while retrieving the ObjectGroup with ID:{public_id}")
def get_cmdb_object_group(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to retrieve a single CmdbObjectGroup

    Args:
        public_id (int): public_id of the CmdbObjectGroup
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if no CmdbObjectGroup carries the public_id, 500 if it could not be read,
                       500 on any unexpected error

    Returns:
        GetSingleResponse: The requested CmdbObjectGroup
    """
    try:
        object_groups_manager: ObjectGroupsManager = ManagerProvider.get_manager(
            ManagerType.OBJECT_GROUP,
            request_user
        )

        requested_object_group: dict[str, Any] | None = object_groups_manager.get_item(public_id, as_dict=True)

        if not requested_object_group:
            abort(404, f"The ObjectGroup with ID:{public_id} was not found!")

        return GetSingleResponse(requested_object_group, body=request_wants_body()).make_response()
    except ObjectGroupsManagerGetError as err:
        LOGGER.error("[get_cmdb_object_group] ObjectGroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the ObjectGroup with ID: {public_id} from the database!")

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@object_group_blueprint.route('/<int:public_id>', methods=['PUT', 'PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@object_group_blueprint.protect(auth=True, right='base.framework.objectGroup.edit')
@object_group_blueprint.validate(build_write_schema(CmdbObjectGroup.SCHEMA))
@handle_route_errors("while updating the ObjectGroup with ID:{public_id}")
def update_cmdb_object_group(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `PUT`/`PATCH` route to update a single CmdbObjectGroup

    Args:
        public_id (int): public_id of the CmdbObjectGroup which should be updated
        data (CmdbObjectGroup.SCHEMA): New CmdbObjectGroup data
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if no CmdbObjectGroup carries the public_id, 400 if the write fails,
                       500 on any unexpected error

    Returns:
        UpdateSingleResponse: The new data of the CmdbObjectGroup
    """
    try:
        object_groups_manager: ObjectGroupsManager = ManagerProvider.get_manager(
            ManagerType.OBJECT_GROUP,
            request_user
        )

        to_update_object_group: dict[str, Any] | None = object_groups_manager.get_item(public_id, as_dict=True)

        if not to_update_object_group:
            abort(404, f"The ObjectGroup with ID:{public_id} was not found!")
        pin_public_id(data, public_id)

        stored: dict[str, Any] = update_item_from_payload(object_groups_manager, public_id, CmdbObjectGroup, data)

        return UpdateSingleResponse(stored).make_response()
    except ObjectGroupsManagerGetError as err:
        LOGGER.error("[update_cmdb_object_group] ObjectGroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the ObjectGroup with ID: {public_id} from the database!")
    except ObjectGroupsManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[update_cmdb_object_group] ObjectGroupsManagerUpdateError: %s", err, exc_info=True)
        abort(400, f"Failed to update the ObjectGroup with ID: {public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@object_group_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@object_group_blueprint.protect(auth=True, right='base.framework.objectGroup.delete')
@handle_route_errors("while deleting the ObjectGroup with ID:{public_id}")
def delete_cmdb_object_group(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `DELETE` route to delete a single CmdbObjectGroup

    Args:
        public_id (int): public_id of the CmdbObjectGroup which should be deleted
        request_user (CmdbUser): User requesting this data

    Raises:
        HTTPException: 404 if no CmdbObjectGroup carries the public_id, 400 if the read or the
                       deletion (including its IsmsRiskAssessment cascade) fails, 500 on any
                       unexpected error

    Returns:
        DeleteSingleResponse: The deleted CmdbObjectGroup data
    """
    try:
        object_groups_manager: ObjectGroupsManager = ManagerProvider.get_manager(
            ManagerType.OBJECT_GROUP,
            request_user
        )

        to_delete_object_group: dict[str, Any] | None = object_groups_manager.get_item(public_id, as_dict=True)

        if not to_delete_object_group:
            abort(404, f"The ObjectGroup with ID:{public_id} was not found!")

        object_groups_manager.delete_with_follow_up(public_id)

        return DeleteSingleResponse(to_delete_object_group).make_response()
    except ObjectGroupsManagerDeleteError as err:
        LOGGER.error("[delete_cmdb_object_group] ObjectGroupsManagerDeleteError: %s", err, exc_info=True)
        abort(400, f"Failed to delete the ObjectGroup with ID:{public_id}!")
    except ObjectGroupsManagerGetError as err:
        LOGGER.error("[delete_cmdb_object_group] ObjectGroupsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the ObjectGroup with ID:{public_id} from the database!")
