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
Integration tests for cmdb.database.updater.versions.updater_20261204 against a real MongoDB

A scratch database holding objects whose date fields the form stored as texts - top level and in a multi-data row -
next to one already holding a datetime and one holding a text naming no date. Pinned: the texts become the datetimes
they name, everything else stays as stored, and a second run writes nothing
"""
from datetime import datetime
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions import updater_20261204
from cmdb.database.updater.versions.updater_20261204 import Update20261204
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261204'
OBJECTS: str = 'framework.objects'
MIDNIGHT: datetime = datetime(2026, 11, 30)
STORED: list[dict[str, Any]] = [
    {'public_id': 1, 'type_id': 5, 'fields': [{'name': 'seen', 'type': 'date', 'value': '2026-11-30'},
                                              {'name': 'note', 'type': 'text', 'value': '2026-11-30'}]},
    {'public_id': 2, 'type_id': 5, 'fields': [], 'multi_data_sections': [
        {'section_id': 's', 'highest_id': 1,
         'values': [{'multi_data_id': 1, 'data': [{'name': 'at', 'type': 'date', 'value': '30.11.2026'}]}]}]},
    {'public_id': 3, 'type_id': 5, 'fields': [{'name': 'seen', 'type': 'date', 'value': MIDNIGHT}]},
    {'public_id': 4, 'type_id': 5, 'fields': [{'name': 'seen', 'type': 'date', 'value': 'soon'}]},
]


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The objects of an older version; the scratch database dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    collection = client[name][OBJECTS]
    collection.insert_many([dict(document) for document in STORED])

    yield name, collection

    client.drop_database(name)


def _values(collection: Any) -> dict[int, list[Any]]:
    """Every entry's value, by object"""
    result: dict[int, list[Any]] = {}

    for document in collection.find({}, {'_id': 0}).sort('public_id', 1):
        entries = list(document.get('fields') or [])

        for section in document.get('multi_data_sections') or []:
            for row in section['values']:
                entries += row['data']

        result[document['public_id']] = [entry['value'] for entry in entries]

    return result


def test_the_date_texts_become_datetimes(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Top level and in a row; the text field, the datetime and the non-date text stay"""
    name, collection = scratch

    Update20261204(database_manager, name).start_update()

    assert _values(collection) == {1: [MIDNIGHT, '2026-11-30'], 2: [MIDNIGHT], 3: [MIDNIGHT], 4: ['soon']}


def test_a_second_run_writes_nothing(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Re-run safe"""
    name, collection = scratch
    Update20261204(database_manager, name).start_update()
    after = list(collection.find({}, {'_id': 0}).sort('public_id', 1))

    Update20261204(database_manager, name).start_update()

    assert list(collection.find({}, {'_id': 0}).sort('public_id', 1)) == after


def test_the_writes_go_in_batches_and_a_partial_last_batch_is_sent(database_manager: MongoDatabaseManager,
                                                                   scratch: tuple[str, Any],
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """Two objects to convert, a batch of one: two round trips, both converted"""
    name, collection = scratch
    monkeypatch.setattr(updater_20261204, 'BATCH_SIZE', 1)
    sent: list[int] = []
    bulk_write = type(collection).bulk_write
    monkeypatch.setattr(type(collection), 'bulk_write',
                        lambda self, requests, **kwargs: (sent.append(len(requests)),
                                                          bulk_write(self, requests, **kwargs))[1])

    Update20261204(database_manager, name).start_update()

    assert sent == [1, 1]
    assert _values(collection)[1][0] == MIDNIGHT and _values(collection)[2] == [MIDNIGHT]
