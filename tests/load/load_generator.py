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
The load database's content: a seeded, reproducible CMDB of one tier's size

``plan_layout`` works out the id ranges of a tier (pure); the ``*_documents`` builders produce the stored documents
(pure, seeded); ``write_dataset`` stores them with ``insert_many`` in batches, raises the public_id counters past them,
and computes every object's ``_scope`` block with the real ``ObjectScopeBlocks.refresh`` - the block is derived data
and must equal what the object writes compute.

What one tier holds: the support Types (location, supernet, subnet, person, person group - every load group views
them through one role) and ten device Types; a location
tree five levels deep (every placed device with its own node, as the object writes keep it); supernets with their
subnets (enough for a unique address per device); persons (the first ones linked to the users) and person groups;
devices carrying a location, an owner, an interface row in a subnet, a field of the field class ``compliance`` and a
``system`` field only a Field Rule writes; object relations (one anchor device
related to many); 100 user groups with one user each and a user in three groups; 300 assignments on the device
Types, a third of them conditional, and one view of the support Types per group - the administrators hold everything
without an assignment. The probe groups (``ProbeKind``) hold one assignment each,
of one scope kind, so a scenario measures that kind alone; the filler groups make up the rest
"""
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from random import Random
from typing import Any

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.framework.scope_compiler import NOW_TOKEN
from cmdb.framework.person_types.default_person_types import build_default_person_type
from cmdb.models.access_model import CmdbAccessAssignment, CmdbFieldClass, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model.cmdb_object_relation import CmdbObjectRelation
from cmdb.models.relation_model.cmdb_relation import CmdbRelation
from cmdb.models.special_type_model.ipam_constants import InterfaceField, SubnetField, SupernetField
from cmdb.models.special_type_model.person_type_constants import PersonField, PersonGroupField
from cmdb.models.special_type_model.schemas.schema_provider import SchemaProvider
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.type_model import CmdbType, TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.utils import BaseStrEnum

from tests.load.load_constants import SCOPE_REFRESH_BATCH_SIZE, WRITE_BATCH_SIZE, LoadTier

# ------------------------------------------------------ CONSTANTS --------------------------------------------------- #

LOCATION_DEPTH: int = 5
ROOT_NODE_ID: int = 1
SUPERNET_COUNT: int = 4
PERSON_GROUP_COUNT: int = 20
PERSONS_PER_OBJECTS: int = 100
DEVICE_TYPE_COUNT: int = 10
RELATIONS_PER_DEVICES: int = 10
ANCHOR_RELATIONS_PER_DEVICES: int = 100
LOAD_GROUP_COUNT: int = 100
TOTAL_ASSIGNMENTS: int = 300
CONDITIONAL_ASSIGNMENTS: int = 100
MULTI_GROUP_SIZE: int = 3
SIZE_RANGE: tuple[int, int] = (1, 64)
SIZE_THRESHOLD: int = 32
SEEN_DAYS: int = 365
HOSTS_PER_SUBNET: int = 254
SUBNETS_PER_SECOND_OCTET: int = 256
SECOND_OCTETS_PER_SUPERNET: int = 64
BASE_TIME: datetime = datetime(2026, 11, 1, tzinfo=timezone.utc)
AUTHOR_ID: int = 1
OBJECT_VERSION: str = '1.0.0'

LOCATION_TYPE_ID: int = 1
SUPERNET_TYPE_ID: int = 2
SUBNET_TYPE_ID: int = 3
PERSON_TYPE_ID: int = 4
PERSON_GROUP_TYPE_ID: int = 5
FIRST_DEVICE_TYPE_ID: int = 6
DEVICE_TYPE_IDS: list[int] = list(range(FIRST_DEVICE_TYPE_ID, FIRST_DEVICE_TYPE_ID + DEVICE_TYPE_COUNT))
SUPPORT_TYPE_IDS: list[int] = [LOCATION_TYPE_ID, SUPERNET_TYPE_ID, SUBNET_TYPE_ID, PERSON_TYPE_ID,
                               PERSON_GROUP_TYPE_ID]

HOSTS_RELATION_ID: int = 1
LINKS_RELATION_ID: int = 2
FIRST_LOAD_GROUP_ID: int = 3
FIRST_LOAD_USER_ID: int = 2

COMPLIANCE_CLASS: str = 'compliance'
SYSTEM_CLASS: str = 'system'
INTERFACE_SECTION: str = 'dg-ipam-interface'
MAIN_SECTION: str = 'main'
STATUS_OPTIONS: list[str] = ['prod', 'test', 'dev', 'retired']
IPV4: str = 'ipv4'
INTERFACE_FIELD_COUNT: int = 3
MIXED_STATUSES: list[str] = ['prod', 'test']
SECRET_VALUE: str = 'classified'
LOAD_RIGHTS: list[str] = [
    'base.framework.object.*', 'base.framework.type.view', 'base.framework.category.view',
    'base.framework.log.view', 'base.framework.relation.view', 'base.framework.objectRelation.view',
    'base.user-management.user.view', 'base.user-management.group.view', 'base.export.*', 'base.import.*',
    'base.access.view', 'base.framework.report.*', 'base.framework.location.view', 'base.framework.ciExplorer.view',
    'base.framework.ipam.view',
]


class DeviceField(BaseStrEnum):
    """The fields of a device Type"""
    NAME = 'name'
    SIZE = 'size'
    STATUS = 'status'
    SEEN = 'seen'
    OWNER = 'owner'
    LOCATION = 'loc'
    SECRET = 'secret'
    REVIEWED = 'reviewed_at'
    REVIEWER = 'reviewer'


class ProbeKind(BaseStrEnum):
    """The scope kinds a probe group holds - one assignment each, so a scenario measures that kind alone"""
    UNCONDITIONAL = 'unconditional'
    FIELD = 'field'
    WITHIN = 'within'
    IN_NETWORK = 'in_network'
    RELATED_TO = 'related_to'
    USER_TOKEN = 'user_token'
    MIXED = 'mixed'
    OBJECT_KEYS = 'object_keys'


class LoadRole(BaseStrEnum):
    """The scope roles of the load database"""
    SUPPORT_VIEW = 'load: view support types'
    DEVICE_VIEW = 'load: view devices'
    DEVICE_EDIT = 'load: edit devices'
    DEVICE_CLASS = 'load: compliance editor'


ROLE_IDS: dict[LoadRole, int] = {role: index for index, role in enumerate(LoadRole, start=1)}
ALL_OPERATIONS: list[str] = ['view', 'create', 'edit', 'delete']
MULTI_GROUP_KINDS: tuple[ProbeKind, ...] = (ProbeKind.FIELD, ProbeKind.WITHIN, ProbeKind.IN_NETWORK)

# ------------------------------------------------------- LAYOUT ----------------------------------------------------- #

@dataclass(frozen=True)
class IdRange:
    """
    A run of consecutive object ids

    Attributes:
        first (int): The first id
        count (int): How many
    """
    first: int
    count: int


    @property
    def ids(self) -> range:
        """The ids"""
        return range(self.first, self.first + self.count)


    @property
    def end(self) -> int:
        """The first id after the run"""
        return self.first + self.count


@dataclass(frozen=True)
class LoadLayout:
    """
    Where every kind of object of a tier lives - pure arithmetic, no data

    Attributes:
        tier (LoadTier): The tier
        locations (IdRange): The location objects, breadth first; the location node of object ``i`` is ``i + 1``
        supernets (IdRange): The supernet objects
        subnets (IdRange): The subnet objects
        persons (IdRange): The person objects; the first ones are linked to the users
        person_groups (IdRange): The person group objects
        devices (IdRange): The device objects
    """
    tier: LoadTier
    locations: IdRange
    supernets: IdRange
    subnets: IdRange
    persons: IdRange
    person_groups: IdRange
    devices: IdRange


    @property
    def total(self) -> int:
        """Every object"""
        return self.devices.end - 1


    @property
    def user_count(self) -> int:
        """The users: the administrator, one per load group and the multi-group user"""
        return LOAD_GROUP_COUNT + 2


def location_level_sizes(branching: int) -> list[int]:
    """
    How many location objects each level of the tree holds

    Args:
        branching (int): Children per node

    Returns:
        list[int]: One count per level, the top level first
    """
    return [branching ** level for level in range(1, LOCATION_DEPTH + 1)]


def plan_layout(tier: LoadTier) -> LoadLayout:
    """
    Works out the id ranges of a tier

    Args:
        tier (LoadTier): The tier

    Raises:
        ValueError: When the tier leaves no room for devices

    Returns:
        LoadLayout: The layout
    """
    locations = IdRange(1, sum(location_level_sizes(tier.location_branching)))
    supernets = IdRange(locations.end, SUPERNET_COUNT)
    subnets = IdRange(supernets.end, tier.subnets)
    persons = IdRange(subnets.end, max(tier.objects // PERSONS_PER_OBJECTS, LOAD_GROUP_COUNT + 2))
    person_groups = IdRange(persons.end, PERSON_GROUP_COUNT)
    device_count: int = tier.objects - (person_groups.end - 1)

    if device_count <= 0:
        raise ValueError(f"The tier '{tier.name.value}' leaves no room for devices")

    if device_count > tier.subnets * HOSTS_PER_SUBNET:
        raise ValueError(f"The tier '{tier.name.value}' has too few subnets for an address per device")

    return LoadLayout(tier, locations, supernets, subnets, persons, person_groups,
                      IdRange(person_groups.end, device_count))

# ------------------------------------------------------ BUILDERS ---------------------------------------------------- #

def _object(public_id: int, type_id: int, fields: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    """A stored object"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': AUTHOR_ID,
            'version': OBJECT_VERSION, 'creation_time': BASE_TIME, 'fields': fields, 'multi_data_sections': [],
            **extra}


def _field(name: str, value: Any, kind: str) -> dict[str, Any]:
    """A stored field entry - name, value and type"""
    return {'name': name, 'value': value, 'type': kind}


def _type(public_id: int, name: str, fields: list[dict[str, Any]], sections: list[dict[str, Any]],
          special_type: str = '') -> dict[str, Any]:
    """A stored Type"""
    return {'public_id': public_id, 'name': name, 'label': name, 'author_id': AUTHOR_ID, 'active': True,
            'version': OBJECT_VERSION, 'creation_time': BASE_TIME, 'special_type': special_type,
            'global_template_ids': [], 'selectable_as_parent': True, 'fields': fields,
            'render_meta': {'icon': 'fa-cube', 'externals': [], 'sections': sections,
                            'summary': {'fields': [fields[0]['name']]}},
            'acl': {'activated': False, 'groups': {'includes': {}}}}


def device_type_fields() -> list[dict[str, Any]]:
    """The field definitions of a device Type, the interface rows' fields included"""
    return [
        {'type': 'text', 'name': DeviceField.NAME.value, 'label': 'Name'},
        {'type': 'number', 'name': DeviceField.SIZE.value, 'label': 'Size'},
        {'type': 'select', 'name': DeviceField.STATUS.value, 'label': 'Status',
         'options': [{'name': status, 'label': status.title()} for status in STATUS_OPTIONS]},
        {'type': 'date', 'name': DeviceField.SEEN.value, 'label': 'Seen'},
        {'type': 'person', 'name': DeviceField.OWNER.value, 'label': 'Owner', 'selectable': [SpecialType.PERSON.value],
         'multiple': False},
        {'type': 'person', 'name': DeviceField.REVIEWER.value, 'label': 'Reviewer',
         'selectable': [SpecialType.PERSON.value], 'multiple': False},
        {'type': 'location', 'name': DeviceField.LOCATION.value, 'label': 'Location'},
        {'type': 'text', 'name': DeviceField.SECRET.value, 'label': 'Secret', 'protection': COMPLIANCE_CLASS},
        {'type': 'date', 'name': DeviceField.REVIEWED.value, 'label': 'Reviewed at', 'protection': SYSTEM_CLASS},
        {'type': 'select', 'name': InterfaceField.TYPE.value, 'label': 'Type', 'required': True,
         'options': [{'name': IPV4, 'label': 'IPv4'}]},
        {'type': 'ref', 'name': InterfaceField.SUBNET.value, 'label': 'Subnet', 'ref_types': [SUBNET_TYPE_ID]},
        {'type': 'text', 'name': InterfaceField.IP.value, 'label': 'IP address'},
    ]


def _special_type(marker: SpecialType, public_id: int) -> dict[str, Any]:
    """A supernet / subnet Type from the marker's schema"""
    schema: dict[str, Any] = SchemaProvider().get_schema(marker)
    fields: list[dict[str, Any]] = [dict(entry) for entry in schema[TypeSchemaKey.FIELDS.value]]
    sections: list[dict[str, Any]] = [dict(entry) for entry in schema[TypeSchemaKey.SECTIONS.value]]

    return _type(public_id, f'load-{marker.value.lower()}', fields, sections, marker.value)


def type_documents() -> list[dict[str, Any]]:
    """
    Every Type of the load database: location, supernet, subnet, person, person group and the device Types

    Returns:
        list[dict[str, Any]]: The Types
    """
    device_fields: list[dict[str, Any]] = device_type_fields()
    flat: list[str] = [entry['name'] for entry in device_fields[:-INTERFACE_FIELD_COUNT]]
    interface: list[str] = [entry['name'] for entry in device_fields[-INTERFACE_FIELD_COUNT:]]
    device_sections: list[dict[str, Any]] = [
        {'type': 'section', 'name': MAIN_SECTION, 'label': 'Main', 'fields': flat},
        {'type': 'multi-data-section', 'name': INTERFACE_SECTION, 'label': 'Interfaces', 'fields': interface},
    ]
    location_fields: list[dict[str, Any]] = [
        {'type': 'text', 'name': DeviceField.NAME.value, 'label': 'Name'},
        {'type': 'location', 'name': DeviceField.LOCATION.value, 'label': 'Location'},
    ]
    persons: list[dict[str, Any]] = []

    for marker, public_id in ((SpecialType.PERSON, PERSON_TYPE_ID), (SpecialType.PERSON_GROUP, PERSON_GROUP_TYPE_ID)):
        document: dict[str, Any] = build_default_person_type(marker, f'load-{marker.value.lower()}', public_id,
                                                             BASE_TIME)
        document[TypeSchemaKey.SYSTEM_TYPE.value] = False
        persons.append(document)

    return [
        _type(LOCATION_TYPE_ID, 'load-location', location_fields,
              [{'type': 'section', 'name': MAIN_SECTION, 'label': 'Main',
                'fields': [entry['name'] for entry in location_fields]}]),
        _special_type(SpecialType.SUPERNET, SUPERNET_TYPE_ID),
        _special_type(SpecialType.SUBNET, SUBNET_TYPE_ID),
        *persons,
        *[_type(type_id, f'load-device-{type_id}', device_fields, device_sections) for type_id in DEVICE_TYPE_IDS],
    ]


def location_parent_nodes(branching: int) -> list[int]:
    """
    The parent location node of every location object, breadth first - the top level hangs below the root

    The node of location object ``i`` (1-based) is ``i + 1``; the children of object ``i`` follow its level in order

    Args:
        branching (int): Children per node

    Returns:
        list[int]: The parent node of object 1, 2, ...
    """
    parents: list[int] = []
    previous_level: list[int] = []
    next_id: int = 1

    for size in location_level_sizes(branching):
        level: list[int] = list(range(next_id, next_id + size))

        for position in range(size):
            parents.append(ROOT_NODE_ID if not previous_level else previous_level[position // branching] + 1)

        previous_level = level
        next_id += size

    return parents


def location_documents(layout: LoadLayout) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    The location objects and their tree nodes

    Args:
        layout (LoadLayout): The layout

    Returns:
        tuple[list[dict[str, Any]], list[dict[str, Any]]]: The objects, the nodes
    """
    objects: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    for object_id, parent in zip(layout.locations.ids, location_parent_nodes(layout.tier.location_branching)):
        name: str = f'loc-{object_id}'
        objects.append(_object(object_id, LOCATION_TYPE_ID, [_field(DeviceField.NAME.value, name, 'text'),
                                                             _field(DeviceField.LOCATION.value, parent, 'location')]))
        nodes.append({'public_id': object_id + 1, 'name': name, 'parent': parent, 'object_id': object_id,
                      'type_id': LOCATION_TYPE_ID})

    return objects, nodes


def device_node_id(layout: LoadLayout, object_id: int) -> int:
    """The location node of a device - after the location objects' nodes"""
    return layout.locations.end + 1 + object_id - layout.devices.first


def device_location_nodes(layout: LoadLayout, devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The location nodes of placed devices - every object with a location value has its own node in the tree, as the
    object writes keep it (``location_helper.sync_object_location``)

    Args:
        layout (LoadLayout): The layout
        devices (list[dict[str, Any]]): Devices as generated

    Returns:
        list[dict[str, Any]]: Their nodes, below the location their location field names
    """
    nodes: list[dict[str, Any]] = []

    for device in devices:
        values: dict[str, Any] = {entry['name']: entry['value'] for entry in device['fields']}
        nodes.append({'public_id': device_node_id(layout, device['public_id']),
                      'name': values[DeviceField.NAME.value], 'parent': values[DeviceField.LOCATION.value],
                      'object_id': device['public_id'], 'type_id': device['type_id'],
                      'type_label': f"load-device-{device['type_id']}", 'type_icon': 'fa-cube',
                      'type_selectable': True})

    return nodes


def subnet_octets(index: int) -> tuple[int, int, int]:
    """
    The supernet position and the second and third octet of subnet ``index`` - spread round robin over the supernets

    Args:
        index (int): The subnet's position, 0-based

    Returns:
        tuple[int, int, int]: The supernet's position, the second octet, the third octet
    """
    supernet: int = index % SUPERNET_COUNT
    within: int = index // SUPERNET_COUNT

    return supernet, supernet * SECOND_OCTETS_PER_SUPERNET + within // SUBNETS_PER_SECOND_OCTET, \
        within % SUBNETS_PER_SECOND_OCTET


def network_documents(layout: LoadLayout) -> list[dict[str, Any]]:
    """
    The supernets (``10.<64 * n>.0.0/10``) and the subnets (``/24`` each, round robin over the supernets)

    Args:
        layout (LoadLayout): The layout

    Returns:
        list[dict[str, Any]]: The objects
    """
    documents: list[dict[str, Any]] = [
        _object(public_id, SUPERNET_TYPE_ID, [
            _field(SupernetField.NAME.value, f'supernet-{position}', 'text'),
            _field(SupernetField.TYPE.value, IPV4, 'select'),
            _field(SupernetField.NETWORK_RANGE.value, f'10.{position * SECOND_OCTETS_PER_SUPERNET}.0.0/10', 'text'),
        ], special_type=SpecialType.SUPERNET.value)
        for position, public_id in enumerate(layout.supernets.ids)
    ]

    for index, public_id in enumerate(layout.subnets.ids):
        supernet, second, third = subnet_octets(index)
        documents.append(_object(public_id, SUBNET_TYPE_ID, [
            _field(SubnetField.NAME.value, f'subnet-{index}', 'text'),
            _field(SubnetField.TYPE.value, IPV4, 'select'),
            _field(SubnetField.NETWORK_RANGE.value, f'10.{second}.{third}.0/24', 'text'),
            _field(SubnetField.PARENT_SUPERNET.value, layout.supernets.first + supernet, 'ref'),
        ], special_type=SpecialType.SUBNET.value))

    return documents


def person_documents(layout: LoadLayout) -> list[dict[str, Any]]:
    """
    The persons - the first ones linked to the users 1, 2, ... - and the person groups

    Args:
        layout (LoadLayout): The layout

    Returns:
        list[dict[str, Any]]: The objects
    """
    documents: list[dict[str, Any]] = []

    for index, public_id in enumerate(layout.persons.ids):
        extra: dict[str, Any] = {'special_type': SpecialType.PERSON.value}

        if index < layout.user_count:
            extra['system_ref'] = {'kind': 'user', 'id': index + 1}

        documents.append(_object(public_id, PERSON_TYPE_ID,
                                 [_field(PersonField.DISPLAY_NAME.value, f'person-{index}', 'text')], **extra))

    documents.extend(
        _object(public_id, PERSON_GROUP_TYPE_ID, [_field(PersonGroupField.NAME.value, f'team-{index}', 'text')],
                special_type=SpecialType.PERSON_GROUP.value)
        for index, public_id in enumerate(layout.person_groups.ids)
    )

    return documents


def device_document(layout: LoadLayout, index: int, rng: Random) -> dict[str, Any]:
    """
    One device: its flat fields, its location, its owner and one interface row in a subnet

    Args:
        layout (LoadLayout): The layout
        index (int): The device's position, 0-based
        rng (Random): The seeded source of the values

    Returns:
        dict[str, Any]: The object
    """
    subnet_index: int = index % layout.subnets.count
    _, second, third = subnet_octets(subnet_index)
    host: int = index // layout.subnets.count % HOSTS_PER_SUBNET + 1
    location_node: int = rng.randrange(layout.locations.first, layout.locations.end) + 1
    row: dict[str, Any] = {'multi_data_id': 1, 'data': [
        _field(InterfaceField.TYPE.value, IPV4, 'select'),
        _field(InterfaceField.SUBNET.value, layout.subnets.first + subnet_index, 'ref'),
        _field(InterfaceField.IP.value, f'10.{second}.{third}.{host}', 'text'),
    ]}

    return _object(layout.devices.first + index, DEVICE_TYPE_IDS[index % DEVICE_TYPE_COUNT], [
        _field(DeviceField.NAME.value, f'dev-{index}', 'text'),
        _field(DeviceField.SIZE.value, rng.randint(*SIZE_RANGE), 'number'),
        _field(DeviceField.STATUS.value, rng.choice(STATUS_OPTIONS), 'select'),
        _field(DeviceField.SEEN.value, BASE_TIME - timedelta(days=rng.randrange(SEEN_DAYS)), 'date'),
        _field(DeviceField.OWNER.value, rng.randrange(layout.persons.first, layout.persons.end), 'person'),
        _field(DeviceField.LOCATION.value, location_node, 'location'),
        _field(DeviceField.SECRET.value, SECRET_VALUE, 'text'),
        _field(DeviceField.REVIEWED.value, None, 'date'),
        _field(DeviceField.REVIEWER.value, None, 'person'),
    ], multi_data_sections=[{'section_id': INTERFACE_SECTION, 'highest_id': 1, 'values': [row]}])


def device_batches(layout: LoadLayout, rng: Random, batch_size: int = WRITE_BATCH_SIZE
                   ) -> Iterator[list[dict[str, Any]]]:
    """
    The devices in batches - never all of them in memory at once

    Args:
        layout (LoadLayout): The layout
        rng (Random): The seeded source of the values
        batch_size (int): Devices per batch

    Yields:
        list[dict[str, Any]]: One batch
    """
    for start in range(0, layout.devices.count, batch_size):
        yield [device_document(layout, index, rng)
               for index in range(start, min(start + batch_size, layout.devices.count))]


def device_type_of(layout: LoadLayout, object_id: int) -> int:
    """The Type of a device, from its id"""
    return DEVICE_TYPE_IDS[(object_id - layout.devices.first) % DEVICE_TYPE_COUNT]


def relation_documents() -> list[dict[str, Any]]:
    """The two relation definitions between the device Types"""
    return [
        {'public_id': relation_id, 'relation_name': name, 'relation_name_parent': name,
         'relation_name_child': f'{name} (child)', 'relation_icon_parent': 'fas fa-link',
         'relation_icon_child': 'fas fa-link', 'relation_color_parent': '#111111', 'relation_color_child': '#222222',
         'parent_type_ids': DEVICE_TYPE_IDS, 'child_type_ids': DEVICE_TYPE_IDS, 'sections': [], 'fields': []}
        for relation_id, name in ((HOSTS_RELATION_ID, 'hosts'), (LINKS_RELATION_ID, 'links'))
    ]


def object_relation_documents(layout: LoadLayout) -> list[dict[str, Any]]:
    """
    The object relations: one per ten devices (``hosts``, every tenth device the parent of its neighbour) and the
    anchor - the first device - linked to one device in a hundred (``links``)

    Args:
        layout (LoadLayout): The layout

    Returns:
        list[dict[str, Any]]: The object relations, their Types stamped
    """
    pairs: list[tuple[int, int, int]] = [
        (HOSTS_RELATION_ID, layout.devices.first + position, layout.devices.first + position + 1)
        for position in range(0, layout.devices.count - 1, RELATIONS_PER_DEVICES)
    ]
    anchor: int = layout.devices.first
    pairs.extend((LINKS_RELATION_ID, anchor, layout.devices.first + position)
                 for position in range(ANCHOR_RELATIONS_PER_DEVICES, layout.devices.count,
                                       ANCHOR_RELATIONS_PER_DEVICES))

    return [
        {'public_id': public_id, 'relation_id': relation_id, 'relation_parent_id': parent,
         'relation_parent_type_id': device_type_of(layout, parent), 'relation_child_id': child,
         'relation_child_type_id': device_type_of(layout, child), 'author_id': AUTHOR_ID,
         'creation_time': BASE_TIME, 'field_values': []}
        for public_id, (relation_id, parent, child) in enumerate(pairs, start=1)
    ]

# ------------------------------------------------------- ACCESS ----------------------------------------------------- #

def probe_scopes(layout: LoadLayout) -> dict[ProbeKind, Any]:
    """
    The scope of every probe group - stored canonical (conditions' keys in order, list values sorted)

    Args:
        layout (LoadLayout): The layout

    Returns:
        dict[ProbeKind, Any]: The scope per kind
    """
    top_location: int = layout.locations.first

    return {
        ProbeKind.UNCONDITIONAL: '*',
        ProbeKind.FIELD: [{'field': DeviceField.SIZE.value, 'op': 'gte', 'value': SIZE_THRESHOLD}],
        ProbeKind.WITHIN: [{'within': top_location}],
        ProbeKind.IN_NETWORK: [{'in_network': layout.supernets.first}],
        ProbeKind.RELATED_TO: [{'related_to': layout.devices.first}],
        ProbeKind.USER_TOKEN: [{'field': DeviceField.OWNER.value, 'op': 'equals', 'value': {'user': 'person'}}],
        ProbeKind.MIXED: [{'field': DeviceField.STATUS.value, 'op': 'in', 'value': sorted(MIXED_STATUSES)},
                          {'within': top_location}],
        # The object's own keys - every generated object matches, the filter prunes nothing
        ProbeKind.OBJECT_KEYS: [{'field': 'author_id', 'op': 'equals', 'value': AUTHOR_ID},
                                {'field': 'creation_time', 'op': 'lt', 'value': NOW_TOKEN}],
    }


def probe_group_ids() -> dict[ProbeKind, int]:
    """The probe group of every kind - the first load groups"""
    return {kind: FIRST_LOAD_GROUP_ID + index for index, kind in enumerate(ProbeKind)}


def filler_scope(layout: LoadLayout, position: int) -> list[dict[str, Any]]:
    """
    The conditional scope of the filler assignment at ``position`` - the four plain kinds in turn, the values varied

    Args:
        layout (LoadLayout): The layout
        position (int): The conditional filler assignment's position

    Returns:
        list[dict[str, Any]]: The scope
    """
    kinds: list[list[dict[str, Any]]] = [
        [{'field': DeviceField.SIZE.value, 'op': 'gte', 'value': SIZE_RANGE[0] + position % SIZE_RANGE[1]}],
        [{'field': DeviceField.STATUS.value, 'op': 'in',
          'value': sorted({STATUS_OPTIONS[position % len(STATUS_OPTIONS)], STATUS_OPTIONS[0]})}],
        [{'within': layout.locations.first + position % layout.locations.count}],
        [{'in_network': layout.subnets.first + position % layout.subnets.count}],
    ]

    return kinds[position % len(kinds)]


def role_documents() -> list[dict[str, Any]]:
    """The scope roles"""
    def _role(role: LoadRole, types: Any, operations: list[str], regular: bool, classes: list[str]) -> dict[str, Any]:
        return {'public_id': ROLE_IDS[role], 'name': role.value, 'description': '', 'types': types,
                'operations': operations, 'write_regular_fields': regular, 'field_classes': classes}

    return [
        _role(LoadRole.SUPPORT_VIEW, SUPPORT_TYPE_IDS, ['view'], False, []),
        _role(LoadRole.DEVICE_VIEW, DEVICE_TYPE_IDS, ['view'], False, []),
        _role(LoadRole.DEVICE_EDIT, DEVICE_TYPE_IDS, ALL_OPERATIONS, True, []),
        _role(LoadRole.DEVICE_CLASS, DEVICE_TYPE_IDS, ['view', 'edit'], False, [COMPLIANCE_CLASS]),
    ]


def assignment_slots(layout: LoadLayout) -> list[tuple[int, LoadRole, Any]]:
    """
    Every assignment on the device Types as (group, role, scope): one per probe group, and the fillers up to
    ``TOTAL_ASSIGNMENTS``, ``CONDITIONAL_ASSIGNMENTS`` of all of them conditional

    Args:
        layout (LoadLayout): The layout

    Returns:
        list[tuple[int, LoadRole, Any]]: The assignments
    """
    scopes: dict[ProbeKind, Any] = probe_scopes(layout)
    probes: dict[ProbeKind, int] = probe_group_ids()
    slots: list[tuple[int, LoadRole, Any]] = []
    slots.extend((probes[kind], LoadRole.DEVICE_VIEW if kind == ProbeKind.RELATED_TO else LoadRole.DEVICE_EDIT,
                  scopes[kind]) for kind in ProbeKind)
    fillers: list[int] = list(range(FIRST_LOAD_GROUP_ID + len(ProbeKind), FIRST_LOAD_GROUP_ID + LOAD_GROUP_COUNT))
    conditional: int = CONDITIONAL_ASSIGNMENTS - sum(1 for _, _, scope in slots if scope != '*')
    unconditional: int = TOTAL_ASSIGNMENTS - len(slots) - conditional
    unconditional_roles: list[LoadRole] = [LoadRole.DEVICE_VIEW, LoadRole.DEVICE_CLASS, LoadRole.DEVICE_EDIT]

    slots.extend((fillers[position % len(fillers)], unconditional_roles[position // len(fillers)], '*')
                 for position in range(unconditional))
    slots.extend((fillers[position % len(fillers)],
                  LoadRole.DEVICE_EDIT if position < len(fillers) else LoadRole.DEVICE_VIEW,
                  filler_scope(layout, position))
                 for position in range(conditional))

    return slots


def assignment_documents(layout: LoadLayout) -> list[dict[str, Any]]:
    """
    The stored assignments: the device Types' and, for every load group, the view of the support Types

    Args:
        layout (LoadLayout): The layout

    Returns:
        list[dict[str, Any]]: The assignments
    """
    support: list[tuple[int, LoadRole, Any]] = [(group_id, LoadRole.SUPPORT_VIEW, '*') for group_id in
                                                range(FIRST_LOAD_GROUP_ID, FIRST_LOAD_GROUP_ID + LOAD_GROUP_COUNT)]

    return [{'public_id': public_id, 'group_id': group_id, 'role_id': ROLE_IDS[role], 'scope': scope,
             'description': ''}
            for public_id, (group_id, role, scope) in enumerate([*assignment_slots(layout), *support], start=1)]


def group_documents() -> list[dict[str, Any]]:
    """The load user groups"""
    return [{'public_id': group_id, 'name': f'load-group-{group_id}', 'label': f'Load group {group_id}',
             'rights': LOAD_RIGHTS}
            for group_id in range(FIRST_LOAD_GROUP_ID, FIRST_LOAD_GROUP_ID + LOAD_GROUP_COUNT)]


def multi_group_user_id() -> int:
    """The user in three probe groups"""
    return FIRST_LOAD_USER_ID + LOAD_GROUP_COUNT


def user_documents() -> list[dict[str, Any]]:
    """One user per load group, and the user in three probe groups"""
    probes: dict[ProbeKind, int] = probe_group_ids()
    users: list[dict[str, Any]] = [
        {'public_id': FIRST_LOAD_USER_ID + offset, 'user_name': f'load-user-{FIRST_LOAD_USER_ID + offset}',
         'active': True, 'group_ids': [FIRST_LOAD_GROUP_ID + offset], 'registration_time': BASE_TIME}
        for offset in range(LOAD_GROUP_COUNT)
    ]
    users.append({'public_id': multi_group_user_id(), 'user_name': 'load-user-multi', 'active': True,
                  'group_ids': [probes[kind] for kind in MULTI_GROUP_KINDS], 'registration_time': BASE_TIME})

    return users

# ------------------------------------------------------ DATASET ----------------------------------------------------- #

@dataclass
class LoadDataset:
    """
    What ``write_dataset`` stored, for the scenarios

    Attributes:
        layout (LoadLayout): The layout
        probe_users (dict[ProbeKind, CmdbUser]): The user of every probe group
        multi_group_user (CmdbUser): The user in three probe groups
        counts (dict[str, int]): Documents stored per collection
    """
    layout: LoadLayout
    probe_users: dict[ProbeKind, CmdbUser] = field(default_factory=dict)
    multi_group_user: CmdbUser | None = None
    counts: dict[str, int] = field(default_factory=dict)


def _as_user(document: dict[str, Any]) -> CmdbUser:
    """The request user of a stored user document"""
    return CmdbUser(public_id=document['public_id'], user_name=document['user_name'], active=True,
                    group_ids=list(document['group_ids']))


def _insert(dbm: MongoDatabaseManager, db_name: str, collection: str, documents: list[dict[str, Any]],
            counts: dict[str, int]) -> None:
    """Inserts in batches, raises the collection's public_id counter past them and counts them"""
    store = dbm.get_collection(collection, db_name)

    for start in range(0, len(documents), WRITE_BATCH_SIZE):
        store.insert_many(documents[start:start + WRITE_BATCH_SIZE], ordered=False)

    if documents:
        dbm.update_public_id_counter(collection, db_name, max(document['public_id'] for document in documents))

    counts[collection] = counts.get(collection, 0) + len(documents)


def refresh_scope_blocks(dbm: MongoDatabaseManager, db_name: str, object_ids: Sequence[int]) -> int:
    """
    Computes and stores the ``_scope`` block of the given objects, batch by batch, with the real computation

    Writes only the blocks that differ - so on objects whose blocks are current it writes none, which is how a test
    checks that a cascade kept them current

    Args:
        dbm (MongoDatabaseManager): The load database's manager
        db_name (str): The load database
        object_ids (Sequence[int]): The objects

    Returns:
        int: The blocks written
    """
    blocks = ObjectScopeBlocks(ObjectsManager(dbm, db_name))
    written: int = 0

    for start in range(0, len(object_ids), SCOPE_REFRESH_BATCH_SIZE):
        written += blocks.refresh(list(object_ids[start:start + SCOPE_REFRESH_BATCH_SIZE]))

    return written


def write_dataset(dbm: MongoDatabaseManager, db_name: str, tier: LoadTier, seed: int) -> LoadDataset:
    """
    Stores a tier's dataset into a booted load database and computes every object's scope block

    Args:
        dbm (MongoDatabaseManager): The load database's manager
        db_name (str): The load database - booted, empty
        tier (LoadTier): The tier
        seed (int): The seed of every generated value

    Returns:
        LoadDataset: What was stored
    """
    layout: LoadLayout = plan_layout(tier)
    rng = Random(seed)
    dataset = LoadDataset(layout)
    location_objects, location_nodes = location_documents(layout)

    _insert(dbm, db_name, CmdbType.COLLECTION, type_documents(), dataset.counts)
    _insert(dbm, db_name, CmdbLocation.COLLECTION, location_nodes, dataset.counts)
    _insert(dbm, db_name, CmdbObject.COLLECTION,
            location_objects + network_documents(layout) + person_documents(layout), dataset.counts)

    for batch in device_batches(layout, rng):
        _insert(dbm, db_name, CmdbObject.COLLECTION, batch, dataset.counts)
        _insert(dbm, db_name, CmdbLocation.COLLECTION, device_location_nodes(layout, batch), dataset.counts)

    _insert(dbm, db_name, CmdbRelation.COLLECTION, relation_documents(), dataset.counts)
    _insert(dbm, db_name, CmdbObjectRelation.COLLECTION, object_relation_documents(layout), dataset.counts)
    _insert(dbm, db_name, CmdbFieldClass.COLLECTION,
            [{'public_id': 1, 'name': COMPLIANCE_CLASS, 'description': ''}], dataset.counts)
    _insert(dbm, db_name, CmdbUserGroup.COLLECTION, group_documents(), dataset.counts)
    users: list[dict[str, Any]] = user_documents()
    _insert(dbm, db_name, CmdbUser.COLLECTION, users, dataset.counts)
    _insert(dbm, db_name, CmdbScopeRole.COLLECTION, role_documents(), dataset.counts)
    _insert(dbm, db_name, CmdbAccessAssignment.COLLECTION, assignment_documents(layout), dataset.counts)

    probes: dict[ProbeKind, int] = probe_group_ids()
    by_group: dict[int, dict[str, Any]] = {document['group_ids'][0]: document for document in users[:-1]}
    dataset.probe_users = {kind: _as_user(by_group[group_id]) for kind, group_id in probes.items()}
    dataset.multi_group_user = _as_user(users[-1])
    dataset.counts['scope blocks'] = refresh_scope_blocks(dbm, db_name, range(1, layout.devices.end))

    return dataset
