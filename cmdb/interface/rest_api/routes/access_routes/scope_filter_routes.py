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
The ``/access/scope_filters`` routes: saved scope filters - named condition lists every editor of the assignments
shares - create, read, list, update, delete

An assignment dialog copies a filter's conditions into the assignment's scope; the assignment keeps them as copied, so
a filter's change or delete changes nobody's access. A filter grants nothing: its writes leave no access history and
keep the request's grants. Reads ask ``base.access.view`` at the ADMIN level, writes ``base.access.assignment.edit``
at SUPER_ADMIN (the tenant's setup; the cloud API key cannot write)
"""
from typing import Any

from flask import abort
from werkzeug import Response

from cmdb.utils import keep_omitted_keys
from cmdb.manager import ScopeFiltersManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.user_model import CmdbUser
from cmdb.models.access_model import CmdbScopeFilter, ScopeFilterKey
from cmdb.framework.access_rules import AccessRuleMessage, canonical_scope_filter, scope_filter_problems
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.route_utils import handle_route_errors, insert_request_user, verify_api_access
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import (
    DeleteSingleResponse,
    GetSingleResponse,
    InsertSingleResponse,
    UpdateSingleResponse,
)
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.rest_api.routes.routes_helper import (
    abort_if_duplicate,
    abort_on_problems,
    pin_public_id,
    request_wants_body,
)
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    SCOPE_FILTER_CREATE_SCHEMA,
    SCOPE_FILTER_SEARCHABLE_FIELDS,
    SCOPE_FILTER_UPDATE_SCHEMA,
    AccessRightName,
    AccessRouteMessage,
)
from cmdb.interface.rest_api.routes.access_routes.access_routes_helper import (
    as_model_json,
    list_response,
    load_or_404,
)
# -------------------------------------------------------------------------------------------------------------------- #

scope_filters_blueprint = APIBlueprint('scope_filters', __name__)

# What the 404 calls the document
LABEL: str = 'Scope filter'


def _manager(request_user: CmdbUser) -> ScopeFiltersManager:
    """
    The scope filters of the caller's database

    Args:
        request_user (CmdbUser): The caller

    Returns:
        ScopeFiltersManager: The manager
    """
    return ManagerProvider.get_manager(ManagerType.SCOPE_FILTERS, request_user)


def _judged(manager: ScopeFiltersManager, scope_filter: dict[str, Any], own_id: int | None = None) -> dict[str, Any]:
    """
    Judges a scope filter as it would be stored and answers it with its conditions canonical

    Args:
        manager (ScopeFiltersManager): The scope filters of the request's database
        scope_filter (dict[str, Any]): The filter as it would be stored - an update already completed
        own_id (int | None): The filter being updated; None for a create

    Raises:
        HTTPException: 400 naming every problem

    Returns:
        dict[str, Any]: The document to store
    """
    abort_on_problems(scope_filter_problems(manager, scope_filter, own_id))

    return canonical_scope_filter(scope_filter)


def _taken(scope_filter: dict[str, Any]) -> str:
    """
    What a lost uniqueness race on the name says

    Args:
        scope_filter (dict[str, Any]): The judged document

    Returns:
        str: The message
    """
    return AccessRuleMessage.SCOPE_FILTER_NAME_TAKEN.value.format(name=scope_filter[ScopeFilterKey.NAME.value])

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

@scope_filters_blueprint.route('', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@scope_filters_blueprint.protect(auth=True, right=AccessRightName.ASSIGNMENT_EDIT.value)
@scope_filters_blueprint.validate(SCOPE_FILTER_CREATE_SCHEMA)
@handle_route_errors("while creating a scope filter")
def create_scope_filter(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route storing a new scope filter

    Args:
        data (dict[str, Any]): The validated body
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 400 for a body failing the schema, a malformed condition or a taken name

    Returns:
        InsertSingleResponse: 201 with the stored filter and its public_id
    """
    manager: ScopeFiltersManager = _manager(request_user)
    payload: dict[str, Any] = _judged(manager, dict(data))

    try:
        public_id: int = manager.store_filter(payload)
    except manager.exceptions['insert'] as err:
        abort_if_duplicate(err, _taken(payload))

    stored: dict[str, Any] = as_model_json(CmdbScopeFilter, [{**payload, ScopeFilterKey.PUBLIC_ID.value: public_id}])[0]

    return InsertSingleResponse(stored, public_id).make_response()

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@scope_filters_blueprint.route('', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@scope_filters_blueprint.protect(auth=True, right=AccessRightName.VIEW.value)
@scope_filters_blueprint.parse_collection_parameters()
@handle_route_errors("while retrieving the scope filters")
def get_scope_filters(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for one page of the scope filters - ``?filter=``, ``?search=``, ``?sort=``, paging

    Args:
        params (CollectionParameters): The collection parameters
        request_user (CmdbUser): The caller

    Returns:
        GetMultiResponse: The page and its total
    """
    return list_response(_manager(request_user), CmdbScopeFilter, params, SCOPE_FILTER_SEARCHABLE_FIELDS)


@scope_filters_blueprint.route('/<int:public_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@scope_filters_blueprint.protect(auth=True, right=AccessRightName.VIEW.value)
@handle_route_errors("while retrieving the scope filter with ID: {public_id}")
def get_scope_filter(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route for one scope filter

    Args:
        public_id (int): The filter's public_id
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 404 when it does not exist

    Returns:
        GetSingleResponse: The filter as stored
    """
    stored: dict[str, Any] = load_or_404(_manager(request_user), public_id, LABEL)

    return GetSingleResponse(stored, body=request_wants_body()).make_response()

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@scope_filters_blueprint.route('/<int:public_id>', methods=['PUT'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@scope_filters_blueprint.protect(auth=True, right=AccessRightName.ASSIGNMENT_EDIT.value)
@scope_filters_blueprint.validate(SCOPE_FILTER_UPDATE_SCHEMA)
@handle_route_errors("while updating the scope filter with ID: {public_id}")
def update_scope_filter(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `PUT` route updating a scope filter: what the body sends replaces the stored value, what it leaves out is
    kept. The assignments that copied its conditions keep them

    Args:
        public_id (int): The filter's public_id
        data (dict[str, Any]): The validated body
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 404 when it does not exist; 400 for a body failing the schema, a malformed condition or a
            taken name

    Returns:
        UpdateSingleResponse: 202 with the filter as stored
    """
    manager: ScopeFiltersManager = _manager(request_user)
    stored: dict[str, Any] = load_or_404(manager, public_id, LABEL)
    payload: dict[str, Any] = pin_public_id(_judged(manager, keep_omitted_keys(data, stored), public_id), public_id)

    try:
        written: bool = manager.replace_filter(public_id, payload)
    except manager.exceptions['update'] as err:
        abort_if_duplicate(err, _taken(payload))

    # Deleted between the read and the write
    if not written:
        abort(404, AccessRouteMessage.NOT_FOUND.value.format(label=LABEL, public_id=public_id))

    return UpdateSingleResponse(as_model_json(CmdbScopeFilter, [payload])[0]).make_response()

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@scope_filters_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@scope_filters_blueprint.protect(auth=True, right=AccessRightName.ASSIGNMENT_EDIT.value)
@handle_route_errors("while deleting the scope filter with ID: {public_id}")
def delete_scope_filter(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `DELETE` route deleting a scope filter - the assignments that copied its conditions keep them

    Args:
        public_id (int): The filter's public_id
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 404 when it does not exist

    Returns:
        DeleteSingleResponse: 202 with the filter as it was stored
    """
    manager: ScopeFiltersManager = _manager(request_user)
    stored: dict[str, Any] = load_or_404(manager, public_id, LABEL)

    if not manager.remove_filter(public_id):
        abort(404, AccessRouteMessage.NOT_FOUND.value.format(label=LABEL, public_id=public_id))

    return DeleteSingleResponse(stored).make_response()
