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
Integration tests for cmdb.database.updater.versions.updater_20261201 against a real MongoDB

A database from before the access rules - Types with an activated, a switched-off and no ``acl`` - runs the type ACL
migration (``updater_20261125``) and then this update, in their date order: the migration still reads the blocks and
stores the access rules they translate to, then every block is gone while the rules stay: the reader keeps the
activated Type, a group no rule names holds nothing, the administrators everything; the migration report keeps the translated block; a second run writes nothing. A database without a block - a fresh one -
is only stamped
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261125 import Update20261125
from cmdb.database.updater.versions.updater_20261201 import Update20261201
from cmdb.framework.access_engine import build_grants
from cmdb.models.access_model import ScopeOperation
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261201'
TYPES: str = 'framework.types'
GROUPS: str = 'management.groups'
ROLES: str = 'access.scopeRoles'
ASSIGNMENTS: str = 'access.assignments'
REPORT: str = 'access.migrationReport'
COUNTERS: str = 'framework.counter'
ADMIN_GROUP_ID: int = 1
READER_GROUP_ID: int = 2
# A group no stored rule names
UNNAMED_GROUP_ID: int = 3
LOCKED_TYPE_ID: int = 51
OFF_TYPE_ID: int = 52
BARE_TYPE_ID: int = 53
ACTIVATED_ACL: dict[str, Any] = {'activated': True, 'groups': {'includes': {str(READER_GROUP_ID): ['READ']}}}
SWITCHED_OFF_ACL: dict[str, Any] = {'activated': False, 'groups': {'includes': {}}}
SEEDED_TYPES: list[dict[str, Any]] = [
    {'public_id': LOCKED_TYPE_ID, 'name': 'locked', 'acl': ACTIVATED_ACL},
    {'public_id': OFF_TYPE_ID, 'name': 'off', 'acl': SWITCHED_OFF_ACL},
    {'public_id': BARE_TYPE_ID, 'name': 'bare'},
]


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """A database from before the access rules; dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    database = client[name]
    database[TYPES].insert_many([dict(document) for document in SEEDED_TYPES])
    database[GROUPS].insert_many([{'public_id': group_id, 'name': f'group-{group_id}'}
                                  for group_id in (ADMIN_GROUP_ID, READER_GROUP_ID)])
    database[COUNTERS].insert_many([{'_id': ROLES, 'counter': 0}, {'_id': ASSIGNMENTS, 'counter': 0}])

    yield name, database

    client.drop_database(name)


def _stored(database: Any, collection: str) -> list[dict[str, Any]]:
    """A collection without _id, ascending by public_id"""
    return list(database[collection].find({}, {'_id': 0}).sort('public_id', 1))


def test_the_migration_reads_the_blocks_then_they_are_removed(database_manager: MongoDatabaseManager,
                                                              scratch: tuple[str, Any]) -> None:
    """In date order: the rules translated, then no Type carries a block; the rules and the report stay"""
    name, database = scratch

    Update20261125(database_manager, name).start_update()
    Update20261201(database_manager, name).start_update()

    assert all('acl' not in document for document in _stored(database, TYPES))
    assignments, roles = _stored(database, ASSIGNMENTS), _stored(database, ROLES)
    reader = build_grants(assignments, roles, [READER_GROUP_ID])
    unnamed = build_grants(assignments, roles, [UNNAMED_GROUP_ID])
    administrators = build_grants(assignments, roles, [ADMIN_GROUP_ID])
    assert reader.allows(ScopeOperation.VIEW, LOCKED_TYPE_ID)
    assert not any(unnamed.allows(ScopeOperation.VIEW, type_id) for type_id in (LOCKED_TYPE_ID, OFF_TYPE_ID,
                                                                                 BARE_TYPE_ID))
    assert all(administrators.allows(ScopeOperation.VIEW, type_id) for type_id in (LOCKED_TYPE_ID, OFF_TYPE_ID,
                                                                                   BARE_TYPE_ID))
    assert str(ACTIVATED_ACL) in str(database[REPORT].find_one({}, {'_id': 0}))


def test_a_second_run_writes_nothing(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Re-run safe"""
    name, database = scratch
    Update20261201(database_manager, name).start_update()
    after: list[dict[str, Any]] = _stored(database, TYPES)

    Update20261201(database_manager, name).start_update()

    assert _stored(database, TYPES) == after
    assert all('acl' not in document for document in after)


def test_a_database_without_a_block_is_only_stamped(database_manager: MongoDatabaseManager,
                                                    scratch: tuple[str, Any]) -> None:
    """The Types untouched - a fresh database changes nothing but the version"""
    name, database = scratch
    database[TYPES].update_many({}, {'$unset': {'acl': ''}})
    before: list[dict[str, Any]] = _stored(database, TYPES)

    Update20261201(database_manager, name).start_update()

    assert _stored(database, TYPES) == before
