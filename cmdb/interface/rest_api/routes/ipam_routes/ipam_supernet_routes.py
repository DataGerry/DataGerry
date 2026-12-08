# DATAGERRY - OpenSource Enterprise CMDB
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
REST routes for SUPERNET-centric IPAM views

Exposes the paginated top-level supernet overview that powers the supernet overview view,
a per-subnet 'direct children' endpoint used to lazily expand a subnet row in that view, the
paginated invalid-subnets-only overview that lists subnets whose CIDR no longer fits inside
the supernet, and the batch 'unassign subnets' endpoint that clears dg-supernet-ref on
multiple SUBNETs at once

Three things here deliberately differ from the sibling SUBNET routes; none of them is an
oversight:

* **The unassign write is one bulk write, not a per-object ``update_object``.**
  ``supernet_membership.clear_supernet_ref`` sends one single-document statement per SUBNET, together,
  each re-asserting the current supernet reference - which closes the TOCTOU window between
  validation and write, and keeps the batch to one round trip. Each statement carries the version bump
  and edit stamp, and the route writes the change log and webhook of every SUBNET it detached, so the
  detach records what any object edit records. The access check runs before the one write: once on the SUBNET
  Type, then on every target SUBNET itself; the SUBNET routes check per owner inside each write instead.
* **The subnets CSV export has no row limit.** Its SUBNET counterpart refuses an export above
  ``IpamSubnetIpsExport.MAX_EXPORT_ROWS`` because it generates one row per address of a CIDR - an
  address space, not data. This export writes one row per stored SUBNET the caller may read, which
  the supernet overview already loads on every request, so it is bounded by the data like that view.
* **The children endpoint is unpaginated.** Every other route on this blueprint pages its rows;
  this one returns all direct CIDR-children of the expanded subnet in a single response, which is
  also what the frontend expects.

These routes are transport glue: reading the query string / body, resolving the managers and
mapping failures onto HTTP. The payloads themselves are built by ``cmdb.framework.ipam``
"""
from logging import Logger, getLogger
from typing import Any

from werkzeug import Response


from cmdb.utils import CONTENT_DISPOSITION_HEADER, attachment_disposition
from cmdb.models.user_model import CmdbUser
from cmdb.models.special_type_model.ipam_constants import (
    IpamUnassignKey,
    IpamExport,
)
from cmdb.framework.ipam.supernet_overview import (
    build_invalid_subnets_overview,
    build_supernet_overview,
    build_supernet_subnet_children,
)
from cmdb.framework.ipam.subnet_export import build_supernet_subnets_csv
from cmdb.framework.ipam.supernet_membership import unassign_subnets_from_supernet
from cmdb.framework.exporter.export_filename_helper import build_ipam_export_filename
from cmdb.interface.rest_api.routes.ipam_routes.ipam_route_helper import (
    read_json_object_body,
    read_ipam_managers,
    read_optional_pagination_params,
    read_pagination_params,
    read_search_param,
)
from cmdb.interface.route_utils import handle_route_errors, insert_request_user, verify_api_access
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.routes.ipam_routes.ipam_route_constants import IpamRight
from cmdb.interface.rest_api.responses import DefaultResponse
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper import (
    build_object_write_emitter,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import ObjectLogComment
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

ipam_supernet_blueprint = APIBlueprint('ipam_supernet', __name__)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@ipam_supernet_blueprint.route('/overview/<int:public_id>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@ipam_supernet_blueprint.protect(auth=True, right=IpamRight.VIEW.value)
@handle_route_errors("while building the overview for Supernet with ID: {public_id}")
def get_supernet_overview(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET` route returning the paginated supernet overview payload

    The KPI strip in 'supernet' is computed against every subnet under the supernet regardless
    of nesting depth, so totals stay stable as the user paginates or filters. The 'subnets'
    block lists rows paginated with the same page / page_size semantics used by the subnet
    overview. Every row carries 'has_children: bool' so the frontend can render an expand
    caret without a probe request

    Without 'search' the block lists only top-level subnets - those whose CIDR is not strictly
    contained by any sibling. With a non-empty 'search', the tree shape is dropped and the
    block returns a flat list of every subnet under the supernet (any nesting depth) whose
    'network' property contains the query as a case-insensitive substring, still paginated

    Query params:
        page (int, default=1): 1-based page number; clamped into the valid range server-side
        page_size (int, default=50): page size; clamped into [1, 500] server-side
        search (str, optional): case-insensitive substring filter against each subnet's
            'network' property; empty / whitespace and queries shorter than
            IpamSearch.MIN_QUERY_LENGTH are ignored, queries longer than
            IpamSearch.MAX_QUERY_LENGTH are truncated at the route boundary

    Args:
        public_id (int): public_id of the SUPERNET CmdbObject to summarise
        request_user (CmdbUser): CmdbUser making the request

    Raises:
        HTTPException: 404 when no object with this public_id exists, 400 when it is not a SUPERNET
                       or no SUPERNET / SUBNET CmdbType is defined

    Returns:
        Response: {'supernet': {...summary, public_id}, 'subnets': {page, page_size, total,
            rows: [...subnet rows with has_children]}}
    """
    page, page_size = read_pagination_params()
    search: str = read_search_param()

    objects_manager, types_manager = read_ipam_managers(request_user)

    overview: dict[str, Any] = build_supernet_overview(
        objects_manager,
        types_manager,
        public_id,
        request_user=request_user,
        page=page,
        page_size=page_size,
        search=search,
    )

    return DefaultResponse(overview).make_response()


@ipam_supernet_blueprint.route(
    '/overview/<int:public_id>/subnets/children/<int:subnet_id>',
    methods=['GET'],
)
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@ipam_supernet_blueprint.protect(auth=True, right=IpamRight.VIEW.value)
@handle_route_errors("while loading children of Subnet {subnet_id} under Supernet {public_id}")
def get_supernet_subnet_children(public_id: int, subnet_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET` route returning the direct CIDR-children of a subnet under the given supernet

    Used by the frontend to lazily populate one expanded row in the supernet overview. Returns
    one level of nesting only; nested expansions issue further requests against this endpoint
    against the child's id. Children are returned in ascending CIDR order and each row carries
    'has_children: bool'

    **Paging is optional.** Without 'page' and 'page_size' every direct child comes back in one
    response - what the frontend expects when it expands a row. A client that sends either gets the
    standard IPAM page: page_size clamped into [1, 500] (default 50), a page past the end serves the
    last page. 'total' is the number of direct children either way

    Query params:
        page (int, optional): 1-based page number; clamped server-side. Paging starts when this or
            'page_size' is sent
        page_size (int, optional): page size; clamped into [1, 500] server-side

    Args:
        public_id (int): public_id of the SUPERNET CmdbObject the subnet lives under
        subnet_id (int): public_id of the parent SUBNET whose direct children are returned
        request_user (CmdbUser): CmdbUser making the request

    Raises:
        HTTPException: 404 when the supernet does not exist, 400 when the public_id is not a
                       SUPERNET, when no SUPERNET / SUBNET CmdbType is defined, or when subnet_id is
                       not a SUBNET assigned to this supernet

    Returns:
        Response: {'parent': {'public_id': subnet_id}, 'rows': [child_row, ...], 'total': n}, plus the
            clamped 'page' and 'page_size' when the request paged
    """
    paging: tuple[int, int] | None = read_optional_pagination_params()
    objects_manager, types_manager = read_ipam_managers(request_user)

    children: dict[str, Any] = build_supernet_subnet_children(
        objects_manager,
        types_manager,
        public_id,
        subnet_id,
        request_user,
        paging=paging,
    )

    return DefaultResponse(children).make_response()


@ipam_supernet_blueprint.route('/overview/<int:public_id>/subnets/export', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@ipam_supernet_blueprint.protect(auth=True, right=IpamRight.VIEW.value)
@handle_route_errors("while exporting subnets for Supernet with ID: {public_id}")
def export_supernet_subnets(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET` route exporting all assigned subnets of a supernet as a CSV (.csv) file

    Returns every subnet referencing the supernet (any nesting depth) that the caller may read as a
    single CSV table in ascending CIDR order, with the columns CIDR, IP range, used IPs and free IPs,
    plus a trailing usage-percent column for an IPv4 supernet only (an IPv6 table omits it). The file
    is returned as an attachment download.

    **There is no row limit, by design**: every readable subnet is written however many there are.
    The SUBNET IP export's ``IpamSubnetIpsExport.MAX_EXPORT_ROWS`` guards a generated address space;
    these rows are stored documents, bounded by the data like the supernet overview that lists them

    Args:
        public_id (int): public_id of the SUPERNET CmdbObject whose subnets are exported
        request_user (CmdbUser): CmdbUser making the request

    Raises:
        HTTPException: 404 when the supernet does not exist, 400 when the public_id is not a
                       SUPERNET or no SUPERNET / SUBNET CmdbType is defined

    Returns:
        Response: The .csv file as an attachment download
    """
    objects_manager, types_manager = read_ipam_managers(request_user)

    content: bytes = build_supernet_subnets_csv(objects_manager, types_manager, public_id, request_user)

    filename: str = build_ipam_export_filename(
        IpamExport.FILENAME_SUBJECT_TEMPLATE.format(public_id=public_id),
        IpamExport.FILE_EXTENSION,
    )

    return Response(
        content,
        mimetype=IpamExport.MIMETYPE,
        # Quoted like every other export in the repo: an unquoted filename is only safe as long
        # as the template never yields a space or a separator character
        headers={CONTENT_DISPOSITION_HEADER: attachment_disposition(filename)},
    )


@ipam_supernet_blueprint.route('/overview/<int:public_id>/subnets/invalid', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@ipam_supernet_blueprint.protect(auth=True, right=IpamRight.VIEW.value)
@handle_route_errors("while building the invalid-subnets overview for Supernet with ID: {public_id}")
def get_invalid_subnets_overview(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET` route returning the paginated invalid-subnets-only overview payload

    Same envelope as ``get_supernet_overview`` ('supernet' summary block, 'subnets' page block,
    top-level 'invalid_count'), but 'subnets.rows' is a flat list (no tree shape) of every
    subnet under the supernet whose CIDR does NOT sit strictly inside the supernet's current
    CIDR. Each row carries the same shape as the main overview rows so the FE can reuse its
    row template; invalid rows ordered by ascending CIDR with unparsable-CIDR rows trailing

    Query params:
        page (int, default=1): 1-based page number; clamped into the valid range server-side
        page_size (int, default=50): page size; clamped into [1, 500] server-side
        search (str, optional): case-insensitive substring filter against each invalid subnet's
            'network' property; empty / whitespace and queries shorter than
            IpamSearch.MIN_QUERY_LENGTH are ignored, queries longer than
            IpamSearch.MAX_QUERY_LENGTH are truncated at the route boundary

    Args:
        public_id (int): public_id of the SUPERNET CmdbObject whose invalid subnets are listed
        request_user (CmdbUser): CmdbUser making the request

    Raises:
        HTTPException: 404 when no object with this public_id exists, 400 when it is not a SUPERNET
                       or no SUPERNET / SUBNET CmdbType is defined

    Returns:
        Response: {'supernet': {...summary, public_id}, 'subnets': {page, page_size, total,
            rows: [...invalid subnet rows]}, 'invalid_count': int}
    """
    page, page_size = read_pagination_params()
    search: str = read_search_param()

    objects_manager, types_manager = read_ipam_managers(request_user)

    overview: dict[str, Any] = build_invalid_subnets_overview(
        objects_manager,
        types_manager,
        public_id,
        request_user=request_user,
        page=page,
        page_size=page_size,
        search=search,
    )

    return DefaultResponse(overview).make_response()


# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@ipam_supernet_blueprint.route('/overview/<int:public_id>/subnets/unassign', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@ipam_supernet_blueprint.protect(auth=True, right=IpamRight.EDIT.value)
@handle_route_errors("while unassigning subnets from Supernet with ID: {public_id}")
def unassign_subnets_route(public_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route that detaches one or more SUBNETs from the supernet

    Clears the 'dg-supernet-ref' field value to None on every SUBNET CmdbObject named in the
    request body, validate-all-or-nothing: if any id is not a SUBNET currently assigned to
    the supernet, the route aborts 400 with the offending ids and no write happens. CIDR-
    children of detached SUBNETs are left attached - they keep their own dg-supernet-ref and
    will surface as new top-level rows on the next overview load

    **How the write happens matters here.** The whole batch is ONE unordered bulk write of
    single-document statements whose filters re-assert the current supernet reference, so a SUBNET
    that a concurrent writer reassigned in between is skipped rather than clobbered. Every detached
    SUBNET gets what an object edit gets: a version bump and edit stamp in the same statement, and an
    EDIT change-log entry plus an UPDATE webhook afterwards - both best-effort, so a lost one is logged
    under ``OBJECT_LOG_LOST`` and does not fail the request. A skipped SUBNET gets neither.

    The access rules are asked before the write: ``verify_subnet_write_access`` checks whether the
    caller may edit any SUBNET object at all, then every target SUBNET is judged itself (a conditional
    assignment grants only the SUBNETs its conditions match), so a refusal changes nothing.

    Body:
        subnet_ids (list[int]): public_ids of SUBNETs to detach; must be a non-empty list,
            duplicates are silently collapsed while preserving input order

    Args:
        public_id (int): public_id of the SUPERNET CmdbObject the subnets are detached from
        request_user (CmdbUser): CmdbUser making the request; resolves the managers and is checked
                                 against the access rules for the SUBNETs before anything is written

    Raises:
        HTTPException: 400 when the body is not a JSON object, when 'subnet_ids' is missing / empty /
                       malformed, when an id is not a SUBNET assigned to this supernet, when the
                       public_id is not a SUPERNET or no SUPERNET / SUBNET CmdbType is defined, or
                       when more than IpamUnassignLimits.MAX_SUBNET_IDS ids are named;
                       403 when the access rules deny the caller the UPDATE permission on a SUBNET;
                       404 when the supernet does not exist

    Returns:
        Response: {'subnet_ids': [int, ...], 'unassigned_count': int}; subnet_ids echoes the
            deduplicated request order
    """
    payload: dict[str, Any] = read_json_object_body()

    objects_manager, types_manager = read_ipam_managers(request_user)

    result: dict[str, Any] = unassign_subnets_from_supernet(
        objects_manager,
        types_manager,
        public_id,
        payload.get(IpamUnassignKey.SUBNET_IDS),
        request_user=request_user,
        on_write=build_object_write_emitter(request_user, ObjectLogComment.SUBNET_UNASSIGNED_FROM_SUPERNET.value),
    )

    return DefaultResponse(result).make_response()
