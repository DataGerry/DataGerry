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
Integration tests: a webhook event about an object whose Type is gone is judged by the access rules stored in MongoDB

A role on every Type restricts every Type - a gone one too. Pinned: the owner holding it receives the event; an owner
whose group holds nothing receives nothing (before, a missing Type document let every owner through); an event about
no object is still delivered
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.webhook_routes.webhook_delivery_scope import owner_may_receive
# -------------------------------------------------------------------------------------------------------------------- #

# The engine reaches the database through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

HOLDER_GROUP_ID: int = 93301
OTHER_GROUP_ID: int = 93302
ROLE_ID: int = 93311
GONE_TYPE_ID: int = 93321
STATE: dict[str, Any] = {'public_id': 93331, 'type_id': GONE_TYPE_ID, 'fields': []}


def _owner(group_id: int) -> CmdbUser:
    """An active owner of one group"""
    return CmdbUser(public_id=group_id + 100, user_name=f'hook-owner-{group_id}', active=True, group_ids=[group_id])


@pytest.fixture(autouse=True)
def _role_on_every_type(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """View on every Type for one group; removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': 'hook-every-type', 'description': '', 'types': '*', 'operations': ['view'],
        'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'group_id': HOLDER_GROUP_ID, 'role_id': ROLE_ID, 'scope': '*', 'description': ''})

    yield

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({})


def test_an_owner_holding_nothing_receives_nothing_about_a_gone_type() -> None:
    """No Type document to gate on - the state is still judged, and refused"""
    assert owner_may_receive(_owner(OTHER_GROUP_ID), None, (STATE,)) is False


def test_the_owner_holding_every_type_receives_it() -> None:
    """Its role covers the gone Type too"""
    assert owner_may_receive(_owner(HOLDER_GROUP_ID), None, (STATE,)) is True


def test_an_event_about_no_object_is_delivered() -> None:
    """Nothing to judge"""
    assert owner_may_receive(_owner(OTHER_GROUP_ID), None) is True
