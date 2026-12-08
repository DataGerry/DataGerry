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
Both answer 500 - a fault of the server, not the client's query. The caller is outside the administrator group: an
administrator reads no assignment
"""
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.user_model import CmdbUser
from tests.utils.collection_read_outage import fail_collection_reads
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects/'
TYPES_URL: str = '/types/'
ROUTES: list[str] = [OBJECTS_URL, TYPES_URL]
VIEWER_GROUP_ID: int = 9791
VIEWER_ID: int = 9792
VIEWER_NAME: str = 'fn-outage-viewer'
FRAMEWORK_RIGHTS: list[str] = ['base.framework.*']


@pytest.fixture(name='viewer')
def fixture_viewer(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[dict[str, Any]]:
    """The client keywords of a user outside the administrator group, holding the framework rights"""
    database = database_manager.connector.client[database_name]
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': VIEWER_GROUP_ID, 'name': 'fn-outage-viewers',
                                                   'label': 'Viewers', 'rights': FRAMEWORK_RIGHTS})
    database[CmdbUser.COLLECTION].insert_one({'public_id': VIEWER_ID, 'user_name': VIEWER_NAME, 'active': True,
                                              'group_ids': [VIEWER_GROUP_ID],
                                              'registration_time': datetime.now(timezone.utc)})

    yield {'user': CmdbUser(public_id=VIEWER_ID, user_name=VIEWER_NAME, active=True,
                            group_ids=[VIEWER_GROUP_ID])}

    database[CmdbUser.COLLECTION].delete_many({'public_id': VIEWER_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': VIEWER_GROUP_ID})


@pytest.fixture(name='assignments_down')
def fixture_assignments_down(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Every read of the assignments collection fails as the database would; the answer ends the outage"""
    return fail_collection_reads(monkeypatch, CmdbAccessAssignment.COLLECTION)


@pytest.mark.parametrize('url', ROUTES)
def test_an_outage_of_the_access_rules_answers_no_data(rest_api, assignments_down: Callable[[], None],
                                                       viewer: dict[str, Any], url: str) -> None:
    """A failure - not a page, not a refusal; after the outage the same request answers"""
    status: int = rest_api.get(url, **viewer).status_code

    assert status not in (HTTPStatus.OK, HTTPStatus.FORBIDDEN)
    assert status >= HTTPStatus.BAD_REQUEST

    assignments_down()

    assert rest_api.get(url, **viewer).status_code == HTTPStatus.OK


@pytest.mark.usefixtures('assignments_down')
def test_an_administrator_reads_no_assignment(rest_api) -> None:
    """The outage does not reach the administrators' lists"""
    assert rest_api.get(OBJECTS_URL).status_code == HTTPStatus.OK
    assert rest_api.get(TYPES_URL).status_code == HTTPStatus.OK


@pytest.mark.usefixtures('assignments_down')
def test_the_type_list_answers_500(rest_api, viewer: dict[str, Any]) -> None:
    """A fault of the server, said as one"""
    assert rest_api.get(TYPES_URL, **viewer).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


@pytest.mark.usefixtures('assignments_down')
def test_the_object_list_answers_500(rest_api, viewer: dict[str, Any]) -> None:
    """A fault of the server, said as one"""
    assert rest_api.get(OBJECTS_URL, **viewer).status_code == HTTPStatus.INTERNAL_SERVER_ERROR
