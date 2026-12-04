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
Unit tests for cmdb.interface.rest_api.routes.ipam_routes.ipam_supernet_routes

Covers the route-glue responsibilities of all five SUPERNET routes: get_supernet_overview and
get_invalid_subnets_overview read page / page_size / search from the query string under their
IpamOverviewKey constants and apply the IpamSearch.MAX_QUERY_LENGTH truncation cap;
get_supernet_subnet_children forwards both path ids; unassign_subnets_route forwards the
body's 'subnet_ids' list (None when absent); export_supernet_subnets streams the workbook as
an attachment. Substantive behavior (top-level vs. flat list, minimum query length, KPI
computation, containment, detach semantics) belongs to the framework-layer builders and is
covered in the framework-layer tests; this module only exercises the transport boundary

The route function carries auth decorators that abort outside a real session, so each test
unwraps the decorator chain via __wrapped__ and calls the bare handler inside a Flask
test_request_context. build_supernet_overview and `read_ipam_managers` (the shared manager pair) are patched at
the route module path so no DB or business logic runs

The final section pins the error mapping every route shares: an HTTPException raised by a builder
(the 400s / 404s the framework layer aborts with) propagates untouched, while any other exception is
logged and turned into a 500. Those two arms decide whether a client sees the framework's message or
a generic server error, so each route is checked separately.
"""
from typing import Any, Callable
import csv
from io import StringIO
import re
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from werkzeug.exceptions import BadRequest, HTTPException, NotFound

from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import ObjectLogComment
from cmdb.models.special_type_model.ipam_constants import (
    IpamPagination,
    IpamSearch,
    IpamOverviewKey,
    IpamExport,
    IpamUnassignKey,
    IpAddressFamily,
)
from cmdb.interface.rest_api.routes.ipam_routes.ipam_supernet_routes import (
    get_supernet_overview,
    get_supernet_subnet_children,
    get_invalid_subnets_overview,
    unassign_subnets_route,
    export_supernet_subnets,
)
from tests.utils.type_acl_engine_stub import decide_by_type_access
# -------------------------------------------------------------------------------------------------------------------- #

MANAGER_PROVIDER_PATH: str = (
    'cmdb.manager.manager_provider_model.manager_provider.ManagerProvider'
)
ROUTE_PATH: str = 'cmdb.interface.rest_api.routes.ipam_routes.ipam_supernet_routes'
SUPERNET_PUBLIC_ID: int = 42
SUBNET_PUBLIC_ID: int = 7
# A children page the paging test asks for
CHILD_PAGE: int = 3
CHILD_PAGE_SIZE: int = 20


def _unwrap(func: Callable[..., Any]) -> Callable[..., Any]:
    """Strips the @verify_api_access / @insert_request_user decorators off a route function."""
    inner = func

    while hasattr(inner, '__wrapped__'):
        inner = inner.__wrapped__

    return inner


@pytest.fixture(name='bare_get_supernet_overview')
def fixture_bare_get_supernet_overview() -> Callable[..., Any]:
    """Returns the undecorated get_supernet_overview handler, callable inside a request context."""
    return _unwrap(get_supernet_overview)


@pytest.fixture(name='flask_app')
def fixture_flask_app() -> Flask:
    """Returns a minimal Flask app to host the test_request_context calls."""
    return Flask(__name__)


@pytest.fixture(name='patched_orchestrator')
def fixture_patched_orchestrator() -> Any:
    """
    Patches build_supernet_overview and `read_ipam_managers` at the route module path

    The orchestrator returns a sentinel payload so the route's DefaultResponse wrapper has
    something to serialise; tests assert against the captured kwargs on the orchestrator mock
    """
    payload: dict[str, Any] = {'sentinel': True}

    with patch(f'{ROUTE_PATH}.build_supernet_overview', return_value=payload) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())):
        yield mock_build


# -------------------------------------------------------------------------------------------------------------------- #
#                                            search query-param forwarding                                             #
# -------------------------------------------------------------------------------------------------------------------- #
def test_route_forwards_search_query_param_to_orchestrator(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """A 'search=10.0' query param is read under IpamOverviewKey.SEARCH and forwarded verbatim"""
    with flask_app.test_request_context('/?search=10.0'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.kwargs['search'] == '10.0'


def test_route_forwards_empty_search_when_query_param_missing(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """Missing 'search' query param → empty string forwarded so the framework restores top-level view"""
    with flask_app.test_request_context('/'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.kwargs['search'] == ''


def test_route_truncates_search_at_max_query_length(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """A search longer than IpamSearch.MAX_QUERY_LENGTH is truncated at the route boundary"""
    oversized: str = 'x' * (IpamSearch.MAX_QUERY_LENGTH + 50)

    with flask_app.test_request_context(f'/?search={oversized}'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    forwarded: str = patched_orchestrator.call_args.kwargs['search']
    assert len(forwarded) == IpamSearch.MAX_QUERY_LENGTH
    assert forwarded == 'x' * IpamSearch.MAX_QUERY_LENGTH


def test_route_passes_through_search_at_or_below_max_query_length(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """A search exactly at MAX_QUERY_LENGTH is forwarded unchanged - truncation is open-ended only"""
    at_limit: str = 'a' * IpamSearch.MAX_QUERY_LENGTH

    with flask_app.test_request_context(f'/?search={at_limit}'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.kwargs['search'] == at_limit


# -------------------------------------------------------------------------------------------------------------------- #
#                                          page / page_size forwarding                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
def test_route_forwards_default_page_and_page_size_when_not_provided(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """Missing page / page_size query params → 1 and IpamPagination.DEFAULT_PAGE_SIZE forwarded"""
    with flask_app.test_request_context('/'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.kwargs['page'] == 1
    assert patched_orchestrator.call_args.kwargs['page_size'] == IpamPagination.DEFAULT_PAGE_SIZE


def test_route_reads_page_and_page_size_from_request_args_under_enum_keys(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """page / page_size are read under their IpamOverviewKey constants and forwarded as integers"""
    assert IpamOverviewKey.PAGE == 'page'
    assert IpamOverviewKey.PAGE_SIZE == 'page_size'

    with flask_app.test_request_context('/?page=3&page_size=25'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.kwargs['page'] == 3
    assert patched_orchestrator.call_args.kwargs['page_size'] == 25


def test_route_forwards_public_id_argument_to_orchestrator(
    bare_get_supernet_overview: Callable[..., Any],
    flask_app: Flask,
    patched_orchestrator: Any,
) -> None:
    """The path's public_id flows through to build_supernet_overview as the third positional arg"""
    with flask_app.test_request_context('/'):
        bare_get_supernet_overview(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert patched_orchestrator.call_args.args[2] == SUPERNET_PUBLIC_ID


# -------------------------------------------------------------------------------------------------------------------- #
#                                          export_supernet_subnets                                                     #
# -------------------------------------------------------------------------------------------------------------------- #
@pytest.fixture(name='bare_export_supernet_subnets')
def fixture_bare_export_supernet_subnets() -> Callable[..., Any]:
    """Returns the undecorated export_supernet_subnets handler."""
    return _unwrap(export_supernet_subnets)


def test_export_route_returns_csv_attachment_download(
    bare_export_supernet_subnets: Callable[..., Any],
    flask_app: Flask,
) -> None:
    """The route returns the builder's bytes as a .csv attachment with the CSV mimetype"""
    content: bytes = b'fake-csv-bytes'

    with patch(f'{ROUTE_PATH}.build_supernet_subnets_csv', return_value=content) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context('/'):
        response = bare_export_supernet_subnets(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert response.mimetype == IpamExport.MIMETYPE
    assert response.data == content

    disposition: str = response.headers['Content-Disposition']
    # Quoted like every other export in the repo, and named by the shared scheme:
    # <timestamp>_ipam_supernet-<id>-subnets.csv
    assert re.fullmatch(
        r'attachment; filename="\d{4}_\d{2}_\d{2}-\d{2}_\d{2}_\d{2}_ipam_supernet-'
        + str(SUPERNET_PUBLIC_ID)
        + r'-subnets\.csv"',
        disposition,
    )

    mock_build.assert_called_once()


def test_export_route_body_parses_as_valid_csv(
    bare_export_supernet_subnets: Callable[..., Any],
    flask_app: Flask,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end: with the real builder, the route's body is parseable CSV with the expected rows"""
    rows: list[dict[str, Any]] = [{
        IpamOverviewKey.CIDR: '10.0.0.0/24',
        IpamOverviewKey.IP_RANGE: {IpamOverviewKey.FIRST: '10.0.0.0', IpamOverviewKey.LAST: '10.0.0.255'},
        IpamOverviewKey.USED_IPS: 3,
        IpamOverviewKey.FREE_IPS: 253,
        IpamOverviewKey.USAGE_PERCENT: 1.17,
    }]

    # Patch the data source, the supernet read and its family (IPv4) so the real build runs and emits real bytes.
    # The real builder also resolves the caller's ACL read scope, which reaches ManagerProvider deep in
    # the framework - patched at ITS OWN path rather than through the route module
    # patched by accident (patching an attribute of the shared class silences it everywhere). The access engine
    # answers from no access rule, so no Type is denied
    decide_by_type_access(monkeypatch, {})

    with patch('cmdb.framework.ipam.subnet_export.load_subnet_usage_rows', return_value=rows), \
         patch('cmdb.framework.ipam.subnet_export.load_supernet_object', return_value={}), \
         patch('cmdb.framework.ipam.subnet_export.supernet_family', return_value=IpAddressFamily.IPV4), \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         patch(f'{MANAGER_PROVIDER_PATH}.get_manager', return_value=MagicMock()), \
         flask_app.test_request_context('/'):
        response = bare_export_supernet_subnets(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    csv_rows: list[list[str]] = list(csv.reader(StringIO(response.data.decode('utf-8'))))

    # IPv4 supernet export keeps the trailing 'Usage (%)' column; CSV cells are text
    assert csv_rows[0] == IpamExport.HEADERS + [IpamExport.USAGE_HEADER]
    assert csv_rows[1] == ['10.0.0.0/24', '10.0.0.0 - 10.0.0.255', '3', '253', '1.17']


# -------------------------------------------------------------------------------------------------------------------- #
#                                          get_supernet_subnet_children                                                #
# -------------------------------------------------------------------------------------------------------------------- #
def test_children_route_forwards_both_path_ids_to_the_builder(flask_app: Flask) -> None:
    """The route passes the supernet and subnet public_ids (after the managers) to the builder"""
    bare = _unwrap(get_supernet_subnet_children)

    with patch(f'{ROUTE_PATH}.build_supernet_subnet_children', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/children/{SUBNET_PUBLIC_ID}'):
        bare(public_id=SUPERNET_PUBLIC_ID, subnet_id=SUBNET_PUBLIC_ID, request_user=MagicMock())

    args = mock_build.call_args.args
    assert args[2] == SUPERNET_PUBLIC_ID
    assert args[3] == SUBNET_PUBLIC_ID


def test_children_route_pages_nothing_when_the_request_names_no_page(flask_app: Flask) -> None:
    """The frontend expands a row with no paging parameters - the builder gets paging=None, every child"""
    bare = _unwrap(get_supernet_subnet_children)

    with patch(f'{ROUTE_PATH}.build_supernet_subnet_children', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/children/{SUBNET_PUBLIC_ID}'):
        bare(public_id=SUPERNET_PUBLIC_ID, subnet_id=SUBNET_PUBLIC_ID, request_user=MagicMock())

    assert mock_build.call_args.kwargs['paging'] is None


def test_children_route_forwards_the_requested_page(flask_app: Flask) -> None:
    """page / page_size on the query string reach the builder as the paging pair"""
    bare = _unwrap(get_supernet_subnet_children)
    url = (f'/overview/{SUPERNET_PUBLIC_ID}/subnets/children/{SUBNET_PUBLIC_ID}'
           f'?page={CHILD_PAGE}&page_size={CHILD_PAGE_SIZE}')

    with patch(f'{ROUTE_PATH}.build_supernet_subnet_children', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(url):
        bare(public_id=SUPERNET_PUBLIC_ID, subnet_id=SUBNET_PUBLIC_ID, request_user=MagicMock())

    assert mock_build.call_args.kwargs['paging'] == (CHILD_PAGE, CHILD_PAGE_SIZE)


def test_children_route_passes_builder_aborts_through(flask_app: Flask) -> None:
    """An HTTPException from the builder (e.g. 400 for a foreign subnet) is re-raised, not wrapped"""
    bare = _unwrap(get_supernet_subnet_children)

    with patch(f'{ROUTE_PATH}.build_supernet_subnet_children', side_effect=BadRequest('foreign')), \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/children/{SUBNET_PUBLIC_ID}'):
        with pytest.raises(HTTPException) as exc_info:
            bare(public_id=SUPERNET_PUBLIC_ID, subnet_id=SUBNET_PUBLIC_ID, request_user=MagicMock())

    assert exc_info.value.code == 400


# -------------------------------------------------------------------------------------------------------------------- #
#                                           get_invalid_subnets_overview                                               #
# -------------------------------------------------------------------------------------------------------------------- #
def test_invalid_route_forwards_page_page_size_and_search(flask_app: Flask) -> None:
    """The invalid-only route forwards public_id plus the page / page_size / search subset"""
    bare = _unwrap(get_invalid_subnets_overview)

    with patch(f'{ROUTE_PATH}.build_invalid_subnets_overview', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(
             f'/overview/{SUPERNET_PUBLIC_ID}/subnets/invalid?page=2&page_size=25&search=10.0'):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    args, kwargs = mock_build.call_args
    assert args[2] == SUPERNET_PUBLIC_ID
    assert kwargs.pop('request_user') is not None  # the read is ACL-scoped to the caller
    assert kwargs == {'page': 2, 'page_size': 25, 'search': '10.0'}


def test_invalid_route_applies_defaults_when_no_query_params(flask_app: Flask) -> None:
    """Absent params fall back to page 1, the default page size and an empty search"""
    bare = _unwrap(get_invalid_subnets_overview)

    with patch(f'{ROUTE_PATH}.build_invalid_subnets_overview', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/invalid'):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    _, kwargs = mock_build.call_args
    kwargs.pop('request_user', None)  # the read is ACL-scoped to the caller
    assert kwargs == {'page': 1, 'page_size': IpamPagination.DEFAULT_PAGE_SIZE, 'search': ''}


def test_invalid_route_truncates_search_at_max_query_length(flask_app: Flask) -> None:
    """The invalid-only route applies the same search-length cap as the main overview"""
    bare = _unwrap(get_invalid_subnets_overview)
    long_search: str = 'c' * (IpamSearch.MAX_QUERY_LENGTH + 10)

    with patch(f'{ROUTE_PATH}.build_invalid_subnets_overview', return_value={}) as mock_build, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/invalid?search={long_search}'):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    _, kwargs = mock_build.call_args
    assert kwargs['search'] == 'c' * IpamSearch.MAX_QUERY_LENGTH


# -------------------------------------------------------------------------------------------------------------------- #
#                                             unassign_subnets_route                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
def test_unassign_route_forwards_public_id_and_subnet_ids(flask_app: Flask) -> None:
    """The route forwards the supernet public_id and the body's 'subnet_ids' list verbatim"""
    bare = _unwrap(unassign_subnets_route)
    subnet_ids: list[int] = [SUBNET_PUBLIC_ID, SUBNET_PUBLIC_ID + 1]

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet', return_value={}) as mock_unassign, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/unassign', method='POST',
                                        json={IpamUnassignKey.SUBNET_IDS: subnet_ids}):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    args = mock_unassign.call_args.args
    assert args[2] == SUPERNET_PUBLIC_ID
    assert args[3] == subnet_ids


def test_unassign_route_forwards_the_request_user(flask_app: Flask) -> None:
    """
    The user reaches the detacher, which is what makes the write ACL-checked

    A route that does not forward it treats the detach as a raw
    `update_many_raw`, so nothing asked whether the caller may update SUBNET objects at all. It is a
    keyword argument, so a positional-only assertion would not have caught its absence.
    """
    bare = _unwrap(unassign_subnets_route)
    request_user = MagicMock()

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet', return_value={}) as mock_unassign, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/unassign', method='POST',
                                        json={IpamUnassignKey.SUBNET_IDS: [SUBNET_PUBLIC_ID]}):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=request_user)

    assert mock_unassign.call_args.kwargs['request_user'] is request_user


def test_unassign_route_hands_the_detacher_an_emitter_with_its_log_comment(flask_app: Flask) -> None:
    """Every detached SUBNET gets its log and webhook through the emitter, under the detach comment"""
    bare = _unwrap(unassign_subnets_route)
    request_user = MagicMock()
    emitter = MagicMock()

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet', return_value={}) as mock_unassign, \
         patch(f'{ROUTE_PATH}.build_object_write_emitter', return_value=emitter) as build_mock, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/unassign', method='POST',
                                        json={IpamUnassignKey.SUBNET_IDS: [SUBNET_PUBLIC_ID]}):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=request_user)

    build_mock.assert_called_once_with(request_user, ObjectLogComment.SUBNET_UNASSIGNED_FROM_SUPERNET.value)
    assert mock_unassign.call_args.kwargs['on_write'] is emitter


def test_unassign_route_forwards_none_when_subnet_ids_key_absent(flask_app: Flask) -> None:
    """A body without 'subnet_ids' (or no JSON body at all) forwards None so the detacher emits its own 400"""
    bare = _unwrap(unassign_subnets_route)

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet', return_value={}) as mock_unassign, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/unassign', method='POST', json={}):
        bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert mock_unassign.call_args.args[3] is None


def test_unassign_route_passes_builder_aborts_through(flask_app: Flask) -> None:
    """An HTTPException from the detacher (e.g. 400 for foreign ids) is re-raised, not wrapped"""
    bare = _unwrap(unassign_subnets_route)

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet', side_effect=BadRequest('foreign')), \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(f'/overview/{SUPERNET_PUBLIC_ID}/subnets/unassign', method='POST',
                                        json={IpamUnassignKey.SUBNET_IDS: [SUBNET_PUBLIC_ID]}):
        with pytest.raises(HTTPException) as exc_info:
            bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert exc_info.value.code == 400


# -------------------------------------------------------------------------------------------------------------------- #
#                                        unassign_subnets_route - request body guard                                   #
# -------------------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize('body', ['not-json-at-all', '{"subnet_ids": [', '[1, 2, 3]', ''])
def test_unassign_route_aborts_400_for_a_non_object_body(flask_app: Flask, body: str) -> None:
    """A body that is not a JSON object is rejected here, not reported as a missing 'subnet_ids'"""
    bare = _unwrap(unassign_subnets_route)

    with patch(f'{ROUTE_PATH}.unassign_subnets_from_supernet') as mock_unassign, \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context('/overview/7/subnets/unassign', method='POST',
                                        data=body, content_type='application/json'):
        with pytest.raises(HTTPException) as exc_info:
            bare(public_id=SUPERNET_PUBLIC_ID, request_user=MagicMock())

    assert exc_info.value.code == 400
    mock_unassign.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                              shared error mapping                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
ERROR_MAPPING_CASES: list[tuple[str, Any, str, dict[str, Any]]] = [
    ('build_supernet_overview', get_supernet_overview, '/overview/7', {'public_id': SUPERNET_PUBLIC_ID}),
    ('build_supernet_subnet_children', get_supernet_subnet_children, '/overview/7/subnets/children/9',
     {'public_id': SUPERNET_PUBLIC_ID, 'subnet_id': 9}),
    ('build_supernet_subnets_csv', export_supernet_subnets, '/overview/7/subnets/export',
     {'public_id': SUPERNET_PUBLIC_ID}),
    ('build_invalid_subnets_overview', get_invalid_subnets_overview, '/overview/7/subnets/invalid',
     {'public_id': SUPERNET_PUBLIC_ID}),
    ('unassign_subnets_from_supernet', unassign_subnets_route, '/overview/7/subnets/unassign',
     {'public_id': SUPERNET_PUBLIC_ID}),
]

ERROR_MAPPING_IDS: list[str] = [case[0] for case in ERROR_MAPPING_CASES]


@pytest.mark.parametrize('builder_name, route, path, kwargs', ERROR_MAPPING_CASES, ids=ERROR_MAPPING_IDS)
def test_an_unexpected_builder_failure_becomes_500(
    flask_app: Flask, builder_name: str, route: Any, path: str, kwargs: dict[str, Any],
) -> None:
    """Any non-HTTP exception from the framework layer is logged and mapped onto a 500"""
    bare = _unwrap(route)
    method = 'POST' if 'unassign' in path else 'GET'
    json_body = {IpamUnassignKey.SUBNET_IDS.value: [9]} if method == 'POST' else None

    with patch(f'{ROUTE_PATH}.{builder_name}', side_effect=RuntimeError('boom')), \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(path, method=method, json=json_body):
        with pytest.raises(HTTPException) as exc_info:
            bare(request_user=MagicMock(), **kwargs)

    assert exc_info.value.code == 500


@pytest.mark.parametrize('builder_name, route, path, kwargs', ERROR_MAPPING_CASES, ids=ERROR_MAPPING_IDS)
def test_an_http_exception_from_a_builder_propagates_untouched(
    flask_app: Flask, builder_name: str, route: Any, path: str, kwargs: dict[str, Any],
) -> None:
    """The framework's own 400 / 404 aborts reach the client instead of being masked as a 500"""
    bare = _unwrap(route)
    method = 'POST' if 'unassign' in path else 'GET'
    json_body = {IpamUnassignKey.SUBNET_IDS.value: [9]} if method == 'POST' else None
    not_found = NotFound('Supernet with public_id 7 was not found!')

    with patch(f'{ROUTE_PATH}.{builder_name}', side_effect=not_found), \
         patch(f'{ROUTE_PATH}.read_ipam_managers', return_value=(MagicMock(), MagicMock())), \
         flask_app.test_request_context(path, method=method, json=json_body):
        with pytest.raises(HTTPException) as exc_info:
            bare(request_user=MagicMock(), **kwargs)

    assert exc_info.value is not_found
