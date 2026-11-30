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
The harness itself: the generated database is what the scenarios assume

The tier's object count, the production indexes, a scope block on every object (built by the real computation), every
stored scope accepted by the scope check route, and the access engine answering the probe users through the real list
route - the administrator reads every object, a conditional probe user fewer
"""
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.models.access_model import CmdbAccessAssignment
from cmdb.models.object_model import CmdbObject

from tests.load.load_generator import ProbeKind
from tests.load.load_scenarios import LoadEnvironment, json_of

pytestmark = pytest.mark.load

PRODUCTION_OBJECT_INDEXES: set[str] = {'type_id', 'fields_name_value', 'scope_locations', 'scope_networks',
                                       'scope_ips', 'scope_related', 'system_ref_kind_id'}
TOTAL_HEADER: str = 'X-Total-Count'
SCOPE_BLOCK: str = '_scope'
CHECK_URL: str = '/access/assignments/check'
UNCONDITIONAL: str = '*'


def _objects(env: LoadEnvironment) -> Any:
    """The object collection"""
    return env.database[CmdbObject.COLLECTION]


def test_the_tier_size_is_stored(load_env: LoadEnvironment) -> None:
    """Exactly the tier's objects"""
    assert _objects(load_env).count_documents({}) == load_env.tier.objects


def test_the_production_indexes_exist(load_env: LoadEnvironment) -> None:
    """Booted like production - the access paths' indexes are there"""
    assert PRODUCTION_OBJECT_INDEXES <= set(_objects(load_env).index_information())


def test_every_object_carries_its_scope_block(load_env: LoadEnvironment) -> None:
    """Computed by the real refresh; a device names its location chain, its networks and its address"""
    layout = load_env.dataset.layout
    device: dict[str, Any] = _objects(load_env).find_one({'public_id': layout.devices.first})

    assert _objects(load_env).count_documents({SCOPE_BLOCK: {'$exists': False}}) == 0
    assert device[SCOPE_BLOCK]['locations']
    assert len(device[SCOPE_BLOCK]['networks']) == 2
    assert len(device[SCOPE_BLOCK]['ips']) == 1
    assert device[SCOPE_BLOCK]['related']


def test_every_stored_scope_passes_the_check(load_env: LoadEnvironment) -> None:
    """Each distinct conditional scope is one the assignment routes would have stored"""
    seen: set[str] = set()

    for assignment in load_env.database[CmdbAccessAssignment.COLLECTION].find({'scope': {'$ne': UNCONDITIONAL}}):
        key: str = repr((assignment['role_id'], assignment['scope']))

        if key in seen:
            continue

        seen.add(key)
        response = load_env.client.post(CHECK_URL, json={'role_id': assignment['role_id'],
                                                         'scope': assignment['scope']})

        assert response.status_code == HTTPStatus.OK, (assignment['scope'], response.get_json())


def test_the_administrator_reads_every_object(load_env: LoadEnvironment) -> None:
    """The administrators' role covers every Type"""
    response = load_env.client.get('/objects/', query_string={'limit': 1})

    json_of(response)
    assert int(response.headers[TOTAL_HEADER]) == load_env.tier.objects


@pytest.mark.parametrize('kind', [ProbeKind.FIELD, ProbeKind.WITHIN, ProbeKind.IN_NETWORK, ProbeKind.RELATED_TO,
                                  ProbeKind.USER_TOKEN, ProbeKind.MIXED])
def test_a_conditional_probe_user_reads_some_devices(load_env: LoadEnvironment, kind: ProbeKind) -> None:
    """More than none, fewer than the devices"""
    response = load_env.client.get('/objects/', query_string={'limit': 1},
                                   **load_env.as_user(load_env.dataset.probe_users[kind]))

    json_of(response)
    assert 0 < int(response.headers[TOTAL_HEADER]) < load_env.dataset.layout.devices.count
