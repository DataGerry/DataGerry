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
Functional tests for a failed read of the access rules, through the routes

While the assignments cannot be read, a route deciding access fails - never a list answered as if nothing were
restricted, never a 403 - both on a path still calling the old type ACL names (the object list) and on one calling
the engine itself (the Type list with its allowed operations); once the read works again, the same request answers.
Both answer 500 - a fault of the server, not the client's query
"""
from collections.abc import Callable
from http import HTTPStatus

import pytest

from cmdb.models.access_model import CmdbAccessAssignment
from tests.utils.collection_read_outage import fail_collection_reads
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects/'
TYPES_URL: str = '/types/'
ROUTES: list[str] = [OBJECTS_URL, TYPES_URL]


@pytest.fixture(name='assignments_down')
def fixture_assignments_down(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Every read of the assignments collection fails as the database would; the answer ends the outage"""
    return fail_collection_reads(monkeypatch, CmdbAccessAssignment.COLLECTION)


@pytest.mark.parametrize('url', ROUTES)
def test_an_outage_of_the_access_rules_answers_no_data(rest_api, assignments_down: Callable[[], None],
                                                       url: str) -> None:
    """A failure - not a page, not a refusal; after the outage the same request answers"""
    status: int = rest_api.get(url).status_code

    assert status not in (HTTPStatus.OK, HTTPStatus.FORBIDDEN)
    assert status >= HTTPStatus.BAD_REQUEST

    assignments_down()

    assert rest_api.get(url).status_code == HTTPStatus.OK


@pytest.mark.usefixtures('assignments_down')
def test_the_type_list_answers_500(rest_api) -> None:
    """A fault of the server, said as one"""
    assert rest_api.get(TYPES_URL).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


@pytest.mark.usefixtures('assignments_down')
def test_the_object_list_answers_500(rest_api) -> None:
    """A fault of the server, said as one"""
    assert rest_api.get(OBJECTS_URL).status_code == HTTPStatus.INTERNAL_SERVER_ERROR
