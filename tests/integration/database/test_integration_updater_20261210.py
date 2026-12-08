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
Integration tests for cmdb.database.updater.versions.updater_20261210 against a real MongoDB

A scratch database: three Types (a person Type, a server Type with objects, a router Type a role names), a role on the
router, assignments for a user group and the administrator group, active webhooks owned by an administrator and by a
user, an inactive webhook of that user. Pinned: the formerly open Types are logged person first with their counts, the
administrator group's assignment and the user's active webhook - nothing is changed, a second run logs the same. A role
on every Type leaves no Type to log
"""
import logging
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions import updater_20261210 as module
from cmdb.database.updater.versions.updater_20261210 import Update20261210
from cmdb.database.updater.versions.updater_20261210 import (
    ADMIN_GROUP_ID,
    ASSIGNMENT_COLLECTION,
    OBJECT_COLLECTION,
    ROLE_COLLECTION,
    TYPE_COLLECTION,
    USER_COLLECTION,
    WEBHOOK_COLLECTION,
)
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261210'
PERSON_TYPE, SERVER_TYPE, ROUTER_TYPE = 5, 6, 7
ROLE_ID: int = 10
USER_GROUP: int = 2
ADMIN_ASSIGNMENT, USER_ASSIGNMENT = 21, 22
ADMIN_USER, PLAIN_USER = 31, 32
ADMIN_WEBHOOK, USER_WEBHOOK, INACTIVE_WEBHOOK = 41, 42, 43
SERVER_OBJECTS: int = 3
COLLECTIONS: tuple[str, ...] = (TYPE_COLLECTION, OBJECT_COLLECTION, ROLE_COLLECTION, ASSIGNMENT_COLLECTION,
                                WEBHOOK_COLLECTION, USER_COLLECTION)


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The Types, objects, role, assignments, users and webhooks; dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    database = client[name]
    database[TYPE_COLLECTION].insert_many([
        {'public_id': PERSON_TYPE, 'label': 'People', 'special_type': 'PERSON'},
        {'public_id': SERVER_TYPE, 'label': 'Servers'}, {'public_id': ROUTER_TYPE, 'label': 'Routers'}])
    database[OBJECT_COLLECTION].insert_many([{'public_id': 100 + index, 'type_id': SERVER_TYPE}
                                                 for index in range(SERVER_OBJECTS)])
    database[ROLE_COLLECTION].insert_one({'public_id': ROLE_ID, 'types': [ROUTER_TYPE]})
    database[ASSIGNMENT_COLLECTION].insert_many([
        {'public_id': ADMIN_ASSIGNMENT, 'group_id': ADMIN_GROUP_ID, 'role_id': ROLE_ID, 'scope': '*'},
        {'public_id': USER_ASSIGNMENT, 'group_id': USER_GROUP, 'role_id': ROLE_ID, 'scope': '*'}])
    database[USER_COLLECTION].insert_many([{'public_id': ADMIN_USER, 'group_ids': [ADMIN_GROUP_ID, USER_GROUP]},
                                               {'public_id': PLAIN_USER, 'group_ids': [USER_GROUP]}])
    database[WEBHOOK_COLLECTION].insert_many([
        {'public_id': ADMIN_WEBHOOK, 'active': True, 'owner_id': ADMIN_USER},
        {'public_id': USER_WEBHOOK, 'active': True, 'owner_id': PLAIN_USER},
        {'public_id': INACTIVE_WEBHOOK, 'active': False, 'owner_id': PLAIN_USER}])

    yield name, database

    client.drop_database(name)


def _logged(database_manager: MongoDatabaseManager, name: str, caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings of one run"""
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        Update20261210(database_manager, name).start_update()

    return [record.getMessage() for record in caplog.records]


def _snapshot(database: Any) -> dict[str, list[dict[str, Any]]]:
    """Every document of the collections the update reads"""
    return {collection: list(database[collection].find({}, {'_id': 0})) for collection in COLLECTIONS}


def test_everything_concerned_is_logged_and_nothing_changes(
        database_manager: MongoDatabaseManager, scratch: tuple[str, Any], caplog: pytest.LogCaptureFixture) -> None:
    """Person Type first, the server counted, the router left out; twice the same"""
    name, database = scratch
    before: dict[str, list[dict[str, Any]]] = _snapshot(database)

    first: list[str] = _logged(database_manager, name, caplog)

    assert len(first) == 3
    assert first[0].endswith(f"{PERSON_TYPE} 'People' [PERSON] (0 objects); "
                             f"{SERVER_TYPE} 'Servers' ({SERVER_OBJECTS} objects)")
    assert f'[{ADMIN_ASSIGNMENT}]' in first[1]
    assert f'[{USER_WEBHOOK}]' in first[2]
    assert _snapshot(database) == before
    assert _logged(database_manager, name, caplog) == first


def test_a_role_on_every_type_leaves_no_type_to_log(
        database_manager: MongoDatabaseManager, scratch: tuple[str, Any], caplog: pytest.LogCaptureFixture) -> None:
    """Only the assignment and the webhook remain"""
    name, database = scratch
    database[ROLE_COLLECTION].update_one({'public_id': ROLE_ID}, {'$set': {'types': '*'}})

    logged: list[str] = _logged(database_manager, name, caplog)

    assert len(logged) == 2
    assert not any('Deny by default' in message for message in logged)
