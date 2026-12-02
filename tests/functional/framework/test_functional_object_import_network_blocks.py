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
Functional tests: an object import that overwrites a subnet keeps the network scope blocks of its devices current

A subnet under a supernet and a device with an interface row in the subnet, its stored block naming both networks.
The import clears every reference value, the subnet's supernet among them. Pinned over ``POST /import/object/``:
after the overwrite the device's block names the subnet only - an ``in_network`` condition on the supernet no longer
reaches it; an import that overwrites nothing touches no other block
"""
import json
from http import HTTPStatus
from io import BytesIO
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from tests.utils.ipam_doc_builders import make_field, make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

IMPORT_URL: str = '/import/object/'
SUBNET_TYPE_ID, DEVICE_TYPE_ID = 14301, 14302
SUPERNET_ID, SUBNET_ID, DEVICE_ID, NEW_ID = 14311, 14312, 14313, 14314
OBJECT_IDS: list[int] = [SUPERNET_ID, SUBNET_ID, DEVICE_ID, NEW_ID]
NAME_FIELD: str = 'dg-name'
SUPERNET_FIELD: str = 'dg-supernet-ref'
SCOPE_BLOCK_KEY: str = '_scope'


def _device() -> dict[str, Any]:
    """A device with one interface row in the subnet, its block naming the subnet and its supernet"""
    device: dict[str, Any] = make_object_doc(DEVICE_ID, DEVICE_TYPE_ID, [make_field(NAME_FIELD, 'device')])
    device['multi_data_sections'] = [{'section_id': 'dg-ipam-interface', 'highest_id': 1, 'values': [
        {'multi_data_id': 1, 'data': [{'name': 'dg-interface-subnet', 'value': SUBNET_ID, 'type': 'ref'},
                                      {'name': 'dg-interface-ip-address', 'value': '10.1.0.5', 'type': 'text'}]}]}]
    device[SCOPE_BLOCK_KEY] = {'locations': [], 'networks': [SUPERNET_ID, SUBNET_ID], 'ips': [], 'related': []}

    return device


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The subnet Type, the supernet, the subnet under it and the device; everything written removed afterwards"""
    types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    types.insert_many([
        make_type_doc(SUBNET_TYPE_ID, 'import-network-subnet', fields=[
            {'type': 'text', 'name': NAME_FIELD, 'label': 'Name'},
            {'type': 'ref', 'name': SUPERNET_FIELD, 'label': 'Supernet', 'ref_types': [SUBNET_TYPE_ID]}]),
        make_type_doc(DEVICE_TYPE_ID, 'import-network-device'),
    ])
    subnet: dict[str, Any] = make_object_doc(SUBNET_ID, SUBNET_TYPE_ID, [
        make_field(NAME_FIELD, 'subnet'), {'name': SUPERNET_FIELD, 'value': SUPERNET_ID, 'type': 'ref'}])
    objects.insert_many([
        make_object_doc(SUPERNET_ID, SUBNET_TYPE_ID, [make_field(NAME_FIELD, 'supernet')]), subnet, _device()])

    yield

    types.delete_many({'public_id': {'$in': [SUBNET_TYPE_ID, DEVICE_TYPE_ID]}})
    objects.delete_many({'public_id': {'$in': OBJECT_IDS}})
    database_manager.get_collection(CmdbMetaLog.COLLECTION, database_name).delete_many(
        {'object_id': {'$in': OBJECT_IDS}})


def _import(rest_api, public_id: int) -> dict[str, Any]:
    """Imports one subnet row (public_id, name) with overwrite on"""
    body: bytes = f'public_id,{NAME_FIELD}\n{public_id},renamed\n'.encode()
    config: dict[str, Any] = {'type_id': SUBNET_TYPE_ID, 'overwrite_public': True, 'mapping': [
        {'name': 'public_id', 'value': 0, 'type': 'property'}, {'name': NAME_FIELD, 'value': 1, 'type': 'field'}]}
    response = rest_api.post(IMPORT_URL, content_type='multipart/form-data', data={
        'file': (BytesIO(body), 'import.csv'), 'file_format': 'csv', 'parser_config': json.dumps({}),
        'importer_config': json.dumps(config)})

    assert response.status_code == HTTPStatus.OK
    return response.get_json()


def _networks(database_manager: MongoDatabaseManager, database_name: str, public_id: int) -> list[int]:
    """The networks the object's stored block names"""
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one({'public_id': public_id})

    return stored[SCOPE_BLOCK_KEY]['networks']


def test_an_overwritten_subnet_leaves_its_old_supernet_out_of_its_devices_blocks(
        rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
    """The overwrite cleared the supernet: the device's block names the subnet only"""
    report = _import(rest_api, SUBNET_ID)

    assert report['success_imports'] == 1
    assert _networks(database_manager, database_name, SUBNET_ID) == []
    assert _networks(database_manager, database_name, DEVICE_ID) == [SUBNET_ID]


def test_an_import_overwriting_nothing_touches_no_other_block(
        rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
    """A new object under a free id: the device keeps its stored block"""
    _import(rest_api, NEW_ID)

    assert _networks(database_manager, database_name, DEVICE_ID) == [SUPERNET_ID, SUBNET_ID]
