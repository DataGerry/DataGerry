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
Helper methods for the CmdbReport API routes

Holds what the Create / Read / Update / Run / Delete routes share:

* request-payload sanitising and normalisation - the write whitelist (a client may set only the six
  required parameters; 'public_id' comes from the URL, 'predefined' is system-owned and
  'report_query' is built server-side), the required-parameter check, the type coercions and the
  SHAPE checks that keep a malformed value out of the document and out of a 500
* the load-or-404 lookup and the two foreign-key guards (the report's CmdbType and its
  CmdbReportCategory must exist)
* the Ref-Section-Field guard, the report-query builder, and the route's reading of a stored query
  (the evaluation itself is `models/reports_model/report_query`, shared with the DocAPI report table)
* the two write-payload builders the Create / Update routes hand to the manager

Validation helpers abort with HTTP 400 (404 for a missing report, 500 for an unusable stored query)
so the routes stay focused on orchestration.
"""
import json
from logging import Logger, getLogger
from typing import Any

from flask import abort

from cmdb.database import MongoDBQueryBuilder
from cmdb.manager import ReportsManager

from cmdb.models.type_model import CmdbType, TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import reachable_records_filter, type_document_reachable, type_id_reachable
from cmdb.models.access_model import ScopeOperation
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.reports_model.cmdb_report_category import CmdbReportCategory
from cmdb.models.reports_model.mds_mode_enum import MdsMode
from cmdb.models.reports_model.report_constants import ReportKey, ReportConditionKey, ReportQueryKey
from cmdb.models.reports_model.report_query import read_stored_report_query

from cmdb.interface.rest_api.routes.report_routes.report_constants import (
    REPORT_CONDITIONS_NOT_A_TREE_MSG,
    REPORT_ID_NOT_A_NUMBER_MSG,
    REPORT_NAME_BLANK_MSG,
    REPORT_PARAMS_MALFORMED_MSG,
    REPORT_SELECTED_FIELD_NOT_A_NAME_MSG,
    REPORT_SELECTED_FIELDS_NOT_A_LIST_MSG,
    REPORT_CATEGORY_MISSING_MSG,
    REPORT_COUNT_TYPE_ACCESS_DENIED_MSG,
    REPORT_NOT_FOUND_MSG,
    REPORT_TARGET_TYPE_ACCESS_DENIED_MSG,
    REPORT_TYPE_ACCESS_DENIED_MSG,
    REPORT_QUERY_CORRUPT_MSG,
    REPORT_REQUIRED_PARAMS,
    REPORT_TYPE_MISSING_MSG,
    REPORT_WRITE_KEYS,
)
from cmdb.interface.rest_api.routes.routes_helper import pin_public_id
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

def strip_unknown_report_keys(params: dict[str, Any]) -> dict[str, Any]:
    """
    Keeps only the client-settable keys of a report write payload

    Everything outside REPORT_WRITE_KEYS is dropped instead of rejected, mirroring the 'purge_unknown'
    behaviour of the Cerberus-validated write routes: the request parameters are read straight off the
    query string, so an unknown parameter would otherwise be persisted verbatim as a document key. The
    server-owned keys are dropped here too and re-applied by the payload builders

    Args:
        params (dict[str, Any]): The raw request parameters

    Returns:
        dict[str, Any]: A new dict holding only the whitelisted keys
    """
    return {key: value for key, value in params.items() if key in REPORT_WRITE_KEYS}


def coerce_report_id(value: Any, param_name: str) -> int:
    """
    Reads one of a report's two foreign-key ids, whichever way it arrived

    A JSON body carries a number, a query string carries text, and both have to end up an int. A bool
    is refused explicitly: it is an ``int`` subclass, so ``True`` would otherwise resolve to the
    CmdbType with public_id 1

    Args:
        value (Any): The raw id
        param_name (str): The parameter's name, for the refusal message

    Raises:
        HTTPException: 400 when the value is not a whole number

    Returns:
        int: The id
    """
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        abort(400, REPORT_ID_NOT_A_NUMBER_MSG.format(param_name=param_name, actual=type(value).__name__))

    try:
        return int(value)
    except (TypeError, ValueError):
        abort(400, REPORT_ID_NOT_A_NUMBER_MSG.format(param_name=param_name, actual=repr(value)))


def parse_report_json_param(value: Any) -> Any:
    """
    Reads a payload value that a query string can only carry as JSON text

    A JSON body carries ``conditions`` and ``selected_fields`` as real objects; a query string carries
    the same values as text. Anything that is not text is passed through untouched, so the body shape
    reaches the shape checks unchanged

    Args:
        value (Any): The raw value

    Raises:
        HTTPException: 400 when the text is not valid JSON

    Returns:
        Any: The parsed value
    """
    if not isinstance(value, str):
        return value

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        abort(400, REPORT_PARAMS_MALFORMED_MSG)


def guard_report_conditions(conditions: Any) -> None:
    """
    Refuses a ``conditions`` value that is not a rule tree

    ``collect_condition_field_names`` reads it as ``{'condition': ..., 'rules': [...]}`` and the query
    builder walks the same shape, so anything else raises out of the route as a 500. None is allowed
    and means "no conditions", which is what an absent tree already resolves to

    Args:
        conditions (Any): The parsed 'conditions' value

    Raises:
        HTTPException: 400 when the value is neither a JSON object nor null
    """
    if conditions is not None and not isinstance(conditions, dict):
        abort(400, REPORT_CONDITIONS_NOT_A_TREE_MSG.format(actual=type(conditions).__name__))


def guard_report_selected_fields(selected_fields: Any) -> None:
    """
    Refuses a ``selected_fields`` value that is not a list of field names

    The write reads it as a set of names and the run route reads it as the report's columns, so a
    non-list is a 500 and a list holding anything unhashable is another. A dict is the one wrong shape
    that survives both, and it would be stored as the report's column list

    Args:
        selected_fields (Any): The parsed 'selected_fields' value

    Raises:
        HTTPException: 400 when the value is not a list, or holds an entry that is not a field name
    """
    if not isinstance(selected_fields, list):
        abort(400, REPORT_SELECTED_FIELDS_NOT_A_LIST_MSG.format(actual=type(selected_fields).__name__))

    for entry in selected_fields:
        if not isinstance(entry, str) or not entry.strip():
            abort(400, REPORT_SELECTED_FIELD_NOT_A_NAME_MSG.format(actual=repr(entry)))


def guard_report_name(name: Any) -> None:
    """
    Refuses a report name that is not usable text

    The name is what every report list and the run view identify a report by, so a blank one leaves a
    row nothing can name

    Args:
        name (Any): The raw 'name' value

    Raises:
        HTTPException: 400 when the name is not a non-blank string
    """
    if not isinstance(name, str) or not name.strip():
        abort(400, REPORT_NAME_BLANK_MSG)


def normalize_report_params(params: dict[str, Any]) -> dict[str, Any]:
    """
    Builds the sanitised, type-normalised write payload of a report Create / Update request

    Drops every key a client may not set, then aborts 400 when a required parameter is missing, when a
    value cannot be read (a non-integer id, or 'conditions' / 'selected_fields' that are not valid
    JSON) **or when a value is the wrong shape** - so a bad request surfaces as 400 instead of
    crashing into an internal 500 or being stored as a document the schema would reject. An
    unrecognised 'mds_mode' falls back to MdsMode.ROWS

    The values arrive either already typed (a JSON body) or as text (a query string), which is why
    each is read through its own coercion before it is judged

    Args:
        params (dict[str, Any]): The raw request parameters (left untouched)

    Raises:
        HTTPException: 400 when a required parameter is missing, unreadable or the wrong shape

    Returns:
        dict[str, Any]: The normalised payload, holding the whitelisted keys only
    """
    payload: dict[str, Any] = strip_unknown_report_keys(params)

    missing: list[str] = [key for key in REPORT_REQUIRED_PARAMS if key not in payload]

    if missing:
        abort(400, f"Missing required Report parameter(s): {', '.join(missing)}!")

    payload[ReportKey.REPORT_CATEGORY_ID] = coerce_report_id(
        payload[ReportKey.REPORT_CATEGORY_ID], ReportKey.REPORT_CATEGORY_ID.value,
    )
    payload[ReportKey.TYPE_ID] = coerce_report_id(payload[ReportKey.TYPE_ID], ReportKey.TYPE_ID.value)
    payload[ReportKey.CONDITIONS] = parse_report_json_param(payload[ReportKey.CONDITIONS])
    payload[ReportKey.SELECTED_FIELDS] = parse_report_json_param(payload[ReportKey.SELECTED_FIELDS])

    guard_report_name(payload[ReportKey.NAME])
    guard_report_conditions(payload[ReportKey.CONDITIONS])
    guard_report_selected_fields(payload[ReportKey.SELECTED_FIELDS])

    payload[ReportKey.MDS_MODE] = (
        payload[ReportKey.MDS_MODE]
        if payload[ReportKey.MDS_MODE] in (MdsMode.ROWS, MdsMode.COLUMNS)
        else MdsMode.ROWS
    )

    return payload


def load_report_or_404(reports_manager: ReportsManager, public_id: int) -> dict[str, Any]:
    """
    Retrieves a CmdbReport document by its public_id, aborting when it does not exist

    Always returns the raw document (no model is built): every caller either echoes it, reads a single
    key off it or only needs the existence check

    Args:
        reports_manager (ReportsManager): Manager used for the lookup
        public_id (int): public_id of the requested CmdbReport

    Raises:
        ReportsManagerGetError: If the lookup itself fails
        HTTPException: 404 when no CmdbReport carries the given public_id

    Returns:
        dict[str, Any]: The stored CmdbReport document
    """
    requested_report: dict[str, Any] | None = reports_manager.get_item(public_id, as_dict=True)

    if not requested_report:
        abort(404, REPORT_NOT_FOUND_MSG.format(public_id=public_id))

    return requested_report


def read_report_type_document(reports_manager: ReportsManager, type_id: Any) -> dict[str, Any] | None:
    """
    Reads a report's CmdbType as the stored document - no model is built

    Args:
        reports_manager (ReportsManager): db interface used to read the CmdbType collection
        type_id (Any): public_id of the CmdbType

    Returns:
        dict[str, Any] | None: The CmdbType document, or None when no type carries that public_id
    """
    return reports_manager.get_one_from_other_collection(CmdbType.COLLECTION, type_id)


def resolve_report_type(
        reports_manager: ReportsManager,
        type_id: int,
        request_user: CmdbUser,
        known_type: dict[str, Any] | None = None) -> CmdbType:
    """
    Loads the CmdbType a report is written over, refusing a missing type and one the caller may not read

    The READ decision is taken on the document just loaded and before anything looks at the type's fields: the
    Ref-Section-Field guard names fields and the query builder judges each condition value by its field's type, so
    either one, run first, would tell a caller without READ which fields the type has. A report has exactly one
    type, so READ on it decides what the caller may see of the report (see ``abort_unless_report_readable``)

    Args:
        reports_manager (ReportsManager): db interface used to read the CmdbType collection
        type_id (int): public_id of the CmdbType the written report names
        request_user (CmdbUser): The caller
        known_type (dict[str, Any] | None): A CmdbType document the caller already holds - the stored report's
            type on an update. Used instead of a read when it is the type ``type_id`` names. Defaults to None

    Raises:
        HTTPException: 400 when no CmdbType with that public_id exists, 403 when the caller may not read its
            objects

    Returns:
        CmdbType: The resolved CmdbType
    """
    report_type: dict[str, Any] | None = (
        known_type
        if known_type is not None and known_type.get(TypeSchemaKey.PUBLIC_ID.value) == type_id
        else read_report_type_document(reports_manager, type_id)
    )

    if not report_type:
        abort(400, REPORT_TYPE_MISSING_MSG.format(type_id=type_id))

    # The Type is reached when some of its objects are readable - a run answers exactly those
    if not type_document_reachable(request_user, ScopeOperation.VIEW, report_type):
        abort(403, REPORT_TARGET_TYPE_ACCESS_DENIED_MSG.format(type_id=type_id))

    return CmdbType.from_data(report_type)


def abort_unless_type_id_reachable(type_id: int, request_user: CmdbUser) -> None:
    """
    Refuses a request about the reports of a CmdbType the caller may read no object of - the rule the report list
    applies (a report over such a Type is neither listed nor counted), for a route that names the Type by id

    Args:
        type_id (int): public_id of the CmdbType
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 403 when the caller may read no object of the Type
        BaseManagerGetError: When the caller's access rules could not be read
    """
    if not type_id_reachable(request_user, ScopeOperation.VIEW, type_id):
        abort(403, REPORT_COUNT_TYPE_ACCESS_DENIED_MSG.format(type_id=type_id))


def abort_unless_report_readable(
        reports_manager: ReportsManager,
        report: dict[str, Any],
        request_user: CmdbUser) -> dict[str, Any] | None:
    """
    Refuses a stored report whose CmdbType the caller may not read - on its read, run, update and delete

    A report has exactly one type - its compiled query is AND-ed with that ``type_id`` - so this one decision is
    what the caller may see of the report: its definition, which names the type's fields and the values its
    conditions filter on. A Type the caller reaches on some objects only (a conditional assignment) is enough: its
    definition is readable, and a run answers only the objects the caller may read. A type that no longer exists
    denies nobody

    Args:
        reports_manager (ReportsManager): db interface used to read the CmdbType collection
        report (dict[str, Any]): The stored CmdbReport document
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 403 when the caller may read no object of the report's type

    Returns:
        dict[str, Any] | None: The report's CmdbType document, for a caller that goes on to use it (the update),
            or None when the report names no type or its type no longer exists
    """
    type_id: Any = report.get(ReportKey.TYPE_ID)
    report_type: dict[str, Any] | None = (
        None if type_id is None else read_report_type_document(reports_manager, type_id)
    )

    if report_type and not type_document_reachable(request_user, ScopeOperation.VIEW, report_type):
        abort(403, REPORT_TYPE_ACCESS_DENIED_MSG.format(public_id=report.get(ReportKey.PUBLIC_ID)))

    return report_type


def readable_reports_filter(request_user: CmdbUser) -> dict[str, Any]:
    """
    The filter of the report list: a report is listed when the caller reaches its Type on some objects - the rule of
    the single read (``abort_unless_report_readable``)

    Args:
        request_user (CmdbUser): The caller

    Raises:
        BaseManagerGetError: When the grants could not be read

    Returns:
        dict[str, Any]: The filter on the reports' ``type_id``; empty when every Type is reached
    """
    return reachable_records_filter(request_user, ScopeOperation.VIEW, ReportKey.TYPE_ID.value)


def abort_if_report_category_missing(reports_manager: ReportsManager, report_category_id: int) -> None:
    """
    Rejects a report whose CmdbReportCategory does not exist

    The category is the report's other foreign key (next to its CmdbType) and the reporting UI groups
    by it, so a report pointing at a deleted / never-existing category would never surface. Only the
    existence is checked - no category document is built

    Args:
        reports_manager (ReportsManager): db interface used to read the report-category collection
        report_category_id (int): public_id of the report's CmdbReportCategory

    Raises:
        HTTPException: 400 when no CmdbReportCategory with that public_id exists
    """
    report_category: dict[str, Any] | None = reports_manager.get_one_from_other_collection(
                                                                                    CmdbReportCategory.COLLECTION,
                                                                                    report_category_id)

    if not report_category:
        abort(400, REPORT_CATEGORY_MISSING_MSG.format(report_category_id=report_category_id))


def collect_condition_field_names(conditions: dict[str, Any] | None) -> set[str]:
    """
    Recursively collects every field name referenced by a report's conditions rule tree

    A conditions node is a group ``{'condition': ..., 'rules': [...]}`` whose rules are either
    nested groups (carrying their own 'condition') or leaf rules carrying a 'field' name

    Args:
        conditions (dict[str, Any] | None): The report's conditions structure (or None)

    Returns:
        set[str]: Every field name referenced by a leaf rule, at any nesting depth
    """
    field_names: set[str] = set()

    if not conditions:
        return field_names

    for a_rule in conditions.get(ReportConditionKey.RULES, []):
        if ReportConditionKey.CONDITION in a_rule:
            field_names |= collect_condition_field_names(a_rule)
        elif ReportConditionKey.FIELD in a_rule:
            field_names.add(a_rule[ReportConditionKey.FIELD])

    return field_names


def abort_if_ref_section_fields(
    report_type: CmdbType,
    selected_fields: list[str],
    conditions: dict[str, Any] | None,
) -> None:
    """
    Rejects a report that references a Ref-Section-Field of its CmdbType

    Ref-Section-Fields are not supported in Reports. This is the early-out guard for the Create /
    Update routes: it aborts with HTTP 400 before any query is built or the document is written when
    a 'ref-section-field' of the report's CmdbType appears either among the selected columns or in a
    condition (filter) rule at any nesting depth

    Args:
        report_type (CmdbType): The report's CmdbType
        selected_fields (list[str]): The field names selected for the report
        conditions (dict[str, Any] | None): The report's conditions (filter) rule tree

    Raises:
        HTTPException: 400 when a selected column or a condition rule references a Ref-Section-Field
    """
    ref_section_field_names: set[str] = set(report_type.get_all_fields_of_type(FieldType.REF_SECTION))
    referenced: set[str] = set(selected_fields) | collect_condition_field_names(conditions)
    offending: list[str] = sorted(referenced & ref_section_field_names)

    if offending:
        abort(400, f"Ref-Section-Fields are not allowed in Reports: {', '.join(offending)}!")


def build_report_query(conditions: dict[str, Any] | None, report_type: CmdbType) -> dict[str, str]:
    """
    Builds a report's persisted ``report_query`` from its conditions

    Args:
        conditions (dict[str, Any] | None): The report's conditions rule tree
        report_type (CmdbType): The report's CmdbType (drives field resolution in the query builder)

    Returns:
        dict[str, str]: ``{'data': <serialized Mongo query>}``
    """
    return {ReportQueryKey.DATA: str(MongoDBQueryBuilder(conditions, report_type).build())}


def resolve_report_query(report: dict[str, Any], public_id: int) -> dict[str, Any]:
    """
    Returns a stored report's executable Mongo query

    A report written through the Create / Update routes always carries a ``report_query``, but a
    document that was imported or inserted directly may not - that is answered with an empty query
    (the same result as a report without conditions) instead of a KeyError surfacing as a 500. A query
    that IS stored but cannot be evaluated is a corrupted document, so it aborts with a message that
    names the report instead of a bare internal error

    Args:
        report (dict[str, Any]): The stored CmdbReport document
        public_id (int): public_id of the report, used in the error message

    Raises:
        HTTPException: 500 when the stored query string cannot be evaluated

    Returns:
        dict[str, Any]: The reconstructed Mongo query, or an empty dict when the report stores none
    """
    try:
        return read_stored_report_query(report)
    except Exception as err:
        LOGGER.error("[resolve_report_query] Exception: %s. Type: %s", err, type(err), exc_info=True)
        abort(500, REPORT_QUERY_CORRUPT_MSG.format(public_id=public_id))


def build_report_payload(
        reports_manager: ReportsManager,
        params: dict[str, Any],
        request_user: CmdbUser,
        known_type: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Builds the validated report document a Create / Update writes, minus the identity

    The shared write chain of both routes, all before anything is written, in this order: sanitise and normalise
    the request parameters (400), verify the CmdbReportCategory (400), load the CmdbType (400 when missing) and
    refuse it unless the caller may read it (403), reject any referenced Ref-Section-Field (400) and build the
    persisted report query (a condition the builder cannot translate raises). The 403 comes before the two
    checks that look at the type's fields, so a caller without READ learns nothing about them

    Args:
        reports_manager (ReportsManager): Manager used for the foreign-key lookups
        params (dict[str, Any]): The raw request parameters
        request_user (CmdbUser): The caller
        known_type (dict[str, Any] | None): A CmdbType document already read - the stored report's type on an
            update - used instead of a second read when the payload names it. Defaults to None

    Raises:
        HTTPException: 400 on a missing / malformed parameter, an unresolved category or type, or a
                       referenced Ref-Section-Field; 403 when the caller may not read the type's objects
        MongoDBQueryBuilderError: If the conditions cannot be translated into a query

    Returns:
        dict[str, Any]: The payload to persist, without 'public_id' and 'predefined'
    """
    payload: dict[str, Any] = normalize_report_params(params)

    abort_if_report_category_missing(reports_manager, payload[ReportKey.REPORT_CATEGORY_ID])

    report_type: CmdbType = resolve_report_type(
        reports_manager, payload[ReportKey.TYPE_ID], request_user, known_type,
    )

    # Ref-Section-Fields are not allowed in Reports - early out before building the query / writing
    abort_if_ref_section_fields(report_type, payload[ReportKey.SELECTED_FIELDS], payload[ReportKey.CONDITIONS])

    payload[ReportKey.REPORT_QUERY] = build_report_query(payload[ReportKey.CONDITIONS], report_type)

    return payload


def build_report_create_payload(
        reports_manager: ReportsManager,
        params: dict[str, Any],
        request_user: CmdbUser) -> dict[str, Any]:
    """
    Builds the document a report Create writes

    'predefined' is forced to False: it marks a report as provided by DataGerry, so a client can never
    create one. The public_id is assigned by the insert

    Args:
        reports_manager (ReportsManager): Manager used for the foreign-key lookups
        params (dict[str, Any]): The raw request parameters
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 400 on a missing / malformed parameter, an unresolved category or type, or a
                       referenced Ref-Section-Field; 403 when the caller may not read the type's objects
        MongoDBQueryBuilderError: If the conditions cannot be translated into a query

    Returns:
        dict[str, Any]: The full document to insert
    """
    payload: dict[str, Any] = build_report_payload(reports_manager, params, request_user)
    payload[ReportKey.PREDEFINED] = False

    return payload


def build_report_update_payload(
        reports_manager: ReportsManager,
        params: dict[str, Any],
        public_id: int,
        current_report: dict[str, Any],
        request_user: CmdbUser,
        stored_type: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Builds the document a report Update writes for an existing CmdbReport

    Pins the two server-owned keys: the identity is taken from the URL (never from the payload, which
    would silently rewrite the document's identity) and 'predefined' is carried over from the stored
    report. An update that keeps the report's type reuses ``stored_type`` instead of reading it again

    Args:
        reports_manager (ReportsManager): Manager used for the foreign-key lookups
        params (dict[str, Any]): The raw request parameters
        public_id (int): public_id of the CmdbReport being updated, taken from the URL
        current_report (dict[str, Any]): The stored CmdbReport document being updated
        request_user (CmdbUser): The caller
        stored_type (dict[str, Any] | None): The stored report's CmdbType document, as
            ``abort_unless_report_readable`` read it. Defaults to None

    Raises:
        HTTPException: 400 on a missing / malformed parameter, an unresolved category or type, or a
                       referenced Ref-Section-Field; 403 when the caller may not read the target type's objects
        MongoDBQueryBuilderError: If the conditions cannot be translated into a query

    Returns:
        dict[str, Any]: The full document to persist
    """
    payload: dict[str, Any] = build_report_payload(reports_manager, params, request_user, stored_type)
    pin_public_id(payload, public_id)
    payload[ReportKey.PREDEFINED] = current_report.get(ReportKey.PREDEFINED, False)

    return payload
