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
Integration tests: the location names an export or a document prints are only those of nodes the reader may see

Against real location nodes and real access rules: a reader granted view on one Type only, a node of the Type no role
names, a readable node below it and one beside it. The hidden node and the node below it give no name; the one beside it does; an internal caller (no user)
gets every name
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import LocationsManager
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.framework.location_names import readable_location_names
from tests.utils.ipam_doc_builders import make_type_doc
from cmdb.models.access_model import ScopeOperation
from tests.utils.type_access_seed import remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

ROOT: int = 1
OPEN_TYPE, HIDDEN_TYPE = 49801, 49802
NODE_BESIDE, NODE_HIDDEN, NODE_BELOW = 49811, 49812, 49813
NODE_IDS: list[int] = [NODE_BESIDE, NODE_HIDDEN, NODE_BELOW]
NAMES: dict[int, str] = {NODE_BESIDE: 'beside', NODE_HIDDEN: 'hidden', NODE_BELOW: 'below'}
ADMIN: CmdbUser = CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[1])
READER_GROUP_ID: int = 49831
READER: CmdbUser = CmdbUser(public_id=49832, user_name='loc-names-reader', active=True, group_ids=[READER_GROUP_ID])


def _node(public_id: int, parent: int, object_id: int, type_id: int) -> dict[str, Any]:
    """A stored location node"""
    return {'public_id': public_id, 'name': NAMES[public_id], 'parent': parent, 'object_id': object_id,
            'type_id': type_id, 'type_label': 'T', 'type_icon': 'fas fa-cube', 'type_selectable': True}


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The two Types and three nodes: beside (open), hidden (no role names its Type), below (open, under the hidden
    one)"""
    types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
    nodes = database_manager.get_collection(CmdbLocation.COLLECTION, database_name)
    types.delete_many({'public_id': {'$in': [OPEN_TYPE, HIDDEN_TYPE]}})
    nodes.delete_many({'public_id': {'$in': NODE_IDS}})
    types.insert_many([make_type_doc(OPEN_TYPE, 'loc-names-open', None),
                       make_type_doc(HIDDEN_TYPE, 'loc-names-hidden', None)])
    nodes.insert_many([
        _node(NODE_BESIDE, ROOT, 49821, OPEN_TYPE),
        _node(NODE_HIDDEN, ROOT, 49822, HIDDEN_TYPE),
        _node(NODE_BELOW, NODE_HIDDEN, 49823, OPEN_TYPE),
    ])

    yield

    nodes.delete_many({'public_id': {'$in': NODE_IDS}})
    types.delete_many({'public_id': {'$in': [OPEN_TYPE, HIDDEN_TYPE]}})


@pytest.fixture(name='granted')
def fixture_granted(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """Grants the reader's group view on the open Type alone"""
    database = database_manager.connector.client.get_database(database_name)
    seeded = seed_type_access(database, READER_GROUP_ID, [OPEN_TYPE], [ScopeOperation.VIEW])

    yield

    remove_type_access(database, seeded)


@pytest.fixture(name='locations_manager')
def fixture_locations_manager(database_manager: MongoDatabaseManager) -> LocationsManager:
    """A real LocationsManager on the test database"""
    return LocationsManager(database_manager)


@pytest.mark.usefixtures('granted')
def test_a_hidden_node_and_the_node_below_it_give_no_name(locations_manager: LocationsManager) -> None:
    """Only the node beside the hidden one is named"""
    assert readable_location_names(locations_manager, NODE_IDS, READER) == {NODE_BESIDE: 'beside'}


@pytest.mark.usefixtures('granted')
def test_an_administrator_gets_every_name(locations_manager: LocationsManager) -> None:
    """The control: nothing hidden from the administrators, all three named"""
    assert readable_location_names(locations_manager, NODE_IDS, ADMIN) == NAMES


@pytest.mark.usefixtures('granted')
def test_an_internal_caller_gets_every_name(locations_manager: LocationsManager) -> None:
    """No user - no judgement"""
    assert readable_location_names(locations_manager, NODE_IDS, None) == NAMES


def test_the_chains_are_read_in_one_go(locations_manager: LocationsManager) -> None:
    """Each node first, then its ancestors up to the root, in any order"""
    chains = locations_manager.get_location_chains(NODE_IDS)

    assert chains[NODE_BELOW][0]['public_id'] == NODE_BELOW
    assert {node['public_id'] for node in chains[NODE_BELOW][1:]} == {NODE_HIDDEN, ROOT}
    assert [node['public_id'] for node in chains[NODE_BESIDE]] == [NODE_BESIDE, ROOT]
    assert set(chains[NODE_BELOW][1]) == {'public_id', 'object_id', 'type_id'}
