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
The paths that judge records naming an object, at volume - and every Type restricted

A relation tab and its page, the location tree, the CI Explorer graph, a subnet's overview and an object's references
judge each record by the object it names (a conditionally held Type's objects read once per batch). Each is measured
for the administrator, a field-comparison viewer, a ``within`` viewer and the user in three probe groups.

**Every Type restricted**: a role on every Type (here the administrators') turns every viewer's denial into "every Type
but the granted ones" - the shape that once spelled out every Type and every object's Type id per check. The tabs,
the graph and a bulk PATCH of devices holding an owner (the selector restore asks "is anything hidden") are measured
under it, the bulk PATCH also with a Field Rule writing ``${user.person}`` into a reviewer selector. The role is stored
for those scenarios only.

Hard checks: every answer is a 200; a conditional viewer's object reads plan no ``COLLSCAN``. Not covered: the Rack
views (the load database holds no Rack)
"""
import json
from collections.abc import Iterator
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.models.access_model import ALL_TYPES, CmdbAccessAssignment, CmdbFieldRule, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model.object_relation_constants import RelationTabKey
from cmdb.models.user_model import CmdbUser

from tests.load.load_generator import DEVICE_TYPE_IDS, ROOT_NODE_ID, SIZE_THRESHOLD, DeviceField, ProbeKind
from tests.load.load_report import ScenarioResult
from tests.load.load_scenarios import LoadEnvironment, Snapshot, json_of, measure

pytestmark = pytest.mark.load

AREA: str = 'per-object reads'
WRITE_AREA: str = 'writes'
ADMIN: str = 'admin'
MULTI_GROUP: str = 'multi-group'
VIEWERS: list[str] = [ADMIN, ProbeKind.FIELD.value, ProbeKind.WITHIN.value, MULTI_GROUP]
RESTRICTED_NOTE: str = 'every Type restricted'
PAGE_SIZE: int = 50
READ_BUDGET: float = 2.0
BULK_BUDGET: float = 60.0
CHANGED_SIZE: int = 50
SIZE_THRESHOLD_MATCH: dict[str, Any] = {'fields': {'$elemMatch': {'name': DeviceField.SIZE.value,
                                                                  'value': {'$gte': SIZE_THRESHOLD}}}}
REVIEWER_RULE: dict[str, Any] = {'name': 'load-stamp-reviewer', 'description': '', 'types': DEVICE_TYPE_IDS,
                                 'when': {'changed': [DeviceField.SIZE.value]},
                                 'set': {DeviceField.REVIEWER.value: '${user.person}'}}


def _user(env: LoadEnvironment, viewer: str) -> CmdbUser | None:
    """The request user of a viewer; None for the administrator"""
    if viewer == ADMIN:
        return None

    if viewer == MULTI_GROUP:
        return env.dataset.multi_group_user

    return env.dataset.probe_users[ProbeKind(viewer)]


def _as(env: LoadEnvironment, viewer: str) -> dict[str, Any]:
    """The client keywords of a viewer"""
    return env.as_user(_user(env, viewer))


def _first_device(env: LoadEnvironment, viewer: str) -> int:
    """The anchor device (related to many) when the viewer reads it, else the first device it reads"""
    anchor: int = env.dataset.layout.devices.first

    if env.client.get(f'/objects/{anchor}', **_as(env, viewer)).status_code == HTTPStatus.OK:
        return anchor

    page: Any = json_of(env.client.get('/objects/', query_string={
        'filter': json.dumps({'type_id': {'$in': DEVICE_TYPE_IDS}}), 'sort': 'public_id', 'order': '1', 'limit': 1,
        'page': 1}, **_as(env, viewer)))

    return page['results'][0]['public_id']


def _indexed(viewer: str, result: ScenarioResult) -> None:
    """A conditional viewer's object reads are served by an index - the administrator's carry no access filter"""
    if viewer != ADMIN and result.plan is not None:
        assert not result.plan.collection_scan, result.plan


def _label(scenario: str, viewer: str, restricted: bool) -> str:
    """The report row's name"""
    return f"{scenario} - {viewer}{' (every Type restricted)' if restricted else ''}"


@pytest.fixture(name='every_type_restricted')
def fixture_every_type_restricted(load_env: LoadEnvironment) -> Iterator[None]:
    """A role on every Type for the administrators - stored directly, removed after"""
    roles = load_env.database[CmdbScopeRole.COLLECTION]
    assignments = load_env.database[CmdbAccessAssignment.COLLECTION]
    role_id: int = roles.find_one({}, sort=[('public_id', -1)])['public_id'] + 1
    assignment_id: int = assignments.find_one({}, sort=[('public_id', -1)])['public_id'] + 1
    roles.insert_one({'public_id': role_id, 'name': 'load: every Type', 'description': '', 'types': ALL_TYPES,
                      'operations': ['view'], 'write_regular_fields': False, 'field_classes': []})
    assignments.insert_one({'public_id': assignment_id, 'group_id': ADMIN_GROUP_ID, 'role_id': role_id,
                            'scope': '*', 'description': ''})

    yield

    assignments.delete_one({'public_id': assignment_id})
    roles.delete_one({'public_id': role_id})


@pytest.fixture(name='restriction')
def fixture_restriction(request: pytest.FixtureRequest) -> bool:
    """Whether the scenario runs with every Type restricted"""
    restricted: bool = request.param

    if restricted:
        request.getfixturevalue('every_type_restricted')

    return restricted


RESTRICTION = pytest.mark.parametrize('restriction', [False, True], ids=['as generated', 'every Type restricted'],
                                      indirect=True)

# ------------------------------------------------------- READS ------------------------------------------------------ #

@RESTRICTION
@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_relation_tabs_and_a_page(load_env: LoadEnvironment, viewer: str, restriction: bool) -> None:
    """GET /object_relations/tabs/<id> and the first page of its first tab - every counterpart judged"""
    target: int = _first_device(load_env, viewer)
    note: str = RESTRICTED_NOTE if restriction else ''
    response_result, response = measure(
        load_env, AREA, _label('relation tabs', viewer, restriction),
        lambda: load_env.client.get(f'/object_relations/tabs/{target}', **_as(load_env, viewer)), READ_BUDGET,
        note=note)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    _indexed(viewer, response_result)
    tabs: list[dict[str, Any]] = response.get_json()['results']

    if not tabs:
        return

    query: dict[str, Any] = {RelationTabKey.RELATION_ID.value: tabs[0][RelationTabKey.RELATION_ID.value],
                             RelationTabKey.ROLE.value: tabs[0][RelationTabKey.ROLE.value],
                             'limit': PAGE_SIZE, 'page': 1}
    page_result, page = measure(
        load_env, AREA, _label('relation tab page', viewer, restriction),
        lambda: load_env.client.get(f'/object_relations/tabs/{target}/instances', query_string=query,
                                    **_as(load_env, viewer)), READ_BUDGET, note=note)

    assert page.status_code == HTTPStatus.OK, page.get_json()
    _indexed(viewer, page_result)


@RESTRICTION
@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_ci_explorer_graph(load_env: LoadEnvironment, viewer: str, restriction: bool) -> None:
    """GET /ci_explorer/items around a device - its relations, location chain, networks and cables judged"""
    target: int = _first_device(load_env, viewer)
    response_result, response = measure(
        load_env, AREA, _label('CI Explorer graph', viewer, restriction),
        lambda: load_env.client.get('/ci_explorer/items', query_string={'target_id': target},
                                    **_as(load_env, viewer)), READ_BUDGET,
        note=RESTRICTED_NOTE if restriction else '')

    assert response.status_code == HTTPStatus.OK, response.get_json()
    _indexed(viewer, response_result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_location_tree(load_env: LoadEnvironment, viewer: str) -> None:
    """GET /locations/tree/roots, then the children of the root node - each node judged by its object"""
    roots_result, roots = measure(
        load_env, AREA, _label('location tree roots', viewer, False),
        lambda: load_env.client.get('/locations/tree/roots', **_as(load_env, viewer)), READ_BUDGET)

    assert roots.status_code == HTTPStatus.OK, roots.get_json()
    _indexed(viewer, roots_result)
    children_result, children = measure(
        load_env, AREA, _label('location tree children', viewer, False),
        lambda: load_env.client.get(f'/locations/tree/{ROOT_NODE_ID}/children', **_as(load_env, viewer)),
        READ_BUDGET)

    assert children.status_code == HTTPStatus.OK, children.get_json()
    _indexed(viewer, children_result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_a_subnet_overview(load_env: LoadEnvironment, viewer: str) -> None:
    """GET /ipam/subnet/overview/<id> - every carrier of an address judged"""
    subnet: int = load_env.dataset.layout.subnets.first
    response_result, response = measure(
        load_env, AREA, _label('subnet overview', viewer, False),
        lambda: load_env.client.get(f'/ipam/subnet/overview/{subnet}', **_as(load_env, viewer)), READ_BUDGET)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    _indexed(viewer, response_result)


@pytest.mark.parametrize('viewer', VIEWERS)
def test_the_references_of_a_subnet(load_env: LoadEnvironment, viewer: str) -> None:
    """GET /objects/references/<subnet> - the devices whose interface rows name it, judged per object"""
    subnet: int = load_env.dataset.layout.subnets.first
    response_result, response = measure(
        load_env, AREA, _label('references of a subnet', viewer, False),
        lambda: load_env.client.get(f'/objects/references/{subnet}', query_string={'limit': PAGE_SIZE, 'page': 1},
                                    **_as(load_env, viewer)), READ_BUDGET)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    _indexed(viewer, response_result)

# ------------------------------------------------------ WRITES ------------------------------------------------------ #

@pytest.fixture(name='reviewer_rule')
def fixture_reviewer_rule(load_env: LoadEnvironment) -> Iterator[int]:
    """A Field Rule on every device Type: a changed size makes the writer's person the reviewer; deleted after"""
    rule_id: int = json_of(load_env.client.post('/access/field_rules', json=REVIEWER_RULE))['result_id']

    yield rule_id

    json_of(load_env.client.delete(f'/access/field_rules/{rule_id}'))
    assert load_env.database[CmdbFieldRule.COLLECTION].count_documents({}) == 0


@pytest.mark.usefixtures('every_type_restricted')
@pytest.mark.parametrize('with_rule', [False, True], ids=['no rule', 'reviewer rule'])
def test_a_bulk_patch_with_every_type_restricted(load_env: LoadEnvironment, request: pytest.FixtureRequest,
                                                 with_rule: bool) -> None:
    """PATCH /objects/ on the field viewer's devices (each with an owner) - one "anything hidden" answer per request,
    and with the rule one person read per request"""
    if with_rule:
        request.getfixturevalue('reviewer_rule')

    viewer: str = ProbeKind.FIELD.value
    targets: list[int] = [document['public_id'] for document in load_env.database[CmdbObject.COLLECTION].find(
        {'type_id': {'$in': DEVICE_TYPE_IDS}, '_scope.related': [], **SIZE_THRESHOLD_MATCH}, {'public_id': 1},
        sort=[('public_id', 1)], limit=load_env.tier.bulk_targets)]
    snapshot = Snapshot(load_env.database, targets).take()
    body: dict[str, Any] = {'fields': [{'name': DeviceField.SIZE.value, 'value': CHANGED_SIZE}]}
    result, _ = measure(
        load_env, WRITE_AREA, _label(f"bulk PATCH{' + reviewer rule' if with_rule else ''}", viewer, True),
        lambda: json_of(load_env.client.patch('/objects/', json=body, query_string={'objectIDs': targets},
                                              **_as(load_env, viewer))),
        BULK_BUDGET, explain=False, reset=snapshot.restore, runs=1, warm_up=False, note=RESTRICTED_NOTE)
    result.counts['objects'] = len(targets)
