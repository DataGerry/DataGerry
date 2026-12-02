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
Functional tests: a list read MongoDB refuses as malformed is the client's - 400 with the route's message

A ``?filter=`` passes the stage and operator allow-list but carries a value of the wrong kind (``$in`` over a number);
MongoDB refuses the aggregation, and each list route answers 400 - the client's to fix - instead of the 500 of a fault
(``iteration_error_answer``)
"""
import json
from http import HTTPStatus

import pytest

from cmdb.manager.license_manager.license_service import LicenseService
# -------------------------------------------------------------------------------------------------------------------- #

# Allowed by the guard, refused by MongoDB: $in needs an array
MALFORMED_FILTER: str = json.dumps({'public_id': {'$in': 5}})
ROUTES: list[str] = ['/objects/', '/types/', '/categories/', '/users/', '/groups/']
# The two lists whose errors the shared decorator answers (``route_utils.handle_manager_errors``) - the same rule
DECORATED_ROUTES: list[tuple[str, dict[str, str]]] = [
    ('/extendable_options/', {}),
    ('/docapi/template/', {'minimal': 'true'}),
]
DECORATED_IDS: list[str] = ['extendable-options', 'docapi-minimal']


@pytest.mark.parametrize('url', ROUTES)
def test_a_filter_mongodb_refuses_is_a_400(rest_api, url: str) -> None:
    """The client's malformed query - not a fault"""
    response = rest_api.get(url, query_string={'filter': MALFORMED_FILTER})

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()['message']


@pytest.mark.parametrize('url', ROUTES)
def test_the_same_route_without_the_mistake_answers(rest_api, url: str) -> None:
    """The control: a well-formed filter"""
    response = rest_api.get(url, query_string={'filter': json.dumps({'public_id': {'$in': [5]}})})

    assert response.status_code == HTTPStatus.OK


@pytest.fixture(name='licensed')
def fixture_licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every licensed feature on - the DocAPI list is licence-gated"""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, _feature: True)


@pytest.mark.usefixtures('licensed')
@pytest.mark.parametrize('url, extra', DECORATED_ROUTES, ids=DECORATED_IDS)
def test_a_decorated_list_answers_the_malformed_filter_400_too(rest_api, url: str, extra: dict[str, str]) -> None:
    """The shared decorator tells the client's malformed query from a fault like the hand-written arms"""
    response = rest_api.get(url, query_string={**extra, 'filter': MALFORMED_FILTER})

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()['message']


@pytest.mark.usefixtures('licensed')
@pytest.mark.parametrize('url, extra', DECORATED_ROUTES, ids=DECORATED_IDS)
def test_a_decorated_list_answers_a_well_formed_filter(rest_api, url: str, extra: dict[str, str]) -> None:
    """The control"""
    response = rest_api.get(url, query_string={**extra, 'filter': json.dumps({'public_id': {'$in': [5]}})})

    assert response.status_code == HTTPStatus.OK
