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
Integration tests for cmdb.database.updater.versions.updater_20261209 against a real MongoDB

A scratch database with assignments comparing reserved names: one whose role's Type has a field of that name, one on a
role over every Type, one whose role's Types carry no such field, and one comparing a plain Type field. Pinned: exactly
the first two are logged, nothing is changed, a second run logs the same
"""
import logging
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions import updater_20261209 as module
from cmdb.database.updater.versions.updater_20261209 import Update20261209
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.type_model import CmdbType
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261209'


def _assignment(public_id: int, role_id: int, field: str) -> dict[str, Any]:
    """An assignment comparing one name"""
    return {'public_id': public_id, 'group_id': 50, 'role_id': role_id, 'description': '',
            'scope': [{'field': field, 'op': 'exists'}]}


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The Types, roles and assignments; dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    database = client[name]
    database[CmdbType.COLLECTION].insert_many([
        {'public_id': 5, 'fields': [{'name': 'author_id', 'type': 'text'}, {'name': 'host', 'type': 'text'}]},
        {'public_id': 6, 'fields': [{'name': 'host', 'type': 'text'}]}])
    database[CmdbScopeRole.COLLECTION].insert_many([{'public_id': 10, 'types': [5]}, {'public_id': 11, 'types': '*'},
                                                    {'public_id': 12, 'types': [6]}])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        _assignment(1, 10, 'author_id'), _assignment(2, 11, 'author_id'), _assignment(3, 12, 'author_id'),
        _assignment(4, 10, 'host')])

    yield name, database

    client.drop_database(name)


def _logged(database_manager: MongoDatabaseManager, name: str, caplog: pytest.LogCaptureFixture) -> list[str]:
    """The warnings of one run"""
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        Update20261209(database_manager, name).start_update()

    return [record.getMessage() for record in caplog.records]


def test_exactly_the_shadowed_assignments_are_logged_and_nothing_changes(
        database_manager: MongoDatabaseManager, scratch: tuple[str, Any], caplog: pytest.LogCaptureFixture) -> None:
    """Its role's Type carries the field, or its role covers every Type - twice the same"""
    name, database = scratch
    before: list[dict[str, Any]] = list(database[CmdbAccessAssignment.COLLECTION].find({}, {'_id': 0}))

    first: list[str] = _logged(database_manager, name, caplog)

    assert [message.split(' compares ')[0] for message in first] == [
        '[updater_20261209] Assignment 1', '[updater_20261209] Assignment 2']
    assert list(database[CmdbAccessAssignment.COLLECTION].find({}, {'_id': 0})) == before
    assert _logged(database_manager, name, caplog) == first
