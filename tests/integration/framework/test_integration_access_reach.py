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
Integration tests: ``access_engine.access_reach`` on a conditional grant stored in MongoDB

Stored: servers granted where the site is fulda, switches granted in full, routers granted to another group only; two
servers (fulda, kassel), one switch, one router. Pinned: the reach by Type, the unreached list, the admitted servers
read from the stored objects, the visible objects of a batch of records - and the administrator reaching everything
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine import (
    ScopeOperation,
    admitted_object_ids,
    object_reach,
    unreachable_type_ids,
    RecordReadScope,
)
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

BASE_ID: int = 98100
SERVER, SWITCH, ROUTER = 98111, 98112, 98113
FULDA_SERVER, KASSEL_SERVER, SWITCH_OBJECT, ROUTER_OBJECT = 98121, 98122, 98123, 98124
SITE: str = 'site'
VIEW: ScopeOperation = ScopeOperation.VIEW
ADMIN: CmdbUser = CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[1])


def _site_object(public_id: int, type_id: int, site: str) -> dict[str, Any]:
    """An object with a site"""
    return make_object_doc(public_id, type_id, [{'name': SITE, 'value': site, 'type': 'text'}])


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': SITE, 'label': 'Site'}]
    database[CmdbType.COLLECTION].insert_many([make_type_doc(type_id, f'reach-{type_id}', None, fields)
                                               for type_id in (SERVER, SWITCH, ROUTER)])
    database[CmdbObject.COLLECTION].insert_many([
        _site_object(FULDA_SERVER, SERVER, 'fulda'), _site_object(KASSEL_SERVER, SERVER, 'kassel'),
        _site_object(SWITCH_OBJECT, SWITCH, 'kassel'), _site_object(ROUTER_OBJECT, ROUTER, 'fulda')])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER,), SITE, 'fulda', full_type_ids=(SWITCH,), hidden_type_ids=(ROUTER,)))

    yield access

    remove_conditional_access(database, access)
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': [SERVER, SWITCH, ROUTER]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER, SWITCH, ROUTER]}})


RECORDS: list[tuple[int, int]] = [(SERVER, FULDA_SERVER), (SERVER, KASSEL_SERVER), (SWITCH, SWITCH_OBJECT),
                                  (ROUTER, ROUTER_OBJECT)]


def test_the_reach_by_type(access: ConditionalAccess) -> None:
    """Switches in full, servers judged, routers hidden"""
    reach = object_reach(access.user, VIEW)

    assert (reach.admits_type(SWITCH), reach.judges_objects(SERVER), reach.hides_type(ROUTER)) == (True, True, True)


def test_only_the_routers_are_unreached(access: ConditionalAccess) -> None:
    """The conditionally held servers are not on the list"""
    assert ROUTER in unreachable_type_ids(access.user, VIEW)
    assert SERVER not in unreachable_type_ids(access.user, VIEW)


def test_the_fulda_server_is_admitted(access: ConditionalAccess) -> None:
    """Judged on the stored object"""
    assert admitted_object_ids(access.user, VIEW, [FULDA_SERVER, KASSEL_SERVER]) == {FULDA_SERVER}


def _by_object(records: list[tuple[int, int]]) -> dict[int, int]:
    """The records' Type ids by object"""
    return {object_id: type_id for type_id, object_id in records}


def test_a_batch_of_records(access: ConditionalAccess) -> None:
    """The fulda server and the switch"""
    assert RecordReadScope(access.user).hidden_ids(_by_object(RECORDS)) == {KASSEL_SERVER, ROUTER_OBJECT}


@pytest.mark.usefixtures('access')
def test_the_administrator_reaches_everything() -> None:
    """Granted every Type unconditionally"""
    assert RecordReadScope(ADMIN).hidden_ids(_by_object(RECORDS)) == frozenset()
