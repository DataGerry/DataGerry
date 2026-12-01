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
Functional tests: the cables of a user holding the Cable CI Type only through a conditional assignment (the cable name
equals ``Zeta patch``), the port Type in full

On the port-connection fixture: the Zeta cable is in scope, the alpha cable is not. Pinned over the real routes: the
unassigned-cable picker offers the Zeta cable and not the alpha one (counted alike); a connection carrying the alpha
cable answers its id and ``restricted``, one carrying the Zeta cable its values
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.special_type_model.cable_constants import CableField
from cmdb.models.type_model import CmdbType
from tests.functional.framework.test_functional_port_connection_route import (  # pylint: disable=unused-import
    CABLE_CI_ID,
    CABLE_NAME_SECOND,
    CABLE_TYPE_ID,
    OTHER_CABLE_CI_ID,
    PORT_TYPE_ID,
    ROUTE_URL,
    SERVER_PORT_ID,
    SPARE_PORT_ID,
    SWITCH_PORT_ID,
    UNASSIGNED_ROUTE,
    FRONT_PORT_ID,
    _created_id,
    _ipam_licensed,
    _payload,
    fixture_seeded,
)
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98800


@pytest.fixture(name='access')
def fixture_access(seeded: Any, database_manager: MongoDatabaseManager,
                   database_name: str) -> Iterator[ConditionalAccess]:
    """The conditional grant on the Cable CI Type; removed after"""
    del seeded
    database = database_manager.connector.client[database_name]
    # The condition compares the cable name, so the Cable CI Type declares it
    database[CmdbType.COLLECTION].update_one({'public_id': CABLE_TYPE_ID}, {'$push': {
        'fields': {'type': 'text', 'name': CableField.NAME.value, 'label': 'Cable name'},
        'render_meta.sections.0.fields': CableField.NAME.value}})
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (CABLE_TYPE_ID,), CableField.NAME.value, CABLE_NAME_SECOND, full_type_ids=(PORT_TYPE_ID,),
        operations=('view', 'create', 'edit', 'delete')))

    yield access

    remove_conditional_access(database, access)


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def test_the_picker_offers_the_cable_in_scope(rest_api, access: ConditionalAccess) -> None:
    """The Zeta cable, not the alpha one; rows and total alike"""
    body = rest_api.get(f'{ROUTE_URL}{UNASSIGNED_ROUTE}?limit=0', **_as(access)).get_json()
    offered: set[int] = {row['public_id'] for row in body['results']}

    assert CABLE_CI_ID in offered and OTHER_CABLE_CI_ID not in offered
    assert body['total'] == len(body['results'])


def test_a_connection_withholds_the_cable_out_of_scope(rest_api, access: ConditionalAccess) -> None:
    """Created by the administrator; read by the user"""
    out_of_scope = _created_id(rest_api.post(f'{ROUTE_URL}/', json=_payload(
        [SERVER_PORT_ID, SWITCH_PORT_ID], cable_ci_id=OTHER_CABLE_CI_ID)))
    in_scope = _created_id(rest_api.post(f'{ROUTE_URL}/', json=_payload(
        [FRONT_PORT_ID, SPARE_PORT_ID], cable_ci_id=CABLE_CI_ID)))

    withheld = rest_api.get(f'{ROUTE_URL}/{out_of_scope}', **_as(access)).get_json()['result']['cable']
    shown = rest_api.get(f'{ROUTE_URL}/{in_scope}', **_as(access)).get_json()['result']['cable']

    assert (withheld['restricted'], withheld['name']) == (True, None)
    assert shown['name'] == CABLE_NAME_SECOND and not shown.get('restricted')
