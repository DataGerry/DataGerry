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
Functional tests: the Rack views of a user holding the member Type only through a conditional assignment (the name
equals ``server-01``), the Rack Type in full

On the Rack-locations fixture: server-01 and server-02 mounted into rack-a. Pinned over the real routes: the overview
names server-01; server-02's row stays (its slot occupied) without its summary line, but with its Type's label - the
Type is reached on some objects, its definition readable (R5); the mount-of-object read answers for server-01 and
refuses server-02
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.rack_model import CmdbRackMount
from tests.functional.framework.test_functional_rack_locations import (  # pylint: disable=unused-import
    MEMBER_WITH_FIELD_ID,
    NAME_FIELD,
    RACK_ID,
    RACK_TYPE_ID,
    RACKS_URL,
    SECOND_MEMBER_ID,
    WITH_LOCATION_TYPE_ID,
    _ipam_licensed,
    _mount,
    _seed_types,
    fixture_collections,
)
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98700
RIGHTS: tuple[str, ...] = ('base.framework.*',)


@pytest.fixture(name='access')
def fixture_access(collections: Any, database_manager: MongoDatabaseManager,
                   database_name: str, rest_api) -> Iterator[ConditionalAccess]:
    """Both servers mounted by the administrator, then the conditional grant; removed after"""
    del collections
    assert _mount(rest_api, MEMBER_WITH_FIELD_ID).status_code == HTTPStatus.CREATED
    assert _mount(rest_api, SECOND_MEMBER_ID).status_code == HTTPStatus.CREATED
    database = database_manager.connector.client[database_name]
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (WITH_LOCATION_TYPE_ID,), NAME_FIELD, 'server-01', full_type_ids=(RACK_TYPE_ID,), rights=RIGHTS))

    yield access

    remove_conditional_access(database, access)
    database[CmdbRackMount.COLLECTION].delete_many({'rack_id': RACK_ID})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def _rows(overview: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Every row of every area of an overview, by its object"""
    return {row['object_id']: row for rows in overview['areas'].values() for row in rows if row.get('object_id')}


def test_the_overview_names_the_member_in_scope_and_keeps_the_other_s_type(rest_api,
                                                                           access: ConditionalAccess) -> None:
    """server-02 occupies its slot, without its line, with its Type's label"""
    response = rest_api.get(f'{RACKS_URL}/{RACK_ID}/overview', **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    rows = _rows(response.get_json())
    assert 'server-01' in rows[MEMBER_WITH_FIELD_ID]['summary_line']
    assert rows[SECOND_MEMBER_ID]['summary_line'] is None
    assert rows[SECOND_MEMBER_ID]['type_label'] == rows[MEMBER_WITH_FIELD_ID]['type_label'] is not None


def test_the_mount_of_object_read_judges_the_object(rest_api, access: ConditionalAccess) -> None:
    """server-01 answers, server-02 is a 403"""
    assert rest_api.get(f'{RACKS_URL}/mounts/object/{MEMBER_WITH_FIELD_ID}',
                        **_as(access)).status_code == HTTPStatus.OK
    assert rest_api.get(f'{RACKS_URL}/mounts/object/{SECOND_MEMBER_ID}',
                        **_as(access)).status_code == HTTPStatus.FORBIDDEN
