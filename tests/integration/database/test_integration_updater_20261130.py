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
Integration tests for cmdb.database.updater.versions.updater_20261130 against a real MongoDB

Per-user type overrides stored before are regrouped one entry per Type, and the settings reader reads every override
from them; a second run writes nothing; a database without the section is only stamped
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261130 import Update20261130
from cmdb.framework.person_sync.sync_settings import settings_from_document

SCRATCH_SUFFIX: str = '-updater-20261130'
SETTINGS: str = 'settings.conf'
SECTION_ID: str = 'person_sync'
SERVERS, DESKS = 41, 42
PER_USER: list[dict[str, int]] = [{'user_id': 5, 'type_id': DESKS}, {'user_id': 2, 'type_id': SERVERS},
                                  {'user_id': 3, 'type_id': DESKS}]


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """A database holding per-user overrides, dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    client[name][SETTINGS].insert_one({'_id': SECTION_ID, 'users': {'active': True, 'default_type_id': 40,
                                                                    'type_overrides': PER_USER}})

    yield name, client[name]

    client.drop_database(name)


def _section(database: Any) -> dict[str, Any]:
    """The stored section"""
    return database[SETTINGS].find_one({'_id': SECTION_ID})


def test_the_overrides_are_regrouped_and_read_whole(database_manager: MongoDatabaseManager,
                                                    scratch: tuple[str, Any]) -> None:
    """One entry per Type; every user keeps its Type; the rest of the section untouched; a second run writes nothing"""
    name, database = scratch

    Update20261130(database_manager, name).start_update()
    after: dict[str, Any] = _section(database)
    Update20261130(database_manager, name).start_update()

    assert after['users']['type_overrides'] == [{'type_id': SERVERS, 'user_ids': [2]},
                                                {'type_id': DESKS, 'user_ids': [3, 5]}]
    assert after['users']['default_type_id'] == 40 and after['users']['active'] is True
    assert settings_from_document(after).users.type_overrides == {2: SERVERS, 3: DESKS, 5: DESKS}
    assert _section(database) == after


def test_a_database_without_the_section_is_only_stamped(database_manager: MongoDatabaseManager,
                                                        scratch: tuple[str, Any]) -> None:
    """Nothing created"""
    name, database = scratch
    database[SETTINGS].delete_many({})

    Update20261130(database_manager, name).start_update()

    assert database[SETTINGS].find_one({'_id': SECTION_ID}) is None
