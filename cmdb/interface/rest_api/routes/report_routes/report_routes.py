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
Implementation of all CmdbReport API routes

Exposes the report CRUD surface (create / read / list / update / delete), a per-type count and a
``run`` route that executes a stored report query and returns the matching CmdbObjects. Every route
requires ApiLevel.ADMIN access and the matching ``ReportRight`` (reads and the run route VIEW, create
ADD, update EDIT, delete DELETE).

**A report is as visible as the objects of its type.** A report has exactly one CmdbType (its compiled query is
AND-ed with that ``type_id``), so the caller's view of that type decides every route at once: the run, the
single read, the update and the delete answer 403 for a report over a type the caller may not read, the list leaves
such reports out, and a create or update refuses to build a report over such a type. The run reads its rows
through the caller's access rules as well, object by object (see ``report_helper.abort_unless_report_readable``).
A create or update judges READ on the type it names as soon as it has loaded it, before anything looks at the
type's fields - the Ref-Section-Field guard names fields and the query builder judges each condition value by its
field's type, so either one, run first, would describe a type to a caller who may not read it
(``report_helper.resolve_report_type``).

The handlers stay thin orchestrators: the domain logic - payload sanitising / normalisation, the
foreign-key and Ref-Section-Field guards, building the persisted report query and the safe evaluation
of a stored query - lives in ``report_helper``; the request / document string keys, the write whitelist
and the repeated abort messages in ``report_constants``. The two server-owned keys are never taken
from a client: 'public_id' comes from the URL and 'predefined' is set by the system (create forces it
False, update carries the stored value over), and 'report_query' is always rebuilt from 'conditions'.
Business-rule rejections (missing or malformed parameters, an unresolved category or type, a
referenced Ref-Section-Field, a malformed query flag) abort with HTTP 400; a report over a type the caller may not
read with 403; a missing report with 404; unexpected failures with 500.
"""
from logging import Logger, getLogger
from typing import Any

from flask import abort, request
from werkzeug import Response

from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import (
    ReportsManager,
    ObjectsManager,
)

from cmdb.models.user_model import CmdbUser
from cmdb.models.object_model import CmdbObject
from cmdb.models.reports_model.cmdb_report import CmdbReport
from cmdb.models.access_model import AccessControlPermission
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
from cmdb.interface.rest_api.responses import DefaultResponse, GetMultiResponse, UpdateSingleResponse
from cmdb.framework.results import IterationResult

from cmdb.models.reports_model.report_constants import ReportKey
from cmdb.interface.rest_api.routes.report_routes.report_constants import (
    PREVIEW_LIMIT,
    PREVIEW_PARAM,
    REPORT_CONDITIONS_INVALID_MSG,
    REPORT_COUNT_TYPE_MISSING_MSG,
    REPORT_ENTITY_LABEL,
    REPORT_RETRIEVE_FAILED_MSG,
    ReportRight,
)
from cmdb.interface.rest_api.routes.report_routes.report_helper import (
    abort_unless_report_readable,
    abort_unless_type_id_reachable,
    build_report_create_payload,
    build_report_update_payload,
    load_report_or_404,
    readable_reports_filter,
    resolve_report_query,
    read_report_type_document,
)

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.mongo_query_builder import MongoDBQueryBuilderError
from cmdb.errors.manager.reports_manager import (
    ReportsManagerInsertError,
    ReportsManagerGetError,
    ReportsManagerIterationError,
    ReportsManagerUpdateError,
    ReportsManagerDeleteError,
)
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
from cmdb.interface.rest_api.routes.routes_helper import (
    build_searchable_builder_params,
    read_boolean_query_param,
    read_write_payload,
    request_wants_body,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: The CmdbReport columns the report overview offers a search box over
REPORT_SEARCHABLE_FIELDS: tuple[str, ...] = ('public_id', 'name')

reports_blueprint = APIBlueprint('reports', __name__)

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

@reports_blueprint.route('/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.ADD.value)
@reports_blueprint.parse_request_parameters()
@handle_route_errors("while creating the Report")
def create_cmdb_report(params: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    Creates a CmdbReport in the database

    Reads the payload from the request **body** when one is sent and from the query string otherwise,
    sanitises and normalises it, verifies the report's CmdbReportCategory and CmdbType - refusing a type the
    caller may not read before anything looks at its fields - rejects any referenced Ref-Section-Field and builds
    the persisted report query before inserting the report. 'predefined' is forced to False, so a client can never
    create a predefined CmdbReport

    A body is the better place for it: a report's 'conditions' is an arbitrarily deep rule tree, and in
    a query string it counts against the request-line limit and is written to every access log in
    plain text

    Args:
        params (dict[str, Any]): The query-string parameters; a JSON body overrides them key by key
        request_user (CmdbUser): User which is creating the CmdbReport

    Returns:
        DefaultResponse: public_id of the created CmdbReport

    Raises:
        HTTPException: 400 on missing / malformed parameters, an unresolved category or type, a
                       referenced Ref-Section-Field, an unbuildable condition tree (a value that does not fit its
                       field's type is named with the field) or a failed insert; 403 when the caller may not read
                       the objects of the report's type - answered before any of the type's fields is judged;
                       500 on an unexpected failure
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        payload: dict[str, Any] = build_report_create_payload(
            reports_manager, read_write_payload(params, REPORT_ENTITY_LABEL), request_user,
        )

        new_report_id: int = reports_manager.insert_item(payload)

        return DefaultResponse(new_report_id).make_response()
    except MongoDBQueryBuilderError as err:
        LOGGER.error("[create_cmdb_report] %s: %s", type(err).__name__, err, exc_info=True)
        abort(400, REPORT_CONDITIONS_INVALID_MSG.format(reason=err))
    except ReportsManagerInsertError as err:
        abort_if_too_large(err)
        LOGGER.error("[create_cmdb_report] ReportsManagerInsertError: %s", err, exc_info=True)
        abort(400, "Failed to insert the new Report in the database!")

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@reports_blueprint.route('/<int:public_id>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.VIEW.value)
@handle_route_errors("while retrieving the Report with ID: {public_id}")
def get_cmdb_report(public_id: int, request_user: CmdbUser) -> Response:
    """
    Retrieves the CmdbReport with the given public_id

    A report over a CmdbType the caller may not read is refused: its definition names the type's fields and the
    values its conditions filter on

    Args:
        public_id (int): public_id of CmdbReport which should be retrieved
        request_user (CmdbUser): User which is requesting the CmdbReport

    Returns:
        DefaultResponse: The requested CmdbReport

    Raises:
        HTTPException: 404 when the CmdbReport does not exist, 403 when the caller may not read the objects
                       of its type, 500 on a failed retrieval or an unexpected failure
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        requested_report: dict[str, Any] = load_report_or_404(reports_manager, public_id)
        abort_unless_report_readable(reports_manager, requested_report, request_user)

        return DefaultResponse(requested_report).make_response()
    except ReportsManagerGetError as err:
        LOGGER.error("[get_cmdb_report] ReportsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, REPORT_RETRIEVE_FAILED_MSG.format(public_id=public_id))


@reports_blueprint.route('/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.VIEW.value)
@reports_blueprint.parse_collection_parameters()
@handle_route_errors("while retrieving Reports")
def get_cmdb_reports(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    Returns all CmdbReports based on the params

    A report is listed when the caller reaches its CmdbType on some objects (``readable_reports_filter``), ahead of
    the paging

    Args:
        params (CollectionParameters): Parameters to identify documents in database
        request_user (CmdbUser): User which is requesting the CmdbReports

    Returns:
        GetMultiResponse: All CmdbReports considering the params

    Raises:
        HTTPException: 400 on a failed iteration, 500 on an unexpected failure
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        builder_params: BuilderParameters = build_searchable_builder_params(params, REPORT_SEARCHABLE_FIELDS)

        # A report over a type the caller reaches no object of is neither listed nor counted
        readable_criteria: dict[str, Any] = readable_reports_filter(request_user)

        if readable_criteria:
            builder_params.add_criteria(readable_criteria)

        iteration_result: IterationResult[CmdbReport] = reports_manager.iterate_items(builder_params)
        report_list: list[dict[str, Any]] = [CmdbReport.to_json(report_) for report_ in iteration_result.results]

        api_response = GetMultiResponse(report_list,
                                        iteration_result.total,
                                        params,
                                        request.url,
                                        request_wants_body())

        return api_response.make_response()
    except ReportsManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_reports] ReportsManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve Reports from the database!")


@reports_blueprint.route('/<int:type_id>/count_reports_of_type', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.VIEW.value)
@handle_route_errors("while retrieving the number of Reports for Type with ID: {type_id}")
def count_cmdb_reports_of_type(type_id: int, request_user: CmdbUser) -> Response:
    """
    Returns the number of CmdbReports in the database for the CmdbType with the given public_id

    The path parameter is the public_id of a CmdbType, not of a CmdbReport - the frontend asks for this
    count before deleting a CmdbType, whose delete route refuses while reports still use it

    The right follows the resource being read, so this route carries ReportRight.VIEW even though its
    only caller is the type-delete dialog: a group allowed to delete CmdbTypes but holding no report
    right gets a 403 here and must be granted VIEW for that pre-check to work

    Args:
        type_id (int): public_id of the CmdbType whose CmdbReports should be counted
        request_user (CmdbUser): CmdbUser which is requesting this data

    Returns:
        DefaultResponse: Number of CmdbReports for the CmdbType

    Raises:
        HTTPException: 404 when no CmdbType carries the id, 403 when the caller may read no object of it, 500 when
            the Type, the access rules or the count could not be read (400 for a query MongoDB refused) or on an
            unexpected failure. A database outage is answered by the app's handlers (503 / 423)
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        # A missing Type first - the answer GET /types/<id> gives - so an id is no probe; then the reach. The count
        # itself stays unfiltered: it is the type-delete pre-check, which has to see every report the guard refuses on
        if read_report_type_document(reports_manager, type_id) is None:
            abort(404, REPORT_COUNT_TYPE_MISSING_MSG.format(type_id=type_id))

        abort_unless_type_id_reachable(type_id, request_user)

        reports_count: int = reports_manager.count_documents({ReportKey.TYPE_ID: type_id})

        return DefaultResponse(reports_count).make_response()
    # The Type read, the access rules and count_documents are BaseManager primitives / engine reads, so a failure
    # arrives as BaseManagerGetError - the manager-specific error is never raised here
    except BaseManagerGetError as err:
        LOGGER.error("[count_cmdb_reports_of_type] BaseManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the number of Reports for Type with ID: {type_id}!")


@reports_blueprint.route('/run/<int:public_id>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.VIEW.value)
@handle_route_errors("while running the Report with ID: {public_id}")
def run_cmdb_report_query(public_id: int, request_user: CmdbUser) -> Response:
    """
    Runs a CmdbReport's stored query and returns the matching CmdbObjects

    Evaluates the report's persisted query back into a Mongo query and iterates the objects. With
    ``?preview=true`` the result set is capped at PREVIEW_LIMIT rows database-side; otherwise the full
    result set is returned. A report whose query carries no conditions - or which stores no query at
    all - returns an empty list, the same shape as a run that matched nothing

    The run reads the rows through ``iterate_results``, which skips the total-count aggregation this
    route would throw away, and serialises them explicitly with ``CmdbObject.to_json`` rather than
    relying on the generic ``__dict__`` fallback of the response encoder

    A report has exactly one CmdbType (its query is AND-ed with that ``type_id``), so whether the caller may run
    it is one decision: a report over a type the caller may not read is a 403, never a silently empty result.
    The rows are read through the caller's access rules too - the same reading the DocAPI report table applies

    Args:
        public_id (int): public_id of the CmdbReport to run
        request_user (CmdbUser): CmdbUser which is requesting this data

    Returns:
        DefaultResponse: The query result (capped to a small preview set when ?preview=true)

    Raises:
        HTTPException: 400 on a malformed 'preview' flag, 500 on a failed retrieval; 404 when the report
                       does not exist; 403 when the caller may not read the objects of its type; 500 on an
                       unevaluable stored query or an unexpected failure
    """
    try:
        preview_mode: bool = read_boolean_query_param(PREVIEW_PARAM, default=False)

        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)

        requested_report: dict[str, Any] = load_report_or_404(reports_manager, public_id)
        abort_unless_report_readable(reports_manager, requested_report, request_user)

        report_query: dict[str, Any] = resolve_report_query(requested_report, public_id)

        result: list[dict[str, Any]] = []

        # Only execute the report if there are conditions
        if len(report_query) > 0:
            # Preview mode caps the result set at the database level (limit=0 means no limit)
            limit: int = PREVIEW_LIMIT if preview_mode else 0
            builder_params: BuilderParameters = BuilderParameters(criteria=report_query, limit=limit)

            # Read through the caller's access rules as well: the type was judged above, and the stored query cannot
            # widen it
            matched_objects: list[CmdbObject] = objects_manager.iterate_results(
                builder_params, request_user, AccessControlPermission.READ,
            )
            result = [CmdbObject.to_json(matched_object) for matched_object in matched_objects]

        return DefaultResponse(result).make_response()
    except ReportsManagerGetError as err:
        LOGGER.error("[run_cmdb_report_query] ReportsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, REPORT_RETRIEVE_FAILED_MSG.format(public_id=public_id))

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@reports_blueprint.route('/<int:public_id>', methods=['PUT', 'PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.EDIT.value)
@reports_blueprint.parse_request_parameters()
@handle_route_errors("while updating the Report with ID: {public_id}")
def update_cmdb_report(public_id: int, params: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    Updates a CmdbReport

    Reads the payload from the request **body** when one is sent and from the query string otherwise,
    sanitises and normalises it, pins the identity to the URL public_id and 'predefined' to the stored
    value, verifies both foreign keys - refusing a target type the caller may not read before anything looks at
    its fields - rejects any referenced Ref-Section-Field and rebuilds the persisted report query before updating.
    The stored report's type is read once: an update that keeps it reuses the document the READ check loaded

    The response is the stored document with the written payload merged over it. The update is a
    ``$set`` of that payload, so the merge is what a re-read would return - without paying for the
    second query

    Args:
        public_id (int): public_id of CmdbReport which should be updated
        params (dict[str, Any]): The query-string parameters; a JSON body overrides them key by key
        request_user (CmdbUser): CmdbUser which is requesting this update

    Returns:
        UpdateSingleResponse: The updated CmdbReport as a dict

    Raises:
        HTTPException: 400 on missing / malformed parameters, an unresolved category or type, a
                       referenced Ref-Section-Field, an unbuildable condition tree or a failed retrieval / update;
                       404 when the report does not exist; 403 when the caller may not read the objects of the
                       stored report's type or of the type it would be moved to - answered before any of the
                       target type's fields is judged; 500 on an unexpected failure
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        current_report: dict[str, Any] = load_report_or_404(reports_manager, public_id)
        stored_type: dict[str, Any] | None = abort_unless_report_readable(reports_manager, current_report, request_user)

        payload: dict[str, Any] = build_report_update_payload(
            reports_manager, read_write_payload(params, REPORT_ENTITY_LABEL), public_id, current_report,
            request_user, stored_type,
        )

        reports_manager.update_item(public_id, payload)

        return UpdateSingleResponse({**current_report, **payload}).make_response()
    except MongoDBQueryBuilderError as err:
        LOGGER.error("[update_cmdb_report] %s: %s", type(err).__name__, err, exc_info=True)
        abort(400, REPORT_CONDITIONS_INVALID_MSG.format(reason=err))
    except ReportsManagerGetError as err:
        LOGGER.error("[update_cmdb_report] ReportsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, REPORT_RETRIEVE_FAILED_MSG.format(public_id=public_id))
    except ReportsManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[update_cmdb_report] ReportsManagerUpdateError: %s", err, exc_info=True)
        abort(400, f"Failed to update the Report with ID: {public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@reports_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@reports_blueprint.protect(auth=True, right=ReportRight.DELETE.value)
@handle_route_errors("while deleting the Report with ID: {public_id}")
def delete_cmdb_report(public_id: int, request_user: CmdbUser) -> Response:
    """
    Deletes the CmdbReport with the given public_id

    A report over a CmdbType the caller may not read cannot be deleted either - it cannot even be seen

    Args:
        public_id (int): public_id of CmdbReport which should be deleted
        request_user (CmdbUser): User which is requesting the deletion

    Returns:
        DefaultResponse: True if deletion was successful, else False

    Raises:
        HTTPException: 404 when the CmdbReport does not exist, 403 when the caller may not read the
                       objects of its type, 500 on a failed retrieval, 400 on a failed deletion, 500 on an
                       unexpected failure
    """
    try:
        reports_manager: ReportsManager = ManagerProvider.get_manager(ManagerType.REPORTS, request_user)

        # The raw document is enough (no model build): its existence and its type are all that is read
        stored_report: dict[str, Any] = load_report_or_404(reports_manager, public_id)
        abort_unless_report_readable(reports_manager, stored_report, request_user)

        ack: bool = reports_manager.delete_item(public_id)

        return DefaultResponse(ack).make_response()
    except ReportsManagerGetError as err:
        LOGGER.error("[delete_cmdb_report] ReportsManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, REPORT_RETRIEVE_FAILED_MSG.format(public_id=public_id))
    except ReportsManagerDeleteError as err:
        LOGGER.error("[delete_cmdb_report] ReportsManagerDeleteError: %s", err, exc_info=True)
        abort(400, f"Failed to delete the Report with ID: {public_id}!")
