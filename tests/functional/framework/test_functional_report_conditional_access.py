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
Functional tests: a report on a Type held only through a conditional assignment

Servers are granted where the site is fulda; routers are granted to another group only. A report on each. Pinned over
the real routes: the server report is listed, read and run - the run answering the fulda server only, not the kassel
one; a report can be written on the server Type; the router report stays a 403 and unlisted. The per-Type report count
answers the server Type's total and refuses the router Type
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.object_model import CmdbObject
from cmdb.models.reports_model.cmdb_report import CmdbReport
from cmdb.models.reports_model.cmdb_report_category import CmdbReportCategory
from cmdb.models.type_model import CmdbType
from cmdb.interface.rest_api.routes.report_routes.report_constants import (
    REPORT_COUNT_TYPE_ACCESS_DENIED_MSG,
    REPORT_COUNT_TYPE_MISSING_MSG,
    REPORT_TARGET_TYPE_ACCESS_DENIED_MSG,
    REPORT_TYPE_ACCESS_DENIED_MSG,
    ReportRight,
)
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98300
SERVER, ROUTER = 98311, 98312
FULDA_SERVER, KASSEL_SERVER, ROUTER_OBJECT = 98321, 98322, 98323
CATEGORY_ID, SERVER_REPORT, ROUTER_REPORT = 98331, 98332, 98333
MISSING_TYPE: int = 98399
CREATED_NAME: str = 'conditional-report-created'
SITE: str = 'site'
EMPTY_CONDITIONS: dict[str, Any] = {'condition': 'and', 'rules': []}


def _report(public_id: int, type_id: int) -> dict[str, Any]:
    """A stored report on every object of a Type that names the site"""
    query: str = str({'$and': [{'fields': {'$elemMatch': {'name': SITE, 'value': {'$exists': True}}}},
                               {'type_id': type_id}]})

    return {'public_id': public_id, 'report_category_id': CATEGORY_ID, 'name': f'conditional-report-{public_id}',
            'type_id': type_id, 'selected_fields': [SITE], 'conditions': EMPTY_CONDITIONS,
            'report_query': {'data': query}, 'predefined': False, 'mds_mode': 'ROWS'}


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects, the reports and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': SITE, 'label': 'Site'}]
    database[CmdbType.COLLECTION].insert_many([make_type_doc(SERVER, 'cond-report-server', None, fields),
                                               make_type_doc(ROUTER, 'cond-report-router', None, fields)])
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(FULDA_SERVER, SERVER, [{'name': SITE, 'value': 'fulda'}]),
        make_object_doc(KASSEL_SERVER, SERVER, [{'name': SITE, 'value': 'kassel'}]),
        make_object_doc(ROUTER_OBJECT, ROUTER, [{'name': SITE, 'value': 'fulda'}])])
    database[CmdbReportCategory.COLLECTION].insert_one({'public_id': CATEGORY_ID, 'name': 'conditional-report',
                                                        'predefined': False})
    database[CmdbReport.COLLECTION].insert_many([_report(SERVER_REPORT, SERVER), _report(ROUTER_REPORT, ROUTER)])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER,), SITE, 'fulda', hidden_type_ids=(ROUTER,),
        rights=('base.framework.*', *(right.value for right in ReportRight))))

    yield access

    remove_conditional_access(database, access)
    database[CmdbReport.COLLECTION].delete_many({'$or': [{'public_id': {'$in': [SERVER_REPORT, ROUTER_REPORT]}},
                                                         {'name': CREATED_NAME}]})
    database[CmdbReportCategory.COLLECTION].delete_many({'public_id': CATEGORY_ID})
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': [SERVER, ROUTER]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER, ROUTER]}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


class TestTheServerReport:
    """A report on the conditionally granted Type"""

    def test_it_runs_answering_the_objects_in_scope(self, rest_api, access: ConditionalAccess) -> None:
        """The fulda server, not the kassel one"""
        response = rest_api.get(f'/reports/run/{SERVER_REPORT}', **_as(access))

        assert response.status_code == HTTPStatus.OK
        assert {row['public_id'] for row in response.get_json()} == {FULDA_SERVER}

    def test_its_definition_reads(self, rest_api, access: ConditionalAccess) -> None:
        """Its Type is readable"""
        assert rest_api.get(f'/reports/{SERVER_REPORT}', **_as(access)).status_code == HTTPStatus.OK

    def test_the_list_holds_it_and_not_the_router_report(self, rest_api, access: ConditionalAccess) -> None:
        """Listed and counted by reach"""
        body = rest_api.get('/reports/?limit=0', **_as(access)).get_json()
        listed: set[int] = {report['public_id'] for report in body['results']}

        assert SERVER_REPORT in listed and ROUTER_REPORT not in listed
        assert body['total'] == len(body['results'])

    def test_a_report_can_be_written_on_its_type(self, rest_api, access: ConditionalAccess) -> None:
        """The target Type is reached"""
        response = rest_api.post('/reports/', json={
            'report_category_id': CATEGORY_ID, 'name': CREATED_NAME, 'type_id': SERVER, 'selected_fields': [SITE],
            'conditions': EMPTY_CONDITIONS, 'mds_mode': 'ROWS'}, **_as(access))

        assert response.status_code == HTTPStatus.OK, response.get_json()


def _count_url(type_id: int) -> str:
    """The per-Type report count of a Type"""
    return f'/reports/{type_id}/count_reports_of_type'


class TestThePerTypeCount:
    """GET /reports/<type_id>/count_reports_of_type - as visible as the Type, counted in full"""

    def test_a_reached_type_answers_its_total(self, rest_api, access: ConditionalAccess) -> None:
        """Reached on some objects is enough; the count is the type-delete pre-check, so it is not narrowed"""
        response = rest_api.get(_count_url(SERVER), **_as(access))

        assert (response.status_code, response.get_json()) == (HTTPStatus.OK, 1)

    def test_an_unreached_type_is_a_403(self, rest_api, access: ConditionalAccess) -> None:
        """The router Type is reached on no object, so its reports are not counted for this caller"""
        response = rest_api.get(_count_url(ROUTER), **_as(access))

        assert (response.status_code, response.get_json()['message']) == (
            HTTPStatus.FORBIDDEN, REPORT_COUNT_TYPE_ACCESS_DENIED_MSG.format(type_id=ROUTER))

    def test_a_missing_type_is_a_404(self, rest_api, access: ConditionalAccess) -> None:
        """No Type carries the id - the same 404 for every caller, not a count of 0"""
        for kwargs in (_as(access), {}):
            response = rest_api.get(_count_url(MISSING_TYPE), **kwargs)

            assert (response.status_code, response.get_json()['message']) == (
                HTTPStatus.NOT_FOUND, REPORT_COUNT_TYPE_MISSING_MSG.format(type_id=MISSING_TYPE))

    def test_the_administrator_still_counts_the_router_type(self, rest_api, access: ConditionalAccess) -> None:
        """The seed keeps the administrators' unconditional assignment, so the refusal is the caller's alone"""
        response = rest_api.get(_count_url(ROUTER))

        assert (response.status_code, response.get_json()) == (HTTPStatus.OK, 1)


class TestTheRouterReport:
    """A report on a Type reached on no object"""

    def test_it_is_a_403(self, rest_api, access: ConditionalAccess) -> None:
        """Run and read alike"""
        expected: str = REPORT_TYPE_ACCESS_DENIED_MSG.format(public_id=ROUTER_REPORT)

        for url in (f'/reports/run/{ROUTER_REPORT}', f'/reports/{ROUTER_REPORT}'):
            response = rest_api.get(url, **_as(access))
            assert (response.status_code, response.get_json()['message']) == (HTTPStatus.FORBIDDEN, expected)

    def test_writing_one_is_a_403(self, rest_api, access: ConditionalAccess) -> None:
        """The target Type is not reached"""
        response = rest_api.post('/reports/', json={
            'report_category_id': CATEGORY_ID, 'name': CREATED_NAME, 'type_id': ROUTER, 'selected_fields': [SITE],
            'conditions': EMPTY_CONDITIONS, 'mds_mode': 'ROWS'}, **_as(access))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert response.get_json()['message'] == REPORT_TARGET_TYPE_ACCESS_DENIED_MSG.format(type_id=ROUTER)
