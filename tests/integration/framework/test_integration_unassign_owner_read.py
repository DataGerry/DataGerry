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
Integration tests: the IP unassign reads only the owners of the requested IPs

Against real documents: three owners carry interface rows in one subnet; unassigning one IP reads its owner alone. An
owner holding the subnet in one row and the IP in another row (of another subnet) is not read - both must sit in the
same row
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.models.object_model import CmdbObject, CmdbObjectMdsKey, CmdbObjectMdsRowKey
from cmdb.models.special_type_model.ipam_constants import InterfaceField, IpamSection
from cmdb.framework.ipam.subnet_unassign import load_interface_owners
# -------------------------------------------------------------------------------------------------------------------- #

SUBNET_ID: int = 49701
OTHER_SUBNET_ID: int = 49702
OWNER_A, OWNER_B, OWNER_SPLIT = 49711, 49712, 49713
OWNER_IDS: list[int] = [OWNER_A, OWNER_B, OWNER_SPLIT]
IP_A, IP_B = '10.97.0.1', '10.97.0.2'


def _row(subnet_id: int, ip: str) -> dict[str, Any]:
    """One interface row"""
    return {CmdbObjectMdsRowKey.DATA.value: [
        {'name': InterfaceField.SUBNET.value, 'value': subnet_id},
        {'name': InterfaceField.IP.value, 'value': ip},
    ]}


def _owner(public_id: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """An owner with one interface section"""
    return {'public_id': public_id, 'type_id': 49700, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [], 'multi_data_sections': [{CmdbObjectMdsKey.SECTION_ID.value: IpamSection.INTERFACE.value,
                                                   CmdbObjectMdsKey.VALUES.value: rows}]}


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """Owner A holds IP A, owner B IP B, the split owner IP A of another subnet beside an IP B row of this one"""
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    objects.delete_many({'public_id': {'$in': OWNER_IDS}})
    objects.insert_many([
        _owner(OWNER_A, [_row(SUBNET_ID, IP_A)]),
        _owner(OWNER_B, [_row(SUBNET_ID, IP_B)]),
        _owner(OWNER_SPLIT, [_row(OTHER_SUBNET_ID, IP_A), _row(SUBNET_ID, IP_B)]),
    ])

    yield

    objects.delete_many({'public_id': {'$in': OWNER_IDS}})


@pytest.fixture(name='objects_manager')
def fixture_objects_manager(database_manager: MongoDatabaseManager) -> ObjectsManager:
    """A real ObjectsManager on the test database"""
    return ObjectsManager(database_manager)


def _ids(owners: list[dict[str, Any]]) -> set[int]:
    """The owners' public_ids"""
    return {owner['public_id'] for owner in owners}


def test_one_ip_reads_its_owner_alone(objects_manager: ObjectsManager) -> None:
    """Not the other owners of the subnet, not the owner holding the IP in another subnet's row"""
    assert _ids(load_interface_owners(objects_manager, SUBNET_ID, [IP_A])) == {OWNER_A}


def test_two_ips_read_both_their_owners(objects_manager: ObjectsManager) -> None:
    """IP B is held in this subnet by owner B and the split owner"""
    assert _ids(load_interface_owners(objects_manager, SUBNET_ID, [IP_A, IP_B])) == {OWNER_A, OWNER_B, OWNER_SPLIT}


def test_the_owners_are_read_whole(objects_manager: ObjectsManager) -> None:
    """Each owner is rewritten and diffed, so the read is the stored document"""
    owner: dict[str, Any] = load_interface_owners(objects_manager, SUBNET_ID, [IP_A])[0]

    assert owner['multi_data_sections'][0][CmdbObjectMdsKey.VALUES.value] == [_row(SUBNET_ID, IP_A)]
