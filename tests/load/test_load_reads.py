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
The access-filtered reads at volume

Every read route an object list reaches - the list, the quick-search counter, the search, the per-Type count, the
export and a report run - measured for every kind of viewer: the administrator (unrestricted), a group holding the
devices on ``*`` (unconditional), one probe group per condition kind (field comparison, ``within``, ``in_network``,
``related_to``, user token, mixed) and the user in three probe groups.

Hard checks: no object read of the list or the search plans a ``COLLSCAN``; the access reads of a list do
not grow with its page size; no answer is a 503 (the query time budget) below the large tier. The timings are reported
and judged by generous budgets only
"""
import json
from collections.abc import Callable, Iterator
from http import HTTPStatus
from typing import Any

import pytest
from werkzeug.test import TestResponse

from cmdb.models.reports_model.cmdb_report_category import CmdbReportCategory
from cmdb.models.user_model import CmdbUser

from tests.load.load_constants import LoadTierName
from tests.load.load_generator import DEVICE_TYPE_IDS, DeviceField, ProbeKind
from tests.load.load_probe import access_reads
from tests.load.load_report import ScenarioResult
from tests.load.load_scenarios import LoadEnvironment, json_of, measure

pytestmark = pytest.mark.load

AREA: str = 'reads'
ADMIN: str = 'admin'
MULTI_GROUP: str = 'multi-group'
PAGE_SIZE: int = 50
SMALL_PAGE: int = 10
LARGE_PAGE: int = 500
SEARCH_TERM: str = 'dev-12'
SEARCH_LIMIT: int = 20
TOTAL_HEADER: str = 'X-Total-Count'
EXPORT_FORMAT: str = 'JsonExportFormat'
REPORT_NAME: str = 'load-report'
LIST_BUDGET: float = 1.0
SEARCH_BUDGET: float = 2.0
COUNT_BUDGET: float = 0.5
EXPORT_BUDGET: float = 2.0
RENDER_BUDGET: float = 0.5
EXPORT_SPAN: int = 2_000
REPORT_BUDGET: float = 5.0
UNFILTERED_NOTE: str = 'unfiltered total: COLLSCAN expected'
VIEWERS: list[str] = [ADMIN, *[kind.value for kind in ProbeKind], MULTI_GROUP]
UNFILTERED_VIEWERS: frozenset[str] = frozenset({ADMIN, ProbeKind.UNCONDITIONAL.value})
CONDITIONAL_VIEWERS: list[str] = [kind.value for kind in ProbeKind if kind != ProbeKind.UNCONDITIONAL]


def _user(env: LoadEnvironment, viewer: str) -> CmdbUser | None:
    """The request user of a viewer; None for the administrator (the client's default)"""
    if viewer == ADMIN:
        return None

    if viewer == MULTI_GROUP:
        return env.dataset.multi_group_user

    return env.dataset.probe_users[ProbeKind(viewer)]


def _as(env: LoadEnvironment, viewer: str) -> dict[str, Any]:
    """The client keywords of a viewer"""
    return env.as_user(_user(env, viewer))


def _assert_index_served(viewer: str, result: ScenarioResult) -> None:
    """
    No access-filtered object read scans the collection - the administrator's and the unconditional viewer's reads
    carry no access filter (every Type fully granted or open), and an unfiltered total is a collection scan by nature
    (as before the access rules), so they are reported, not judged
    """
    if viewer in UNFILTERED_VIEWERS:
        if result.plan.collection_scan:
            result.note = ', '.join(part for part in (result.note, UNFILTERED_NOTE) if part)

        return

    assert not result.plan.collection_scan, result.plan


def _no_budget_503(env: LoadEnvironment, response: TestResponse) -> None:
    """Below the large tier no read may run past the query time budget"""
    if env.tier.name != LoadTierName.LARGE:
        assert response.status_code != HTTPStatus.SERVICE_UNAVAILABLE, response.get_json()


def _list(env: LoadEnvironment, viewer: str, limit: int = PAGE_SIZE, view: str = 'native'
          ) -> Callable[[], TestResponse]:
    """The object list's first page"""
    return lambda: env.client.get('/objects/', query_string={'limit': limit, 'page': 1, 'view': view},
                                  **_as(env, viewer))


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_object_list(load_env: LoadEnvironment, viewer: str) -> None:
    """Index-served, the total counted, one page as stored"""
    result, response = measure(load_env, AREA, f'object list p1 x{PAGE_SIZE} - {viewer}', _list(load_env, viewer),
                               LIST_BUDGET)
    _no_budget_503(load_env, response)
    result.counts['matched'] = int(response.headers[TOTAL_HEADER])

    assert response.status_code == HTTPStatus.OK
    _assert_index_served(viewer, result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_rendered_object_list(load_env: LoadEnvironment, viewer: str) -> None:
    """The page the object screens show - every object rendered with its Type's information"""
    result, response = measure(load_env, AREA, f'object list rendered p1 x{PAGE_SIZE} - {viewer}',
                               _list(load_env, viewer, view='render'), RENDER_BUDGET)
    _no_budget_503(load_env, response)

    assert response.status_code == HTTPStatus.OK
    _assert_index_served(viewer, result)


@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value, ProbeKind.MIXED.value, MULTI_GROUP])
def test_the_access_reads_do_not_grow_with_the_page(load_env: LoadEnvironment, viewer: str) -> None:
    """The same access reads for 10 objects as for 500"""
    with load_env.recorder.record() as small:
        json_of(_list(load_env, viewer, SMALL_PAGE)())

    with load_env.recorder.record() as large:
        json_of(_list(load_env, viewer, LARGE_PAGE)())

    assert access_reads(small) == access_reads(large)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_quick_search_counter(load_env: LoadEnvironment, viewer: str) -> None:
    """The search bar's live counter"""
    result, response = measure(
        load_env, AREA, f'quick search count - {viewer}',
        lambda: load_env.client.get('/search/quick/count/', query_string={'searchValue': SEARCH_TERM},
                                    **_as(load_env, viewer)),
        SEARCH_BUDGET)
    _no_budget_503(load_env, response)

    assert response.status_code == HTTPStatus.OK
    _assert_index_served(viewer, result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_search(load_env: LoadEnvironment, viewer: str) -> None:
    """A text search, one page"""
    body: str = json.dumps([{'searchText': SEARCH_TERM, 'searchForm': 'text'}])
    result, response = measure(
        load_env, AREA, f'search text x{SEARCH_LIMIT} - {viewer}',
        lambda: load_env.client.post('/search/', data=body, content_type='application/json',
                                     query_string={'limit': SEARCH_LIMIT}, **_as(load_env, viewer)),
        SEARCH_BUDGET)
    _no_budget_503(load_env, response)
    result.counts['matched'] = json_of(response).get('total_results', 0)

    _assert_index_served(viewer, result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_count_of_a_type(load_env: LoadEnvironment, viewer: str) -> None:
    """The per-Type count route"""
    _, response = measure(
        load_env, AREA, f'count of a Type - {viewer}',
        lambda: load_env.client.get(f'/objects/count/{DEVICE_TYPE_IDS[0]}', **_as(load_env, viewer)),
        COUNT_BUDGET, explain=False)
    _no_budget_503(load_env, response)

    assert response.status_code == HTTPStatus.OK


@pytest.mark.parametrize('viewer', CONDITIONAL_VIEWERS + [MULTI_GROUP])
def test_the_count_of_a_type_is_what_the_viewer_reads(load_env: LoadEnvironment, viewer: str) -> None:
    """The count of a Type equals the objects of it the viewer's list shows - a conditional grant counts its matches
"""
    count: int = json_of(load_env.client.get(f'/objects/count/{DEVICE_TYPE_IDS[0]}', **_as(load_env, viewer)))
    listed = load_env.client.get('/objects/', query_string={
        'limit': 1, 'filter': json.dumps({'type_id': DEVICE_TYPE_IDS[0]})}, **_as(load_env, viewer))

    assert count == int(listed.headers[TOTAL_HEADER])


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_export_of_a_type(load_env: LoadEnvironment, viewer: str) -> None:
    """The readable objects of one device Type among the first 2,000 devices (200 at most) as JSON - the same span at
    every tier, so the per-object cost compares; the export reads every match and has no page"""
    first: int = load_env.dataset.layout.devices.first
    query: dict[str, Any] = {
        'filter': json.dumps({'type_id': DEVICE_TYPE_IDS[0], 'public_id': {'$lt': first + EXPORT_SPAN}}),
        'classname': EXPORT_FORMAT, 'sort': 'public_id', 'order': '1'}
    result, response = measure(
        load_env, AREA, f'export one Type, 200 at most (json) - {viewer}',
        lambda: load_env.client.get('/export/object/', query_string=query, **_as(load_env, viewer)),
        EXPORT_BUDGET)
    _no_budget_503(load_env, response)
    result.counts['bytes'] = len(response.get_data())

    assert response.status_code == HTTPStatus.OK
    _assert_index_served(viewer, result)


@pytest.fixture(scope='module', name='report_id')
def fixture_report_id(load_env: LoadEnvironment) -> Iterator[int]:
    """A report over the first device Type, created through the route as the administrator; deleted after"""
    category: dict[str, Any] = load_env.database[CmdbReportCategory.COLLECTION].find_one({})
    body: dict[str, Any] = {
        'report_category_id': category['public_id'], 'name': REPORT_NAME, 'type_id': DEVICE_TYPE_IDS[0],
        'selected_fields': [DeviceField.NAME.value, DeviceField.SIZE.value, DeviceField.STATUS.value],
        'conditions': {'condition': 'and', 'rules': []}, 'mds_mode': 'ROWS',
    }
    report_id: int = json_of(load_env.client.post('/reports/', json=body))

    yield report_id

    json_of(load_env.client.delete(f'/reports/{report_id}'))


@pytest.mark.parametrize('viewer', VIEWERS)
def test_a_report_run(load_env: LoadEnvironment, report_id: int, viewer: str) -> None:
    """The report over one device Type - every viewer reaches that Type on some objects (every probe role names every
    device Type), so every run answers; a conditional viewer's rows are its readable objects, judged per object"""
    note: str = 'judged per object' if viewer in CONDITIONAL_VIEWERS or viewer == MULTI_GROUP else ''
    _, response = measure(
        load_env, AREA, f'report run (one Type) - {viewer}',
        lambda: load_env.client.get(f'/reports/run/{report_id}', **_as(load_env, viewer)),
        REPORT_BUDGET, note=note)
    _no_budget_503(load_env, response)

    assert response.status_code == HTTPStatus.OK, response.get_json()
