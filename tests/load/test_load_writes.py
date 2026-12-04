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
The access-checked writes and the scope maintenance at volume

The single writes (create / update / delete) as the administrator and as conditional probe users, the bulk PATCH
(with and without a Field Rule) and the object import at the tier's volumes, and the writes that recompute other
objects' scope blocks: a location moved with up to 10,000 objects below it, a subnet's supernet cleared, an object
relation written. Every scenario undoes its runs (``Snapshot``, or the inverse write through the route), so every run
writes the same thing. After each cascade the moved objects' blocks are checked against a fresh computation
"""
import json
from collections.abc import Iterator
from io import BytesIO
from typing import Any

import pytest

from cmdb.models.access_model import CmdbFieldRule
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.special_type_model.ipam_constants import SubnetField

from tests.load.load_generator import (
    DEVICE_TYPE_IDS,
    LINKS_RELATION_ID,
    ROOT_NODE_ID,
    SIZE_THRESHOLD,
    DeviceField,
    device_type_of,
    ProbeKind,
    refresh_scope_blocks,
)
from tests.load.load_scenarios import LoadEnvironment, Snapshot, json_of, measure

pytestmark = pytest.mark.load

AREA: str = 'writes'
CASCADE_LIMIT: int = 10_000
IN_SCOPE_SIZE: int = 48
CHANGED_SIZE: int = 50
SINGLE_BUDGET: float = 0.5
BULK_BUDGET: float = 60.0
IMPORT_BUDGET: float = 30.0
CASCADE_BUDGET: float = 30.0
HEAVY_RUNS: int = 2
ADMIN: str = 'admin'
RULE_BODY: dict[str, Any] = {'name': 'load-stamp-review', 'description': '', 'types': DEVICE_TYPE_IDS,
                             'when': {'changed': [DeviceField.SIZE.value]},
                             'set': {DeviceField.REVIEWED.value: '${now}'}}
SIZE_MATCH: dict[str, Any] = {'fields': {'$elemMatch': {'name': DeviceField.SIZE.value,
                                                        'value': {'$gte': SIZE_THRESHOLD}}}}


def _objects(env: LoadEnvironment) -> Any:
    """The object collection"""
    return env.database[CmdbObject.COLLECTION]


def _as(env: LoadEnvironment, viewer: str) -> dict[str, Any]:
    """The client keywords of a viewer - the administrator or a probe kind"""
    return env.as_user(None if viewer == ADMIN else env.dataset.probe_users[ProbeKind(viewer)])


def _unrelated_devices(env: LoadEnvironment, criteria: dict[str, Any], limit: int) -> list[int]:
    """Devices matching the criteria that no object relation names - deleting one touches no other object"""
    return [document['public_id'] for document in _objects(env).find(
        {'type_id': {'$in': DEVICE_TYPE_IDS}, '_scope.related': [], **criteria}, {'public_id': 1},
        sort=[('public_id', 1)], limit=limit)]


def _in_scope(env: LoadEnvironment, viewer: str) -> dict[str, Any]:
    """The criteria of the devices a viewer may write - every device for the administrator"""
    if viewer == ProbeKind.FIELD.value:
        return SIZE_MATCH

    if viewer == ProbeKind.WITHIN.value:
        return {'_scope.locations': env.dataset.layout.locations.first}

    return {}


def _device_payload(env: LoadEnvironment, viewer: str) -> dict[str, Any]:
    """A new device inside the viewer's scope"""
    location_node: int = env.dataset.layout.locations.first + 1
    return {'type_id': DEVICE_TYPE_IDS[0], 'active': True, 'author_id': 1, 'version': '1.0.0', 'fields': [
        {'name': DeviceField.NAME.value, 'value': f'load-created-{viewer}', 'type': 'text'},
        {'name': DeviceField.SIZE.value, 'value': IN_SCOPE_SIZE, 'type': 'number'},
        {'name': DeviceField.LOCATION.value, 'value': location_node, 'type': 'location'},
    ]}


@pytest.fixture(name='field_rule')
def fixture_field_rule(load_env: LoadEnvironment) -> Iterator[int]:
    """A Field Rule on every device Type: a changed size stamps the review time; deleted after"""
    rule_id: int = json_of(load_env.client.post('/access/field_rules', json=RULE_BODY))['result_id']

    yield rule_id

    json_of(load_env.client.delete(f'/access/field_rules/{rule_id}'))
    assert load_env.database[CmdbFieldRule.COLLECTION].count_documents({}) == 0

# ---------------------------------------------------- SINGLE WRITES ------------------------------------------------- #

@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value, ProbeKind.WITHIN.value])
def test_a_single_create(load_env: LoadEnvironment, viewer: str) -> None:
    """POST /objects/ - the new state judged against the scope, its block stamped"""
    snapshot = Snapshot(load_env.database, []).take()
    measure(load_env, AREA, f'create one object - {viewer}',
            lambda: json_of(load_env.client.post('/objects/', json=_device_payload(load_env, viewer),
                                                 **_as(load_env, viewer))),
            SINGLE_BUDGET, explain=False, reset=snapshot.restore)


@pytest.mark.parametrize('with_rule', [False, True], ids=['no rule', 'field rule'])
@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value, ProbeKind.WITHIN.value])
def test_a_single_update(load_env: LoadEnvironment, request: pytest.FixtureRequest, viewer: str,
                         with_rule: bool) -> None:
    """PATCH /objects/<id> - before and after judged, the block recomputed, the rule run"""
    if with_rule:
        request.getfixturevalue('field_rule')

    target: int = _unrelated_devices(load_env, _in_scope(load_env, viewer), 1)[0]
    snapshot = Snapshot(load_env.database, [target]).take()
    body: dict[str, Any] = {'fields': [{'name': DeviceField.SIZE.value, 'value': CHANGED_SIZE}]}
    measure(load_env, AREA, f"update one object{' + Field Rule' if with_rule else ''} - {viewer}",
            lambda: json_of(load_env.client.patch(f'/objects/{target}', json=body, **_as(load_env, viewer))),
            SINGLE_BUDGET, explain=False, reset=snapshot.restore)


@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value, ProbeKind.WITHIN.value])
def test_a_single_delete(load_env: LoadEnvironment, viewer: str) -> None:
    """DELETE /objects/<id> - the stored state judged; the object put back after each run"""
    target: int = _unrelated_devices(load_env, _in_scope(load_env, viewer), 1)[0]
    snapshot = Snapshot(load_env.database, [target]).take()
    measure(load_env, AREA, f'delete one object - {viewer}',
            lambda: json_of(load_env.client.delete(f'/objects/{target}', **_as(load_env, viewer))),
            SINGLE_BUDGET, explain=False, reset=snapshot.restore)

# ----------------------------------------------------- BULK WRITES -------------------------------------------------- #

@pytest.mark.parametrize('with_rule', [False, True], ids=['no rule', 'field rule'])
@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value])
def test_a_bulk_patch(load_env: LoadEnvironment, request: pytest.FixtureRequest, viewer: str,
                      with_rule: bool) -> None:
    """PATCH /objects/ on up to the tier's bulk size (5,000; 500 at smoke) in the viewer's scope - all or nothing"""
    if with_rule:
        request.getfixturevalue('field_rule')

    targets: list[int] = _unrelated_devices(load_env, _in_scope(load_env, viewer), load_env.tier.bulk_targets)
    snapshot = Snapshot(load_env.database, targets).take()
    body: dict[str, Any] = {'fields': [{'name': DeviceField.SIZE.value, 'value': CHANGED_SIZE}]}
    result, _ = measure(
        load_env, AREA, f"bulk PATCH{' + Field Rule' if with_rule else ''} - {viewer}",
        lambda: json_of(load_env.client.patch('/objects/', json=body, query_string={'objectIDs': targets},
                                              **_as(load_env, viewer))),
        BULK_BUDGET, explain=False, reset=snapshot.restore, runs=1, warm_up=False)
    result.counts['objects'] = len(targets)


@pytest.mark.parametrize('viewer', [ADMIN, ProbeKind.FIELD.value])
def test_an_import(load_env: LoadEnvironment, viewer: str) -> None:
    """POST /import/object/ of the tier's rows (10,000; 1,000 at smoke) as new devices (CSV) - every row a create"""
    rows: int = load_env.tier.import_rows
    body: bytes = (f'{DeviceField.NAME.value},{DeviceField.SIZE.value}\n'.encode()
                   + b''.join(f'imported-{row},{IN_SCOPE_SIZE}\n'.encode() for row in range(rows)))
    snapshot = Snapshot(load_env.database, []).take()

    def _import() -> Any:
        form: dict[str, Any] = {'file': (BytesIO(body), 'load.csv'), 'file_format': 'csv',
                                'parser_config': json.dumps({}),
                                'importer_config': json.dumps({'type_id': DEVICE_TYPE_IDS[0], 'mapping': [
                                    {'name': DeviceField.NAME.value, 'value': 0, 'type': 'field'},
                                    {'name': DeviceField.SIZE.value, 'value': 1, 'type': 'field'}]})}
        return json_of(load_env.client.post('/import/object/', data=form, content_type='multipart/form-data',
                                            **_as(load_env, viewer)))

    result, answer = measure(load_env, AREA, f'import {rows} objects - {viewer}', _import, IMPORT_BUDGET,
                             explain=False, reset=snapshot.restore, runs=1, warm_up=False)
    result.counts['rows'] = rows

    assert answer['success_imports'] == rows, answer.get('failed_imports', [])[:1]

# ------------------------------------------------------ CASCADES ---------------------------------------------------- #

def _check_blocks(env: LoadEnvironment, object_ids: list[int]) -> None:
    """The stored blocks equal a fresh computation - the cascade kept them current"""
    assert refresh_scope_blocks(env.dbm, env.name, object_ids) == 0


def _moved_location(env: LoadEnvironment) -> tuple[int, int, list[int]]:
    """The highest location below the top level (breadth first) with at most 10,000 objects below it: its id, its
    parent node, those objects - moving it to the top level changes every chain below it"""
    for location_id in env.dataset.layout.locations.ids:
        node: dict[str, Any] = env.database[CmdbLocation.COLLECTION].find_one({'object_id': location_id})

        if node['parent'] == ROOT_NODE_ID:
            continue

        below: list[int] = [document['public_id'] for document in _objects(env).find(
            {'_scope.locations': location_id}, {'public_id': 1})]

        if len(below) <= CASCADE_LIMIT:
            return location_id, node['parent'], below

    raise AssertionError('no location with few enough objects below it')


def test_a_location_move(load_env: LoadEnvironment) -> None:
    """PATCH /locations/<id>/parent to the top level - every object below gets its new chain; moved back after"""
    location_id, parent, below = _moved_location(load_env)

    def _move(target: int) -> Any:
        return json_of(load_env.client.patch(f'/locations/{location_id}/parent', json={'parent': target}))

    result, _ = measure(load_env, AREA, 'move a location (objects below)', lambda: _move(ROOT_NODE_ID),
                        CASCADE_BUDGET, explain=False, runs=HEAVY_RUNS, warm_up=False, reset=lambda: _move(parent))
    result.counts['objects below'] = len(below)

    _move(ROOT_NODE_ID)
    moved: dict[str, Any] = _objects(load_env).find_one({'public_id': below[-1]})
    _check_blocks(load_env, below)
    _move(parent)
    _check_blocks(load_env, below)

    # A location node's id is its location object's id + 1; the moved chain no longer names the old parent's object
    assert location_id in moved['_scope']['locations']
    assert parent - 1 not in moved['_scope']['locations']


def test_a_supernet_cleared(load_env: LoadEnvironment) -> None:
    """A subnet leaves its supernet - every device in it loses the supernet; put back after"""
    subnet: int = load_env.dataset.layout.subnets.first
    supernet: int = load_env.dataset.layout.supernets.first
    devices: list[int] = [document['public_id'] for document in _objects(load_env).find(
        {'_scope.networks': subnet}, {'public_id': 1})]

    def _set(value: int | None) -> Any:
        return json_of(load_env.client.patch(f'/objects/{subnet}', json={'fields': [
            {'name': SubnetField.PARENT_SUPERNET.value, 'value': value}]}))

    result, _ = measure(load_env, AREA, "clear a subnet's supernet (devices in it)", lambda: _set(None),
                        CASCADE_BUDGET, explain=False, runs=HEAVY_RUNS, warm_up=False,
                        reset=lambda: _set(supernet))
    result.counts['devices'] = len(devices)

    _check_blocks(load_env, devices)


def test_an_object_relation_written(load_env: LoadEnvironment) -> None:
    """POST /object_relations/ from the anchor - both ends' blocks refreshed; deleted through the route after"""
    anchor: int = load_env.dataset.layout.devices.first
    child: int = _unrelated_devices(load_env, {}, 1)[0]
    created: list[int] = []
    body: dict[str, Any] = {'relation_id': LINKS_RELATION_ID, 'relation_parent_id': anchor,
                            'relation_parent_type_id': device_type_of(load_env.dataset.layout, anchor),
                            'relation_child_id': child,
                            'relation_child_type_id': device_type_of(load_env.dataset.layout, child),
                            'field_values': []}

    def _create() -> Any:
        answer: Any = json_of(load_env.client.post('/object_relations/', json=body))
        created.append(answer['result_id'])
        return answer

    def _delete() -> None:
        json_of(load_env.client.delete(f'/object_relations/{created.pop()}'))

    measure(load_env, AREA, 'write an object relation (anchor)', _create, SINGLE_BUDGET, explain=False,
            reset=_delete)

    _check_blocks(load_env, [anchor, child])
