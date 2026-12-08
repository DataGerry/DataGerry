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
Unit tests of the load generator: the layout of every tier, the shapes of the documents, the access configuration's
totals, and that a seed reproduces the same data
"""
from random import Random
from typing import Any

import pytest

from cmdb.models.object_model import CmdbObject
from cmdb.models.special_type_model.ipam_constants import InterfaceField, SubnetField
from cmdb.models.type_model import CmdbType

from tests.load.load_constants import TIERS, LoadTier, LoadTierName
from tests.load.load_generator import (
    CONDITIONAL_ASSIGNMENTS,
    DEVICE_TYPE_IDS,
    FIRST_LOAD_GROUP_ID,
    INTERFACE_SECTION,
    LOAD_GROUP_COUNT,
    LOCATION_DEPTH,
    ROOT_NODE_ID,
    ROLE_IDS,
    TOTAL_ASSIGNMENTS,
    DeviceField,
    LoadRole,
    ProbeKind,
    assignment_documents,
    assignment_slots,
    device_batches,
    device_location_nodes,
    group_documents,
    location_documents,
    location_parent_nodes,
    multi_group_user_id,
    network_documents,
    object_relation_documents,
    person_documents,
    plan_layout,
    probe_group_ids,
    subnet_octets,
    type_documents,
    user_documents,
)

SEED: int = 7
SMOKE: LoadTier = TIERS[LoadTierName.SMOKE]
TINY: LoadTier = LoadTier(LoadTierName.SMOKE, 400, 2, 8, 1.0)
UNCONDITIONAL: str = '*'


@pytest.mark.parametrize('tier', list(TIERS.values()), ids=[tier.name.value for tier in TIERS.values()])
def test_a_layout_covers_the_tier_exactly(tier: LoadTier) -> None:
    """Consecutive ranges from 1, ending at the tier's object count"""
    layout = plan_layout(tier)
    ranges = [layout.locations, layout.supernets, layout.subnets, layout.persons, layout.person_groups,
              layout.devices]

    assert ranges[0].first == 1
    assert all(left.end == right.first for left, right in zip(ranges, ranges[1:]))
    assert layout.total == tier.objects
    assert layout.persons.count >= layout.user_count


def test_a_tier_without_room_for_devices_is_refused() -> None:
    """A ValueError naming the tier"""
    with pytest.raises(ValueError, match='no room'):
        plan_layout(LoadTier(LoadTierName.SMOKE, 100, 2, 8, 1.0))


def test_a_tier_without_an_address_per_device_is_refused() -> None:
    """Every device needs a unique address - the IPAM validation refuses a write otherwise"""
    with pytest.raises(ValueError, match='too few subnets'):
        plan_layout(LoadTier(LoadTierName.SMOKE, 10_000, 2, 8, 1.0))


def test_every_device_has_its_own_address() -> None:
    """No address twice"""
    layout = plan_layout(SMOKE)
    addresses = [device['multi_data_sections'][0]['values'][0]['data'][2]['value']
                 for batch in device_batches(layout, Random(SEED)) for device in batch]

    assert len(set(addresses)) == len(addresses)


def test_the_location_tree_is_five_levels_below_the_root() -> None:
    """The top level hangs below the root node; every other node below the node of an object one level up"""
    parents = location_parent_nodes(2)

    assert parents[:2] == [ROOT_NODE_ID, ROOT_NODE_ID]
    assert parents[2:6] == [2, 2, 3, 3]
    assert len(parents) == sum(2 ** level for level in range(1, LOCATION_DEPTH + 1))


def test_a_location_object_and_its_node_name_each_other() -> None:
    """Node ``i + 1`` holds object ``i``, its parent as the object's location value"""
    objects, nodes = location_documents(plan_layout(TINY))

    for document, node in zip(objects, nodes):
        assert node['object_id'] == document['public_id']
        assert node['public_id'] == document['public_id'] + 1
        assert document['fields'][1]['value'] == node['parent']


def test_subnets_spread_over_the_supernets() -> None:
    """Round robin, each supernet's second octets its own"""
    assert [subnet_octets(index) for index in range(5)] == [(0, 0, 0), (1, 64, 0), (2, 128, 0), (3, 192, 0),
                                                           (0, 0, 1)]


def test_a_subnet_names_its_supernet() -> None:
    """The supernet reference field holds a supernet's id"""
    layout = plan_layout(TINY)
    supernets = set(layout.supernets.ids)
    subnets = [document for document in network_documents(layout) if document['type_id'] != 2]

    assert len(subnets) == layout.subnets.count
    assert all({entry['name']: entry['value'] for entry in document['fields']}[SubnetField.PARENT_SUPERNET.value]
               in supernets for document in subnets)


def test_the_first_persons_are_linked_to_the_users() -> None:
    """User 1, 2, ... - the rest unlinked"""
    layout = plan_layout(TINY)
    persons = person_documents(layout)

    assert [person['system_ref']['id'] for person in persons[:layout.user_count]] == \
        list(range(1, layout.user_count + 1))
    assert 'system_ref' not in persons[layout.user_count]


def test_a_device_is_a_full_object() -> None:
    """Every field a name + value + type triple; one interface row in a subnet of the layout"""
    layout = plan_layout(TINY)
    device = next(device_batches(layout, Random(SEED)))[0]

    assert device['type_id'] in DEVICE_TYPE_IDS
    assert [entry['name'] for entry in device['fields']] == [field.value for field in DeviceField]
    assert all(set(entry) == {'name', 'value', 'type'} for entry in device['fields'])
    assert device['multi_data_sections'][0]['section_id'] == INTERFACE_SECTION
    row = {entry['name']: entry['value'] for entry in device['multi_data_sections'][0]['values'][0]['data']}

    assert row[InterfaceField.SUBNET.value] in layout.subnets.ids
    assert row[InterfaceField.TYPE.value] == 'ipv4'


def test_a_seed_reproduces_the_devices() -> None:
    """Same seed, same values"""
    layout = plan_layout(TINY)

    assert list(device_batches(layout, Random(SEED))) == list(device_batches(layout, Random(SEED)))


def test_the_devices_come_in_batches() -> None:
    """Every device once"""
    layout = plan_layout(TINY)
    ids = [device['public_id'] for batch in device_batches(layout, Random(SEED), 50) for device in batch]

    assert ids == list(layout.devices.ids)


def test_object_relations_are_unique_pairs_with_their_types_stamped() -> None:
    """One ordered pair per relation; the stamped Types are the devices' Types"""
    layout = plan_layout(SMOKE)
    relations = object_relation_documents(layout)
    pairs = {(relation['relation_id'], relation['relation_parent_id'], relation['relation_child_id'])
             for relation in relations}

    assert len(pairs) == len(relations)
    assert all(relation['relation_parent_type_id'] in DEVICE_TYPE_IDS for relation in relations)


def test_the_types_are_unique_and_every_section_names_declared_fields() -> None:
    """The structure guard's rule, held by the generated Types"""
    types = type_documents()

    assert len({document['public_id'] for document in types}) == len(types)

    for document in types:
        declared = {entry['name'] for entry in document['fields']}
        named = {name for section in document['render_meta']['sections'] for name in section.get('fields', [])}

        assert named <= declared, document['name']


def test_the_assignment_totals() -> None:
    """300 in all, 100 conditional, each group + role + scope once"""
    slots = assignment_slots(plan_layout(SMOKE))
    keys = {(group, role, repr(scope)) for group, role, scope in slots}

    assert len(slots) == TOTAL_ASSIGNMENTS
    assert sum(1 for _, _, scope in slots if scope != UNCONDITIONAL) == CONDITIONAL_ASSIGNMENTS
    assert len(keys) == len(slots)


def test_every_probe_group_holds_one_assignment_on_the_device_types() -> None:
    """So a probe measures its kind alone - the support view beside it names no device Type"""
    documents = [document for document in assignment_documents(plan_layout(SMOKE))
                 if document['role_id'] != ROLE_IDS[LoadRole.SUPPORT_VIEW]]

    for group_id in probe_group_ids().values():
        assert sum(1 for document in documents if document['group_id'] == group_id) == 1


def test_every_group_views_the_support_types() -> None:
    """One unconditional support view per load group, after the device Types' assignments"""
    documents = assignment_documents(plan_layout(SMOKE))
    support = [document for document in documents if document['role_id'] == ROLE_IDS[LoadRole.SUPPORT_VIEW]]

    assert sorted(document['group_id'] for document in support) == list(
        range(FIRST_LOAD_GROUP_ID, FIRST_LOAD_GROUP_ID + LOAD_GROUP_COUNT))
    assert all(document['scope'] == '*' for document in support)
    assert len(documents) == TOTAL_ASSIGNMENTS + LOAD_GROUP_COUNT


def test_the_groups_and_users() -> None:
    """A user per group, the multi-group user in three probe groups"""
    groups = group_documents()
    users: list[dict[str, Any]] = user_documents()

    assert len(groups) == LOAD_GROUP_COUNT
    assert len(users) == LOAD_GROUP_COUNT + 1
    assert users[-1]['public_id'] == multi_group_user_id()
    assert set(users[-1]['group_ids']) <= set(probe_group_ids().values())
    assert len(users[-1]['group_ids']) == 3


def test_the_collections_are_the_models() -> None:
    """The generator writes where the models read"""
    assert CmdbObject.COLLECTION == 'framework.objects'
    assert CmdbType.COLLECTION == 'framework.types'
    assert len(probe_group_ids()) == len(ProbeKind)


def test_every_placed_device_has_its_node_below_its_location() -> None:
    """The node names the device, its parent the device's location value; ids after the location objects' nodes"""
    layout = plan_layout(TINY)
    devices = next(device_batches(layout, Random(SEED)))
    nodes = device_location_nodes(layout, devices)
    location_node_ids = {object_id + 1 for object_id in layout.locations.ids}

    assert [node['object_id'] for node in nodes] == [device['public_id'] for device in devices]
    assert all(node['parent'] in location_node_ids for node in nodes)
    assert min(node['public_id'] for node in nodes) > max(location_node_ids)
    assert len({node['public_id'] for node in nodes}) == len(nodes)


def test_the_measuring_tiers_keep_the_ruled_volumes_and_smoke_is_the_quick_check() -> None:
    """Bulk PATCH 5,000, import 10,000, history 100,000, five runs at standard and large; smoke a tenth, 3 runs"""
    for name in (LoadTierName.STANDARD, LoadTierName.LARGE):
        tier = TIERS[name]
        assert (tier.runs, tier.bulk_targets, tier.import_rows, tier.history_entries) == (5, 5_000, 10_000, 100_000)

    smoke = TIERS[LoadTierName.SMOKE]
    assert (smoke.runs, smoke.bulk_targets, smoke.import_rows, smoke.history_entries) == (3, 500, 1_000, 10_000)
