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
Integration tests: the Field Rules of the IPAM unassigns and of a placement, against a real MongoDB

The rules are stored documents, read by the real rule loader. Pinned:

* **the supernet detach** - a rule triggered by a SUBNET's supernet reference writes its value in the same statement
  that clears the reference (the version bumped once), and the edit handed over records the rule; the statement still
  re-asserts the supernet, so a SUBNET moved in between keeps its values; an invalid value refuses the whole batch
  before anything is written
* **the owner unassign** - a rule triggered by an interface row's subnet writes the owner's field with the unassign;
  an invalid value leaves the owner as it was
* **the placement write** - lands only on the version it was planned from: a concurrent edit keeps its values
"""
from typing import Any, Iterator

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager, TypesManager
from cmdb.models.access_model import CmdbFieldRule
from cmdb.models.object_model import (
    CmdbObject,
    CmdbObjectKey,
    CmdbObjectMdsKey,
    CmdbObjectMdsRowKey,
    extract_field_value,
)
from cmdb.models.type_model import CmdbType
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.special_type_model.ipam_constants import (
    SupernetField,
    SubnetField,
    InterfaceField,
    IpamSection,
    IpAddressFamily,
)
from cmdb.framework.object_edit import ObjectWrite
from cmdb.framework.ipam.supernet_membership import (
    clear_supernet_ref,
    plan_subnet_detaches,
    resolve_subnet_type,
    unassign_subnets_from_supernet,
)
from cmdb.framework.ipam.subnet_unassign import unassign_ips_from_subnet
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.placement_rules import (
    plan_placement_rules,
    write_placement_rules,
)
from tests.utils.ipam_doc_builders import make_field, make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

# The rules and the access engine are read through the ManagerProvider - they need the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

SUPERNET_TYPE_ID, SUBNET_TYPE_ID, CARRIER_TYPE_ID, PLACED_TYPE_ID = 9810, 9811, 9812, 9813
SUPERNET_A_ID, SUPERNET_B_ID, SUBNET_1_ID, SUBNET_2_ID, CARRIER_ID, PLACED_ID = 9820, 9821, 9822, 9823, 9824, 9825
SUBNET_RULE_ID, CARRIER_RULE_ID, PLACED_RULE_ID = 9830, 9831, 9832
TYPE_IDS: list[int] = [SUPERNET_TYPE_ID, SUBNET_TYPE_ID, CARRIER_TYPE_ID, PLACED_TYPE_ID]
OBJECT_IDS: list[int] = [SUPERNET_A_ID, SUPERNET_B_ID, SUBNET_1_ID, SUBNET_2_ID, CARRIER_ID, PLACED_ID]

NOTE_FIELD: str = 'note'
HOSTNAME_FIELD: str = 'dg-name'
LOCATION_FIELD: str = 'dg_location'
STORED_NOTE: str = 'as-stored'
DETACHED_NOTE: str = 'detached'
UNASSIGNED_HOSTNAME: str = 'unassigned'
PLACED_NOTE: str = 'placed'
REFUSING_PATTERN: str = '^[0-9]+$'
CARRIER_IP: str = '10.81.0.5'
START_VERSION: str = '1.0.0'
CONCURRENT_VERSION: str = '1.0.7'
EDITOR_ID: int = 88
NEW_PARENT: int = 4
# A SUBNET's reference and its note change - two of its five fields: the version rule's patch bump, once for both
DETACHED_VERSION: str = '1.0.1'
COMMENT: str = 'Moved in the location tree'


class _User:
    """A stand-in CmdbUser: the access engine reads `group_ids`, the edit stamp `public_id`"""

    def __init__(self) -> None:
        self.group_ids: list[int] = [1]
        self.public_id: int = EDITOR_ID


def _text(name: str) -> dict[str, Any]:
    """A text field definition"""
    return {'type': 'text', 'name': name, 'label': name}


def _section(name: str, fields: list[str], kind: str = 'section') -> dict[str, Any]:
    """A section definition"""
    return {'type': kind, 'name': name, 'label': name, 'fields': fields}


def _subnet_type() -> dict[str, Any]:
    """The SUBNET Type: its base fields and a note"""
    fields: list[dict[str, Any]] = [_text(SubnetField.NAME.value), _text(SubnetField.TYPE.value),
                                    _text(SubnetField.NETWORK_RANGE.value),
                                    {'type': 'ref', 'name': SubnetField.PARENT_SUPERNET.value, 'label': 'Supernet'},
                                    _text(NOTE_FIELD)]

    return make_type_doc(SUBNET_TYPE_ID, 'it-rules-subnet', SpecialType.SUBNET, fields)


def _carrier_type() -> dict[str, Any]:
    """An interface carrier: a hostname, and the interface rows in a multi-data section"""
    interface: list[str] = [InterfaceField.SUBNET.value, InterfaceField.IP.value, InterfaceField.TYPE.value]
    fields: list[dict[str, Any]] = [_text(HOSTNAME_FIELD),
                                    {'type': 'ref', 'name': InterfaceField.SUBNET.value, 'label': 'Subnet'},
                                    _text(InterfaceField.IP.value), _text(InterfaceField.TYPE.value)]

    return make_type_doc(CARRIER_TYPE_ID, 'it-rules-carrier', None, fields, [
        _section('information', [HOSTNAME_FIELD]),
        _section(IpamSection.INTERFACE.value, interface, 'multi-data-section'),
    ])


def _placed_type() -> dict[str, Any]:
    """A placeable Type: a note and its location field"""
    return make_type_doc(PLACED_TYPE_ID, 'it-rules-placed', None, [
        _text(NOTE_FIELD), {'type': 'location', 'name': LOCATION_FIELD, 'label': 'Location'}])


def _subnet(public_id: int, cidr: str) -> dict[str, Any]:
    """A SUBNET of SUPERNET_A"""
    return make_object_doc(public_id, SUBNET_TYPE_ID, [
        make_field(SubnetField.NAME, f'it-rules-sub-{public_id}'), make_field(SubnetField.TYPE, IpAddressFamily.IPV4),
        make_field(SubnetField.NETWORK_RANGE, cidr), make_field(SubnetField.PARENT_SUPERNET, SUPERNET_A_ID),
        make_field(NOTE_FIELD, STORED_NOTE)])


def _carrier() -> dict[str, Any]:
    """A carrier with one interface row in SUBNET_1"""
    return make_object_doc(CARRIER_ID, CARRIER_TYPE_ID, [make_field(HOSTNAME_FIELD, 'srv')], mds=[{
        CmdbObjectMdsKey.SECTION_ID: IpamSection.INTERFACE,
        CmdbObjectMdsKey.VALUES: [{CmdbObjectMdsRowKey.DATA: [
            make_field(InterfaceField.SUBNET, SUBNET_1_ID), make_field(InterfaceField.IP, CARRIER_IP),
            make_field(InterfaceField.TYPE, IpAddressFamily.IPV4)]}],
    }])


def _rule(public_id: int, type_id: int, trigger: str, target: str, value: str) -> dict[str, Any]:
    """An active stored rule"""
    return {'public_id': public_id, 'name': f'it-rule-{public_id}', 'description': '', 'active': True,
            'types': [type_id], 'when': {'changed': [trigger]}, 'unless': None, 'set': {target: value}}


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Types, the objects and one rule per write; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbFieldRule.COLLECTION].count_documents({}) == 0, 'a Field Rule left by another test'

    database[CmdbType.COLLECTION].insert_many([
        make_type_doc(SUPERNET_TYPE_ID, 'it-rules-supernet', SpecialType.SUPERNET), _subnet_type(), _carrier_type(),
        _placed_type()])
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(SUPERNET_A_ID, SUPERNET_TYPE_ID, [make_field(SupernetField.NETWORK_RANGE, '10.64.0.0/10')]),
        make_object_doc(SUPERNET_B_ID, SUPERNET_TYPE_ID, [make_field(SupernetField.NETWORK_RANGE, '172.20.0.0/14')]),
        _subnet(SUBNET_1_ID, '10.81.0.0/16'), _subnet(SUBNET_2_ID, '10.82.0.0/16'), _carrier(),
        make_object_doc(PLACED_ID, PLACED_TYPE_ID, [{**make_field(NOTE_FIELD, STORED_NOTE), 'type': 'text'},
                                                    {**make_field(LOCATION_FIELD, None), 'type': 'location'}])])
    database[CmdbFieldRule.COLLECTION].insert_many([
        _rule(SUBNET_RULE_ID, SUBNET_TYPE_ID, SubnetField.PARENT_SUPERNET.value, NOTE_FIELD, DETACHED_NOTE),
        _rule(CARRIER_RULE_ID, CARRIER_TYPE_ID, InterfaceField.SUBNET.value, HOSTNAME_FIELD, UNASSIGNED_HOSTNAME),
        _rule(PLACED_RULE_ID, PLACED_TYPE_ID, LOCATION_FIELD, NOTE_FIELD, PLACED_NOTE)])

    yield database

    database[CmdbFieldRule.COLLECTION].delete_many({})
    database[CmdbType.COLLECTION].delete_many({CmdbObjectKey.PUBLIC_ID: {'$in': TYPE_IDS}})
    database[CmdbObject.COLLECTION].delete_many({CmdbObjectKey.PUBLIC_ID: {'$in': OBJECT_IDS}})


@pytest.fixture(name='objects_manager')
def fixture_objects_manager(database_manager: MongoDatabaseManager) -> ObjectsManager:
    """An ObjectsManager on the test database"""
    return ObjectsManager(database_manager)


@pytest.fixture(name='types_manager')
def fixture_types_manager(database_manager: MongoDatabaseManager) -> TypesManager:
    """A TypesManager on the test database"""
    return TypesManager(database_manager)


def _stored(database: Any, public_id: int) -> dict[str, Any]:
    """The object as stored now"""
    return database[CmdbObject.COLLECTION].find_one({CmdbObjectKey.PUBLIC_ID: public_id})


def _refuse(database: Any, type_id: int, name: str) -> None:
    """A field's pattern refuses the rule's value"""
    database[CmdbType.COLLECTION].update_one({CmdbObjectKey.PUBLIC_ID: type_id, 'fields.name': name},
                                             {'$set': {'fields.$.regex': REFUSING_PATTERN}})


class TestTheSupernetDetach:
    """unassign_subnets_from_supernet"""

    def test_the_rule_value_is_written_with_the_detach_and_recorded(self, database: Any,
                                                                    objects_manager: ObjectsManager,
                                                                    types_manager: TypesManager) -> None:
        """Reference cleared and note set in one write; one version bump; the hand-over names the rule"""
        received: list[ObjectWrite] = []

        unassign_subnets_from_supernet(objects_manager, types_manager, SUPERNET_A_ID, [SUBNET_1_ID, SUBNET_2_ID],
                                       request_user=_User(), on_write=received.append)

        for subnet_id in (SUBNET_1_ID, SUBNET_2_ID):
            stored = _stored(database, subnet_id)
            assert extract_field_value(stored, SubnetField.PARENT_SUPERNET) is None
            assert extract_field_value(stored, NOTE_FIELD) == DETACHED_NOTE
            assert (stored[CmdbObjectKey.VERSION], stored[CmdbObjectKey.EDITOR_ID]) == (DETACHED_VERSION, EDITOR_ID)
        assert sorted(write.after.get_public_id() for write in received) == [SUBNET_1_ID, SUBNET_2_ID]
        assert all([change['rule_id'] for change in write.rule_changes] == [SUBNET_RULE_ID] for write in received)

    def test_a_subnet_moved_in_between_keeps_its_values(self, database: Any, objects_manager: ObjectsManager,
                                                        types_manager: TypesManager) -> None:
        """The rule-written statement re-asserts the supernet too: the moved SUBNET is not written"""
        user = _User()
        plans = plan_subnet_detaches([_stored(database, SUBNET_1_ID), _stored(database, SUBNET_2_ID)],
                                     SUPERNET_A_ID, user, resolve_subnet_type(types_manager, user))
        database[CmdbObject.COLLECTION].update_one(
            {CmdbObjectKey.PUBLIC_ID: SUBNET_2_ID, 'fields.name': SubnetField.PARENT_SUPERNET.value},
            {'$set': {'fields.$.value': SUPERNET_B_ID}})

        assert clear_supernet_ref(objects_manager, plans, SUPERNET_A_ID, user) == 1

        moved = _stored(database, SUBNET_2_ID)
        assert extract_field_value(moved, SubnetField.PARENT_SUPERNET) == SUPERNET_B_ID
        assert (extract_field_value(moved, NOTE_FIELD), moved[CmdbObjectKey.VERSION]) == (STORED_NOTE, START_VERSION)
        assert extract_field_value(_stored(database, SUBNET_1_ID), NOTE_FIELD) == DETACHED_NOTE

    def test_an_invalid_rule_value_detaches_nothing(self, database: Any, objects_manager: ObjectsManager,
                                                    types_manager: TypesManager) -> None:
        """A 400 before the write: both SUBNETs keep their supernet"""
        _refuse(database, SUBNET_TYPE_ID, NOTE_FIELD)

        with pytest.raises(HTTPException) as refused:
            unassign_subnets_from_supernet(objects_manager, types_manager, SUPERNET_A_ID, [SUBNET_1_ID, SUBNET_2_ID],
                                           request_user=_User())

        assert refused.value.code == 400
        for subnet_id in (SUBNET_1_ID, SUBNET_2_ID):
            stored = _stored(database, subnet_id)
            assert extract_field_value(stored, SubnetField.PARENT_SUPERNET) == SUPERNET_A_ID
            assert stored[CmdbObjectKey.VERSION] == START_VERSION


class TestTheOwnerUnassign:
    """unassign_ips_from_subnet"""

    def test_the_rule_value_is_written_with_the_unassign(self, database: Any, objects_manager: ObjectsManager,
                                                         types_manager: TypesManager) -> None:
        """The row's subnet cleared; the hostname the rule's; the hand-over names the rule"""
        received: list[ObjectWrite] = []

        unassign_ips_from_subnet(objects_manager, types_manager, SUBNET_1_ID, [CARRIER_IP], _User(),
                                 on_write=received.append)

        stored = _stored(database, CARRIER_ID)
        row = stored[CmdbObjectKey.MULTI_DATA_SECTIONS][0][CmdbObjectMdsKey.VALUES][0]
        assert extract_field_value({CmdbObjectKey.FIELDS: row[CmdbObjectMdsRowKey.DATA]}, InterfaceField.SUBNET) is None
        assert extract_field_value(stored, HOSTNAME_FIELD) == UNASSIGNED_HOSTNAME
        assert [[change['rule_id'] for change in write.rule_changes] for write in received] == [[CARRIER_RULE_ID]]
        assert received[0].before.get_value(HOSTNAME_FIELD) == 'srv'

    def test_an_invalid_rule_value_leaves_the_owner(self, database: Any, objects_manager: ObjectsManager,
                                                    types_manager: TypesManager) -> None:
        """A 400; the row still in the subnet, the owner's version as it was"""
        _refuse(database, CARRIER_TYPE_ID, HOSTNAME_FIELD)

        with pytest.raises(HTTPException) as refused:
            unassign_ips_from_subnet(objects_manager, types_manager, SUBNET_1_ID, [CARRIER_IP], _User())

        assert refused.value.code == 400
        stored = _stored(database, CARRIER_ID)
        row = stored[CmdbObjectKey.MULTI_DATA_SECTIONS][0][CmdbObjectMdsKey.VALUES][0]
        assert extract_field_value({CmdbObjectKey.FIELDS: row[CmdbObjectMdsRowKey.DATA]},
                                   InterfaceField.SUBNET) == SUBNET_1_ID
        assert stored[CmdbObjectKey.VERSION] == START_VERSION


class TestThePlacementWrite:
    """plan_placement_rules + write_placement_rules"""

    def test_the_planned_values_land_on_the_planned_version(self, database: Any, objects_manager: ObjectsManager,
                                                            types_manager: TypesManager) -> None:
        """The stored fields become the plan's"""
        user, placed_type = _User(), types_manager.get_type_instance(PLACED_TYPE_ID)
        plan = plan_placement_rules(user, _stored(database, PLACED_ID), placed_type, NEW_PARENT)

        assert write_placement_rules(objects_manager, user, PLACED_ID, plan, placed_type, COMMENT) is True

        stored = _stored(database, PLACED_ID)
        assert (extract_field_value(stored, NOTE_FIELD), extract_field_value(stored, LOCATION_FIELD)) == (
            PLACED_NOTE, NEW_PARENT)
        assert stored[CmdbObjectKey.VERSION] == plan.version

    def test_a_concurrent_edit_keeps_its_values(self, database: Any, objects_manager: ObjectsManager,
                                                types_manager: TypesManager) -> None:
        """Edited after the plan: the write misses, the edit's note and version stay"""
        user, placed_type = _User(), types_manager.get_type_instance(PLACED_TYPE_ID)
        plan = plan_placement_rules(user, _stored(database, PLACED_ID), placed_type, NEW_PARENT)
        database[CmdbObject.COLLECTION].update_one(
            {CmdbObjectKey.PUBLIC_ID: PLACED_ID, 'fields.name': NOTE_FIELD},
            {'$set': {'fields.$.value': 'edited-meanwhile', CmdbObjectKey.VERSION.value: CONCURRENT_VERSION}})

        assert write_placement_rules(objects_manager, user, PLACED_ID, plan, placed_type, COMMENT) is False

        stored = _stored(database, PLACED_ID)
        assert (extract_field_value(stored, NOTE_FIELD), stored[CmdbObjectKey.VERSION]) == (
            'edited-meanwhile', CONCURRENT_VERSION)
