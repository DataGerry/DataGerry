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
Functional tests: the reads of a bulk PATCH of placed devices, counted at the driver

Ten devices, each placed in the location tree, with an interface row in a subnet and an owner (a person). A bulk
PATCH changing one text field reads, per collection, what is pinned here - per request where the read is per request
by nature, per object where it is the object's own: an unchanged placement and unchanged interface rows are not
judged again, the scope blocks of the selection are refreshed once, the edit logs' renders share the persons they
resolve. A step reading again per object raises a count
"""
from collections import Counter
from http import HTTPStatus
from typing import Any, Iterator

import pymongo.collection
import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.framework.person_types.default_person_types import build_default_person_type
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.special_type_model.ipam_constants import InterfaceField, IpAddressFamily, IpamSection, SubnetField
from cmdb.models.special_type_model.person_type_constants import PersonField
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.type_model import CmdbType, TypeSchemaKey
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc

SUBNET_TYPE_ID, DEVICE_TYPE_ID, SITE_TYPE_ID, PERSON_TYPE_ID = 96431, 96432, 96433, 96434
SUBNET_ID, SITE_ID = 96435, 96436
SITE_NODE: int = 96437
FIRST_PERSON_ID: int = 96440
PERSON_COUNT: int = 3
FIRST_DEVICE_ID: int = 96450
DEVICE_COUNT: int = 10
FIRST_DEVICE_NODE: int = 96470
ROOT_NODE: int = 1
TYPE_IDS: list[int] = [SUBNET_TYPE_ID, DEVICE_TYPE_ID, SITE_TYPE_ID, PERSON_TYPE_ID]
DEVICE_IDS: list[int] = list(range(FIRST_DEVICE_ID, FIRST_DEVICE_ID + DEVICE_COUNT))
OBJECT_IDS: list[int] = [SUBNET_ID, SITE_ID, *range(FIRST_PERSON_ID, FIRST_PERSON_ID + PERSON_COUNT), *DEVICE_IDS]
COUNTED_READS: tuple[str, ...] = ('find', 'aggregate', 'distinct', 'count_documents')

# The scope blocks of the selection: one distinct of the objects naming it, the objects read back, the supernets
SCOPE_OBJECT_READS: int = 3
# The edit logs' renders resolve each owner once for the request, and its Type with it
PERSON_READS: int = PERSON_COUNT
# The reads of one bulk PATCH of the ten devices on the collections pinned here - one object read per target,
# every other read once per request (31 in all)
EXPECTED_READS: dict[str, int] = {
    'framework.objects': DEVICE_COUNT + PERSON_READS + SCOPE_OBJECT_READS,
    'framework.types': 1 + PERSON_READS,
    'framework.locations': 1,
    'framework.objectRelations': 1,
}


def _field(name: str, value: Any, kind: str) -> dict[str, Any]:
    """A stored field entry"""
    return {'name': name, 'value': value, 'type': kind}


def _device(index: int) -> dict[str, Any]:
    """A placed device with an interface row and an owner"""
    return make_object_doc(FIRST_DEVICE_ID + index, DEVICE_TYPE_ID, [
        _field('name', f'dev-{index}', 'text'), _field('note', 'seed', 'text'),
        _field('loc', SITE_NODE, 'location'), _field('owner', FIRST_PERSON_ID + index % PERSON_COUNT, 'person'),
    ], mds=[{'section_id': IpamSection.INTERFACE.value, 'highest_id': 1, 'values': [{'multi_data_id': 1, 'data': [
        _field(InterfaceField.TYPE.value, IpAddressFamily.IPV4.value, 'select'),
        _field(InterfaceField.SUBNET.value, SUBNET_ID, 'ref'),
        _field(InterfaceField.IP.value, f'10.93.0.{index + 1}', 'text')]}]}])


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The subnet, the site, the persons, the devices and their nodes; removed after with their logs"""
    database = database_manager.connector.client[database_name]
    device_fields: list[dict[str, Any]] = [
        {'type': 'text', 'name': 'name', 'label': 'Name'}, {'type': 'text', 'name': 'note', 'label': 'Note'},
        {'type': 'location', 'name': 'loc', 'label': 'Location'},
        {'type': 'person', 'name': 'owner', 'label': 'Owner', 'selectable': ['PERSON'], 'multiple': False},
        {'type': 'select', 'name': InterfaceField.TYPE.value, 'label': 'Type',
         'options': [{'name': IpAddressFamily.IPV4.value, 'label': 'IPv4'}]},
        {'type': 'ref', 'name': InterfaceField.SUBNET.value, 'label': 'Subnet', 'ref_types': [SUBNET_TYPE_ID]},
        {'type': 'text', 'name': InterfaceField.IP.value, 'label': 'IP'}]
    device_type: dict[str, Any] = make_type_doc(DEVICE_TYPE_ID, 'bulk-reads-device', fields=device_fields, sections=[
        {'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['name', 'note', 'loc', 'owner']},
        {'type': 'multi-data-section', 'name': IpamSection.INTERFACE.value, 'label': 'Interfaces',
         'fields': [InterfaceField.TYPE.value, InterfaceField.SUBNET.value, InterfaceField.IP.value]}])
    site_type: dict[str, Any] = make_type_doc(SITE_TYPE_ID, 'bulk-reads-site', fields=[
        {'type': 'text', 'name': 'name', 'label': 'Name'}, {'type': 'location', 'name': 'loc', 'label': 'Location'}])
    site_type[TypeSchemaKey.SELECTABLE_AS_PARENT.value] = True
    person_type: dict[str, Any] = build_default_person_type(SpecialType.PERSON, 'bulk-reads-person', PERSON_TYPE_ID)
    person_type[TypeSchemaKey.SYSTEM_TYPE.value] = False
    database[CmdbType.COLLECTION].insert_many([
        make_type_doc(SUBNET_TYPE_ID, 'bulk-reads-subnet', SpecialType.SUBNET), device_type, site_type, person_type])
    persons: list[dict[str, Any]] = [
        {**make_object_doc(FIRST_PERSON_ID + index, PERSON_TYPE_ID,
                           [_field(PersonField.DISPLAY_NAME.value, f'person-{index}', 'text')]),
         'special_type': SpecialType.PERSON.value} for index in range(PERSON_COUNT)]
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(SUBNET_ID, SUBNET_TYPE_ID, [_field(SubnetField.NAME.value, 'bulk-reads', 'text'),
                                                    _field(SubnetField.TYPE.value, 'ipv4', 'select'),
                                                    _field(SubnetField.NETWORK_RANGE.value, '10.93.0.0/16', 'text')]),
        make_object_doc(SITE_ID, SITE_TYPE_ID, [_field('name', 'site', 'text'), _field('loc', ROOT_NODE, 'location')]),
        *persons, *[_device(index) for index in range(DEVICE_COUNT)]])
    database[CmdbLocation.COLLECTION].insert_many([
        {'public_id': SITE_NODE, 'name': 'site', 'parent': ROOT_NODE, 'object_id': SITE_ID, 'type_id': SITE_TYPE_ID},
        *[{'public_id': FIRST_DEVICE_NODE + index, 'name': f'dev-{index}', 'parent': SITE_NODE,
           'object_id': FIRST_DEVICE_ID + index, 'type_id': DEVICE_TYPE_ID} for index in range(DEVICE_COUNT)]])

    yield

    database[CmdbLocation.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})


@pytest.fixture(name='reads')
def fixture_reads(monkeypatch: pytest.MonkeyPatch) -> Counter:
    """Counts every read the driver runs, by collection"""
    counter: Counter = Counter()

    for operation in COUNTED_READS:
        original = getattr(pymongo.collection.Collection, operation)

        def _counting(collection: Any, *args: Any, _original: Any = original, **kwargs: Any) -> Any:
            counter[collection.name] += 1
            return _original(collection, *args, **kwargs)

        monkeypatch.setattr(pymongo.collection.Collection, operation, _counting)

    return counter


def test_the_reads_of_a_bulk_patch(rest_api: Any, reads: Counter, database_manager: MongoDatabaseManager,
                                   database_name: str) -> None:
    """One text field changed on ten placed devices"""
    response = rest_api.patch('/objects/', json={'fields': [{'name': 'note', 'value': 'changed'}]},
                              query_string={'objectIDs': DEVICE_IDS})

    assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
    assert {collection: count for collection, count in reads.items() if collection.startswith('framework.')
            and collection != 'framework.webhooks'} == EXPECTED_READS
    assert database_manager.get_collection(CmdbObject.COLLECTION, database_name).count_documents(
        {'public_id': {'$in': DEVICE_IDS}, 'fields': {'$elemMatch': {'name': 'note', 'value': 'changed'}}}) == \
        DEVICE_COUNT



def test_a_changed_placement_is_judged_and_mirrored(rest_api: Any, database_manager: MongoDatabaseManager,
                                                    database_name: str) -> None:
    """Only an unchanged placement is passed over: a move to the root re-parents every node, and every scope block
    follows"""
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    ObjectScopeBlocks(ObjectsManager(database_manager, database_name)).refresh(DEVICE_IDS)
    assert objects.count_documents({'public_id': {'$in': DEVICE_IDS}, '_scope.locations': SITE_ID}) == DEVICE_COUNT

    response = rest_api.patch('/objects/', json={'fields': [{'name': 'loc', 'value': ROOT_NODE}]},
                              query_string={'objectIDs': DEVICE_IDS})

    assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
    assert {node['parent'] for node in database_manager.get_collection(CmdbLocation.COLLECTION, database_name).find(
        {'object_id': {'$in': DEVICE_IDS}})} == {ROOT_NODE}
    # The selection's blocks, refreshed once after the writes, name the site no more
    assert objects.count_documents({'public_id': {'$in': DEVICE_IDS}, '_scope.locations': SITE_ID}) == 0


def test_the_answer_and_the_logs_show_the_written_state(rest_api: Any, database_manager: MongoDatabaseManager,
                                                        database_name: str) -> None:
    """Without the re-read, the edit log still records the change of every target"""
    rest_api.patch('/objects/', json={'fields': [{'name': 'note', 'value': 'logged'}]},
                   query_string={'objectIDs': DEVICE_IDS})
    logs = list(database_manager.get_collection(CmdbMetaLog.COLLECTION, database_name).find(
        {'object_id': {'$in': DEVICE_IDS}}))

    assert len(logs) == DEVICE_COUNT
    assert all(any(change.get('name') == 'note' for change in log['changes'].get('new', [])) for log in logs)
