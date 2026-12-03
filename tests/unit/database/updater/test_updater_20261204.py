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
Unit tests for cmdb.database.updater.versions.updater_20261204

The frozen literals and formats match the code; the conversion of one object - top level and multi-data rows, only
date texts naming a date; the run writes one $set per converted object and stamps the version; a failure is the
UpdaterException carrying the error
"""
from datetime import datetime
from typing import Any
from unittest.mock import MagicMock, call

import pytest
from pymongo import UpdateOne

from cmdb.database.updater.versions import updater_20261204 as module
from cmdb.database.updater.versions.updater_20261204 import Update20261204, converted_object, date_of
from cmdb.errors.updater import UpdaterException
from cmdb.framework.object_date_values import DATE_FORMATS, stored_date
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261204
MIDNIGHT: datetime = datetime(2026, 11, 30)


def test_the_frozen_literals_match_the_code() -> None:
    """The collection, the kind and the very formats the write path reads"""
    assert module.OBJECTS == CmdbObject.COLLECTION
    assert module.DATE_KIND == FieldType.DATE.value
    assert module.DATE_FORMATS == DATE_FORMATS


@pytest.mark.parametrize('text', ['2026-11-30', '30.11.2026', '2026-11-30T08:00:00', 'no date', ''],
                         ids=['form', 'german', 'iso', 'no-date', 'empty'])
def test_the_frozen_parse_is_the_writes(text: str) -> None:
    """A converted text is the value a write would store now"""
    expected: Any = stored_date(text)

    assert date_of(text) == (expected if isinstance(expected, datetime) else None)


def test_an_object_converts_its_date_texts_top_level_and_in_rows() -> None:
    """Only date rows holding a date text; a text row and an unparseable date stay"""
    document = {'fields': [{'name': 'seen', 'type': 'date', 'value': '2026-11-30'},
                           {'name': 'note', 'type': 'text', 'value': '2026-11-30'},
                           {'name': 'odd', 'type': 'date', 'value': 'soon'}],
                'multi_data_sections': [{'section_id': 's', 'values': [
                    {'multi_data_id': 1, 'data': [{'name': 'at', 'type': 'date', 'value': '30.11.2026'}]}]}]}

    changes = converted_object(document)

    assert changes['fields'] == [{'name': 'seen', 'type': 'date', 'value': MIDNIGHT},
                                 {'name': 'note', 'type': 'text', 'value': '2026-11-30'},
                                 {'name': 'odd', 'type': 'date', 'value': 'soon'}]
    assert changes['multi_data_sections'][0]['values'][0]['data'][0]['value'] == MIDNIGHT


def test_an_object_without_a_date_text_changes_nothing() -> None:
    """Datetimes already, an unparseable text"""
    assert not converted_object({'fields': [{'name': 'seen', 'type': 'date', 'value': MIDNIGHT},
                                            {'name': 'odd', 'type': 'date', 'value': 'soon'}]})


def _update(documents: list[dict[str, Any]]) -> tuple[Update20261204, MagicMock]:
    """An update on a stood-in objects collection"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find.return_value = documents
    update = Update20261204(dbm, 'db')
    update.increase_updater_version = MagicMock()

    return update, collection


def test_one_set_per_converted_object_then_the_stamp() -> None:
    """The unconvertible object is not written"""
    update, collection = _update([{'_id': 'a', 'fields': [{'name': 's', 'type': 'date', 'value': '2026-11-30'}]},
                                  {'_id': 'b', 'fields': [{'name': 's', 'type': 'date', 'value': 'soon'}]}])

    update.start_update()

    assert collection.bulk_write.call_args_list == [
        call([UpdateOne({'_id': 'a'}, {'$set': {'fields': [{'name': 's', 'type': 'date', 'value': MIDNIGHT}]}})],
             ordered=False)]
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """No stamp"""
    update, collection = _update([])
    failure = RuntimeError('down')
    collection.find.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
