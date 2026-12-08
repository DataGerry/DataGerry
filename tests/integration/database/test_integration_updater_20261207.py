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
Integration tests for cmdb.database.updater.versions.updater_20261207 against a real MongoDB

A scratch database as an existing install holds it after a boot: the binary predecessor ``name`` beside the declared
indexes (the case-insensitive successor among them) and field classes carrying a label. Pinned: every label is gone, the
names untouched, the predecessor dropped and the successor kept, a second run changes nothing - and afterwards a name
differing only in case is a duplicate key
"""
from typing import Any, Iterator

import pytest
from pymongo import IndexModel
from pymongo.errors import DuplicateKeyError

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261207 import Update20261207
from cmdb.models.access_model import FIELD_CLASS_NAME_INDEX_NAME, CmdbFieldClass
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261207'
PREDECESSOR_NAME: str = 'name'
PREDECESSOR: IndexModel = IndexModel([('name', 1)], name=PREDECESSOR_NAME, unique=True)
STORED: list[dict[str, Any]] = [
    {'public_id': 1, 'name': 'compliance', 'label': 'Compliance', 'description': 'Auditors only'},
    {'public_id': 2, 'name': 'finance', 'label': 'Finance', 'description': ''},
    {'public_id': 3, 'name': 'hr', 'description': ''},
]
EXPECTED: list[dict[str, Any]] = [
    {'public_id': 1, 'name': 'compliance', 'description': 'Auditors only'},
    {'public_id': 2, 'name': 'finance', 'description': ''},
    {'public_id': 3, 'name': 'hr', 'description': ''},
]


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The field classes collection of an existing install; the scratch database dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    collection = client[name][CmdbFieldClass.COLLECTION]
    collection.create_indexes([PREDECESSOR, *CmdbFieldClass.get_index_keys()])
    collection.insert_many([dict(document) for document in STORED])

    yield name, collection

    client.drop_database(name)


def _stored(collection: Any) -> list[dict[str, Any]]:
    """The stored classes without their _id, in public_id order"""
    return list(collection.find({}, {'_id': 0}).sort('public_id', 1))


def test_every_label_is_removed_and_the_predecessor_dropped(database_manager: MongoDatabaseManager,
                                                            scratch: tuple[str, Any]) -> None:
    """Names and descriptions untouched; the successor index stays"""
    name, collection = scratch

    Update20261207(database_manager, name).start_update()

    assert _stored(collection) == EXPECTED
    indexes: set[str] = set(collection.index_information())
    assert PREDECESSOR_NAME not in indexes
    assert FIELD_CLASS_NAME_INDEX_NAME in indexes


def test_a_second_run_changes_nothing(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Re-run safe"""
    name, collection = scratch
    Update20261207(database_manager, name).start_update()

    Update20261207(database_manager, name).start_update()

    assert _stored(collection) == EXPECTED
    assert PREDECESSOR_NAME not in set(collection.index_information())


@pytest.mark.parametrize('spelling', ['COMPLIANCE', 'Compliance'], ids=['upper', 'title'])
def test_afterwards_a_name_differing_in_case_is_a_duplicate(database_manager: MongoDatabaseManager,
                                                            scratch: tuple[str, Any], spelling: str) -> None:
    """The successor compares regardless of case; another name is stored"""
    name, collection = scratch
    Update20261207(database_manager, name).start_update()

    with pytest.raises(DuplicateKeyError):
        collection.insert_one({'public_id': 4, 'name': spelling, 'description': ''})

    collection.insert_one({'public_id': 5, 'name': 'Compliance archive', 'description': ''})
    assert collection.count_documents({}) == len(STORED) + 1


def test_before_the_update_the_predecessor_held_the_case_apart(scratch: tuple[str, Any]) -> None:
    """Without the successor, the binary index alone took a second casing"""
    _, collection = scratch
    collection.drop_index(FIELD_CLASS_NAME_INDEX_NAME)

    collection.insert_one({'public_id': 4, 'name': 'COMPLIANCE', 'description': ''})

    assert collection.count_documents({}) == len(STORED) + 1
