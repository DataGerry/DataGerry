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
Integration tests for cmdb.database.updater.versions.updater_20261203 against a real MongoDB

A scratch database as an existing install holds it after a boot: the multikey predecessor ``group_role_scope`` beside
the declared indexes (the partial successor among them) and assignments without a scope key. Pinned: every assignment
is stamped with the text the manager writes, the predecessor is gone and the successor stays, a second run changes
nothing - and afterwards an assignment whose scope shares a condition with a stored one is stored, while the same scope
spelled otherwise is refused
"""
from typing import Any, Iterator

import pytest
from pymongo import IndexModel
from pymongo.errors import DuplicateKeyError

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261203 import Update20261203
from cmdb.models.access_model import (
    ASSIGNMENT_SCOPE_KEY,
    ASSIGNMENT_UNIQUE_INDEX_NAME,
    CmdbAccessAssignment,
    assignment_scope_key,
)
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261203'
PREDECESSOR: IndexModel = IndexModel([('group_id', 1), ('role_id', 1), ('scope', 1)], name='group_role_scope',
                                     unique=True)
WITHIN: dict[str, Any] = {'within': 5}
ACTIVE: list[dict[str, Any]] = [WITHIN, {'field': 'status', 'op': 'equals', 'value': 'active'}]
PLANNED: list[dict[str, Any]] = [WITHIN, {'field': 'status', 'op': 'equals', 'value': 'planned'}]
STORED: list[dict[str, Any]] = [
    {'public_id': 1, 'group_id': 4, 'role_id': 9, 'scope': '*', 'description': ''},
    {'public_id': 2, 'group_id': 4, 'role_id': 9, 'scope': ACTIVE, 'description': ''},
]


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The assignments collection of an existing install; the scratch database dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    collection = client[name][CmdbAccessAssignment.COLLECTION]
    collection.create_indexes([PREDECESSOR, *CmdbAccessAssignment.get_index_keys()])
    collection.insert_many([dict(document) for document in STORED])

    yield name, collection

    client.drop_database(name)


def _keys(collection: Any) -> dict[int, Any]:
    """The stored scope key of each assignment"""
    return {document['public_id']: document.get(ASSIGNMENT_SCOPE_KEY) for document in collection.find()}


def test_every_assignment_is_stamped_and_the_predecessor_dropped(database_manager: MongoDatabaseManager,
                                                                 scratch: tuple[str, Any]) -> None:
    """The text the manager writes; the successor index stays"""
    name, collection = scratch

    Update20261203(database_manager, name).start_update()

    assert _keys(collection) == {1: '*', 2: assignment_scope_key(ACTIVE)}
    indexes: set[str] = set(collection.index_information())
    assert 'group_role_scope' not in indexes
    assert ASSIGNMENT_UNIQUE_INDEX_NAME in indexes


def test_a_second_run_changes_nothing(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Re-run safe"""
    name, collection = scratch
    Update20261203(database_manager, name).start_update()
    after: list[dict[str, Any]] = list(collection.find({}, {'_id': 0}).sort('public_id', 1))

    Update20261203(database_manager, name).start_update()

    assert list(collection.find({}, {'_id': 0}).sort('public_id', 1)) == after


def test_afterwards_scopes_sharing_a_condition_are_two_assignments(database_manager: MongoDatabaseManager,
                                                                   scratch: tuple[str, Any]) -> None:
    """The case the predecessor refused - and the same scope spelled otherwise is still one assignment"""
    name, collection = scratch
    Update20261203(database_manager, name).start_update()

    collection.insert_one({'public_id': 3, 'group_id': 4, 'role_id': 9, 'scope': PLANNED, 'description': '',
                           ASSIGNMENT_SCOPE_KEY: assignment_scope_key(PLANNED)})
    respelled: list[dict[str, Any]] = [WITHIN, {'value': 'active', 'op': 'equals', 'field': 'status'}]

    with pytest.raises(DuplicateKeyError):
        collection.insert_one({'public_id': 4, 'group_id': 4, 'role_id': 9, 'scope': respelled, 'description': '',
                               ASSIGNMENT_SCOPE_KEY: assignment_scope_key(respelled)})

    assert collection.count_documents({}) == 3


def test_before_the_update_the_predecessor_refused_the_case(scratch: tuple[str, Any]) -> None:
    """What the reported defect was: one shared condition was a duplicate key"""
    _, collection = scratch

    with pytest.raises(DuplicateKeyError):
        collection.insert_one({'public_id': 3, 'group_id': 4, 'role_id': 9, 'scope': PLANNED, 'description': ''})
