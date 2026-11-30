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
The access administration at volume: 100 user groups, 300 assignments

The assignment simulation for every scope kind (and against a stored assignment), both explain routes (one user on one
object; every group on one object - whose cost grows with the groups), the change history list and
its export (100,000 entries; 10,000 at smoke), the access writes the safeguards and the history judge against every
group (an assignment, a scope role, a Field Rule, a field's protection), and the ``_scope`` migration
(``updater_20261128``) over the whole database - once over current blocks, once as the backfill
"""
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest

from cmdb.interface.rest_api.routes.access_routes.access_route_constants import ASSIGNMENT_CONFIRM_WORD, CONFIRM_PARAM
from cmdb.database.updater.versions.updater_20261128 import Update20261128
from cmdb.models.access_model import CmdbAccessAssignment, CmdbAccessHistory, CmdbScopeRole
from cmdb.models.object_model import CmdbObject

from tests.load.load_generator import (
    BASE_TIME,
    DEVICE_TYPE_IDS,
    FIRST_LOAD_GROUP_ID,
    LOAD_GROUP_COUNT,
    ROLE_IDS,
    DeviceField,
    LoadRole,
    ProbeKind,
    probe_group_ids,
    probe_scopes,
)
from tests.load.load_scenarios import LoadEnvironment, json_of, measure

pytestmark = pytest.mark.load

AREA: str = 'administration'
HISTORY_BATCH: int = 10_000
HISTORY_PAGE: int = 50
SIMULATE_BUDGET: float = 5.0
EXPLAIN_BUDGET: float = 1.0
HISTORY_LIST_BUDGET: float = 1.0
HISTORY_EXPORT_BUDGET: float = 60.0
ADMIN_WRITE_BUDGET: float = 2.0
MIGRATION_BUDGET: float = 60.0
HEAVY_RUNS: int = 2
EXPORT_FORMATS: list[str] = ['json', 'csv']
FILLER_GROUP: int = FIRST_LOAD_GROUP_ID + LOAD_GROUP_COUNT - 1
SCOPE_BLOCK: str = '_scope'


def _history_entry(public_id: int) -> dict[str, Any]:
    """One stored change history entry - an assignment update of a load group"""
    group_id: int = FIRST_LOAD_GROUP_ID + public_id % LOAD_GROUP_COUNT
    before: dict[str, Any] = {'public_id': public_id, 'group_id': group_id, 'role_id': 2, 'scope': '*',
                              'description': ''}

    return {'public_id': public_id, 'time': BASE_TIME + timedelta(seconds=public_id), 'user_id': 1,
            'user_name': 'admin', 'action': 'update', 'kind': 'assignment', 'document_id': public_id,
            'before': before, 'after': {**before, 'description': f'load {public_id}'}, 'changed': ['description'],
            'comment': None, 'group_ids': [group_id], 'source': 'route'}


@pytest.fixture(scope='module', name='history')
def fixture_history(load_env: LoadEnvironment) -> Iterator[int]:
    """The tier's change history entries (100,000; 10,000 at smoke) beside the run's own; removed after"""
    collection = load_env.database[CmdbAccessHistory.COLLECTION]
    highest: dict[str, Any] | None = collection.find_one({}, sort=[('public_id', -1)])
    first: int = (highest['public_id'] if highest else 0) + 1

    entries: int = load_env.tier.history_entries

    for start in range(first, first + entries, HISTORY_BATCH):
        collection.insert_many([_history_entry(public_id)
                                for public_id in range(start, min(start + HISTORY_BATCH, first + entries))])

    load_env.dbm.update_public_id_counter(CmdbAccessHistory.COLLECTION, load_env.name, first + entries - 1)

    yield first

    collection.delete_many({'public_id': {'$gte': first, '$lt': first + entries}})

# ----------------------------------------------------- SIMULATION --------------------------------------------------- #

@pytest.mark.parametrize('kind', list(ProbeKind), ids=[kind.value for kind in ProbeKind])
def test_the_simulation(load_env: LoadEnvironment, kind: ProbeKind) -> None:
    """POST /access/assignments/simulate - what a new assignment of each scope kind would reach"""
    body: dict[str, Any] = {'group_id': FILLER_GROUP, 'role_id': ROLE_IDS[LoadRole.DEVICE_EDIT],
                            'scope': probe_scopes(load_env.dataset.layout)[kind]}
    result, answer = measure(load_env, AREA, f'simulate an assignment - {kind.value}',
                             lambda: json_of(load_env.client.post('/access/assignments/simulate', json=body)),
                             SIMULATE_BUDGET)
    result.counts['reached'] = answer['result']['total']

    assert not result.plan.collection_scan or kind == ProbeKind.UNCONDITIONAL, result.plan


def test_the_simulation_against_a_stored_assignment(load_env: LoadEnvironment) -> None:
    """With ``assignment_id``: gained and lost counted against the stored scope"""
    group_id: int = probe_group_ids()[ProbeKind.WITHIN]
    stored: dict[str, Any] = load_env.database[CmdbAccessAssignment.COLLECTION].find_one({'group_id': group_id})
    body: dict[str, Any] = {'group_id': group_id, 'role_id': stored['role_id'], 'assignment_id': stored['public_id'],
                            'scope': probe_scopes(load_env.dataset.layout)[ProbeKind.MIXED]}
    result, answer = measure(load_env, AREA, 'simulate a change (gained / lost)',
                             lambda: json_of(load_env.client.post('/access/assignments/simulate', json=body)),
                             SIMULATE_BUDGET)
    result.counts['lost'] = answer['result']['lost']['count']

# ------------------------------------------------------- EXPLAIN ---------------------------------------------------- #

@pytest.mark.parametrize('kind', list(ProbeKind), ids=[kind.value for kind in ProbeKind])
def test_the_explain_of_a_user(load_env: LoadEnvironment, kind: ProbeKind) -> None:
    """GET /access/explain - one user's operations on one device, every condition marked"""
    user_id: int = load_env.dataset.probe_users[kind].public_id
    device: int = load_env.dataset.layout.devices.first
    measure(load_env, AREA, f'explain a user on an object - {kind.value}',
            lambda: json_of(load_env.client.get('/access/explain',
                                                query_string={'user_id': user_id, 'object_id': device})),
            EXPLAIN_BUDGET, explain=False)


def test_the_explain_of_an_object(load_env: LoadEnvironment) -> None:
    """GET /access/objects/<id>/explain - every group's operations on one device (100 groups)"""
    device: int = load_env.dataset.layout.devices.first
    result, answer = measure(load_env, AREA, 'explain an object (every group)',
                             lambda: json_of(load_env.client.get(f'/access/objects/{device}/explain')),
                             EXPLAIN_BUDGET, explain=False)
    result.counts['groups'] = len(answer['result'].get('groups', []))

# ------------------------------------------------------- HISTORY ---------------------------------------------------- #

@pytest.mark.parametrize('query', [{}, {'group_id': FIRST_LOAD_GROUP_ID}, {'kind': 'assignment'}],
                         ids=['newest', 'one group', 'one kind'])
def test_the_history_list(load_env: LoadEnvironment, history: int, query: dict[str, Any]) -> None:
    """GET /access/history - one page of the seeded entries"""
    label: str = ', '.join(f'{key}={value}' for key, value in query.items()) or 'newest'
    result, response = measure(
        load_env, AREA, f'history list ({label})',
        lambda: load_env.client.get('/access/history', query_string={'limit': HISTORY_PAGE, **query}),
        HISTORY_LIST_BUDGET, explain=False)
    json_of(response)
    result.counts['total'] = int(response.headers['X-Total-Count'])

    assert history > 0


@pytest.mark.parametrize('export_format', EXPORT_FORMATS)
def test_the_history_export(load_env: LoadEnvironment, history: int, export_format: str) -> None:
    """GET /access/history/export - every seeded entry (the standard tier: the export's cap of 100,000)"""
    result, response = measure(
        load_env, AREA, f'history export ({export_format}, {load_env.tier.history_entries} seeded)',
        lambda: load_env.client.get('/access/history/export', query_string={'format': export_format}),
        HISTORY_EXPORT_BUDGET, explain=False, runs=HEAVY_RUNS, warm_up=False)
    result.counts['bytes'] = len(response.get_data())

    assert response.status_code == 200 and history > 0

# ---------------------------------------------------- ACCESS WRITES ------------------------------------------------- #

def test_an_assignment_written(load_env: LoadEnvironment) -> None:
    """POST /access/assignments - the lock / open safeguards judged over every group; deleted after"""
    created: list[int] = []
    body: dict[str, Any] = {'group_id': FILLER_GROUP, 'role_id': ROLE_IDS[LoadRole.DEVICE_EDIT],
                            'scope': [{'field': DeviceField.SIZE.value, 'op': 'gte', 'value': 1}]}

    def _create() -> Any:
        answer: Any = json_of(load_env.client.post('/access/assignments', json=body))
        created.append(answer['result_id'])
        return answer

    measure(load_env, AREA, 'create an assignment', _create, ADMIN_WRITE_BUDGET, explain=False,
            reset=lambda: json_of(load_env.client.delete(f'/access/assignments/{created.pop()}',
                                                         query_string={CONFIRM_PARAM: ASSIGNMENT_CONFIRM_WORD})))


def test_a_scope_role_updated(load_env: LoadEnvironment) -> None:
    """PUT /access/scope_roles/<id> on the role 94 groups hold - the safeguards over every holder"""
    role_id: int = ROLE_IDS[LoadRole.DEVICE_VIEW]
    stored: dict[str, Any] = load_env.database[CmdbScopeRole.COLLECTION].find_one({'public_id': role_id})
    measure(load_env, AREA, 'update a widely held scope role',
            lambda: json_of(load_env.client.put(f'/access/scope_roles/{role_id}',
                                                json={'description': 'load'})),
            ADMIN_WRITE_BUDGET, explain=False,
            reset=lambda: json_of(load_env.client.put(f'/access/scope_roles/{role_id}',
                                                      json={'description': stored['description']})))


def test_a_field_rule_written(load_env: LoadEnvironment) -> None:
    """POST /access/field_rules on every device Type - the concerned groups read for the history; deleted after"""
    created: list[int] = []
    body: dict[str, Any] = {'name': 'load-admin-rule', 'description': '', 'types': DEVICE_TYPE_IDS,
                            'when': {'changed': [DeviceField.STATUS.value]},
                            'set': {DeviceField.REVIEWED.value: '${now}'}}

    def _create() -> Any:
        answer: Any = json_of(load_env.client.post('/access/field_rules', json=body))
        created.append(answer['result_id'])
        return answer

    measure(load_env, AREA, 'create a Field Rule', _create, ADMIN_WRITE_BUDGET, explain=False,
            reset=lambda: json_of(load_env.client.delete(f'/access/field_rules/{created.pop()}')))


def test_a_field_protection_changed(load_env: LoadEnvironment) -> None:
    """PUT /access/field_protection - a device field's audit flag, toggled back after"""
    def _flag(value: bool) -> Any:
        return json_of(load_env.client.put('/access/field_protection', json={
            'source': 'type', 'source_id': DEVICE_TYPE_IDS[0], 'name': DeviceField.STATUS.value,
            'audit_relevant': value}))

    measure(load_env, AREA, "change a field's protection", lambda: _flag(True), ADMIN_WRITE_BUDGET, explain=False,
            reset=lambda: _flag(False))

# ------------------------------------------------------ MIGRATION --------------------------------------------------- #

def _migrate(env: LoadEnvironment) -> None:
    """The ``_scope`` backfill update over the whole load database"""
    Update20261128(env.dbm, env.name).start_update()


def test_the_scope_migration_over_current_blocks(load_env: LoadEnvironment) -> None:
    """Re-run safe: every block read and computed, none written"""
    result, _ = measure(load_env, AREA, '_scope migration (blocks current)', lambda: _migrate(load_env),
                        MIGRATION_BUDGET, explain=False, runs=1, warm_up=False)
    result.counts['objects'] = load_env.tier.objects


def test_the_scope_migration_as_backfill(load_env: LoadEnvironment) -> None:
    """Every block removed first (not timed): the update writes all of them again"""
    objects = load_env.database[CmdbObject.COLLECTION]

    def _strip() -> None:
        objects.update_many({}, {'$unset': {SCOPE_BLOCK: ''}})

    _strip()
    result, _ = measure(load_env, AREA, '_scope migration (backfill)', lambda: _migrate(load_env), MIGRATION_BUDGET,
                        explain=False, runs=1, warm_up=False, reset=_strip)
    _migrate(load_env)
    result.counts['objects'] = load_env.tier.objects

    assert objects.count_documents({SCOPE_BLOCK: {'$exists': False}}) == 0
