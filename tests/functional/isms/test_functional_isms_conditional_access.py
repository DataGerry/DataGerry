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
Functional tests: the ISMS of a user holding the assessed server Type only through a conditional assignment (``site``
equals ``fulda``)

Two servers - the fulda one in scope, the kassel one not - each assessed once. Pinned over the real routes: both risk
reports name the fulda server and type it with its Type's label, and blank the kassel server without a type; a new
assessment of the fulda server is written, one of the kassel server is refused like an assessment of a missing object
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.isms_model import IsmsRisk, IsmsRiskAssessment
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.security.license.license_constants import LicenseFeature
from cmdb.interface.rest_api.routes.isms_routes.isms_report_constants import HIDDEN_OBJECT_LABEL
from cmdb.interface.rest_api.routes.isms_routes.isms_routes_constants import UNKNOWN_ASSESSED_OBJECTS_MSG
from tests.functional.isms.test_functional_risk_assessment_route import (
    _ra_body,
    purge_referenced_persons,
    seed_referenced_persons,
)
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_type_doc
from tests.utils.person_objects import TEST_TYPE_IDS as PERSON_TEST_TYPE_IDS
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 99720
SERVER_TYPE: int = 99751
TYPE_LABEL: str = 'Conditional Server'
FULDA_SERVER, KASSEL_SERVER = 99752, 99753
RA_FULDA, RA_KASSEL, NEW_RA = 99761, 99762, 99763
# Its own Risk - the shared one of the risk-assessment tests stays theirs
RISK_ID: int = 99764
SEEDED_RA_IDS: list[int] = [RA_FULDA, RA_KASSEL]
SITE, NAME = 'site', 'name'
RIGHTS: tuple[str, ...] = ('base.framework.*', 'base.isms.*')

REPORTS_URL: str = '/isms/reports'
ASSESSMENTS_URL: str = '/isms/risk_assessments/'
# report -> (its object column, its object-type column)
REPORT_COLUMNS: dict[str, tuple[str, str]] = {
    'risk_assessments': ('assigned_object', 'assigned_object_type'),
    'risk_treatment_plan': ('object', 'object_type'),
}


def _object(public_id: int, site: str) -> dict[str, Any]:
    """A server of the given site"""
    return {'public_id': public_id, 'type_id': SERVER_TYPE, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc),
            'fields': [{'name': NAME, 'value': f'cond-isms-{public_id}'}, {'name': SITE, 'value': site}]}


@pytest.fixture(autouse=True)
def _isms_licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Licenses the ISMS feature so the gated routes are reachable"""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, feature: feature == LicenseFeature.ISMS)


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Type, the servers, the Risk, the assessments, the persons and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': NAME, 'label': 'Name'},
                                    {'type': 'text', 'name': SITE, 'label': 'Site'}]
    database[CmdbType.COLLECTION].insert_one({**make_type_doc(SERVER_TYPE, 'cond-isms-server', None, fields),
                                              'label': TYPE_LABEL})
    database[CmdbObject.COLLECTION].insert_many([_object(FULDA_SERVER, 'fulda'), _object(KASSEL_SERVER, 'kassel')])
    database[IsmsRisk.COLLECTION].insert_one({'public_id': RISK_ID, 'name': 'Cond risk'})
    database[IsmsRiskAssessment.COLLECTION].insert_many([
        {'public_id': RA_FULDA, 'risk_id': RISK_ID, 'object_id_ref_type': 'OBJECT', 'object_id': FULDA_SERVER},
        {'public_id': RA_KASSEL, 'risk_id': RISK_ID, 'object_id_ref_type': 'OBJECT', 'object_id': KASSEL_SERVER},
    ])
    seed_referenced_persons(database_manager, database_name)
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER_TYPE,), SITE, 'fulda', full_type_ids=tuple(PERSON_TEST_TYPE_IDS.values()),
        operations=('view', 'create', 'edit'), rights=RIGHTS))

    yield access

    remove_conditional_access(database, access)
    purge_referenced_persons(database_manager, database_name)
    # By the Risk: a written assessment may carry a server-assigned id
    database[IsmsRiskAssessment.COLLECTION].delete_many({'risk_id': RISK_ID})
    database[IsmsRisk.COLLECTION].delete_many({'public_id': RISK_ID})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': [FULDA_SERVER, KASSEL_SERVER]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': SERVER_TYPE})


def _rows(rest_api, access: ConditionalAccess, report: str) -> dict[int, dict[str, Any]]:
    """The seeded assessments' rows of one report, by assessment, as the conditionally granted user"""
    response = rest_api.get(f'{REPORTS_URL}/{report}', user=access.user, query_string={
        'limit': 0, 'sort': 'public_id', 'order': 1, 'filter': json.dumps({'public_id': {'$in': SEEDED_RA_IDS}})})
    assert response.status_code == HTTPStatus.OK, response.get_json()

    return dict(zip(SEEDED_RA_IDS, response.get_json()['results']))


@pytest.mark.parametrize('report', list(REPORT_COLUMNS))
def test_the_server_in_scope_is_named_and_typed(rest_api, access: ConditionalAccess, report: str) -> None:
    """The fulda server's summary line names it; its Type's label types it"""
    object_key, type_key = REPORT_COLUMNS[report]
    row = _rows(rest_api, access, report)[RA_FULDA]

    assert f'cond-isms-{FULDA_SERVER}' in row[object_key]
    assert row[type_key] == TYPE_LABEL


@pytest.mark.parametrize('report', list(REPORT_COLUMNS))
def test_the_server_out_of_scope_is_blank_and_untyped(rest_api, access: ConditionalAccess, report: str) -> None:
    """Blank - not 'Unknown object' - and no type label joined"""
    object_key, type_key = REPORT_COLUMNS[report]
    row = _rows(rest_api, access, report)[RA_KASSEL]

    assert row[object_key] == HIDDEN_OBJECT_LABEL
    assert type_key not in row


def test_an_assessment_of_the_server_in_scope_is_written(rest_api, access: ConditionalAccess) -> None:
    """The fulda server passes the assessed-object gate"""
    response = rest_api.post(ASSESSMENTS_URL, user=access.user,
                             json=_ra_body(NEW_RA, risk_id=RISK_ID, object_id_ref_type='OBJECT',
                                           object_id=FULDA_SERVER))

    assert response.status_code == HTTPStatus.CREATED, response.get_json()


def test_an_assessment_of_the_server_out_of_scope_is_refused_like_a_missing_one(rest_api,
                                                                               access: ConditionalAccess) -> None:
    """The kassel server: the same 400 a missing object gets; nothing written"""
    response = rest_api.post(ASSESSMENTS_URL, user=access.user,
                             json=_ra_body(NEW_RA, risk_id=RISK_ID, object_id_ref_type='OBJECT',
                                           object_id=KASSEL_SERVER))

    assert (response.status_code, response.get_json()['message']) == (
        HTTPStatus.BAD_REQUEST, UNKNOWN_ASSESSED_OBJECTS_MSG.format(unknown=[KASSEL_SERVER]))
