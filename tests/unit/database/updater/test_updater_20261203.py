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
Unit tests for cmdb.database.updater.versions.updater_20261203

The frozen literals and the frozen canonical text match the code; every assignment without a key is stamped, the
predecessor index dropped, the version stamped; a failure is the UpdaterException carrying the error
"""
from typing import Any
from unittest.mock import MagicMock, call

import pytest

from cmdb.database.updater.versions import updater_20261203 as module
from cmdb.database.updater.versions.updater_20261203 import Update20261203, scope_text
from cmdb.errors.updater import UpdaterException
from cmdb.models.access_model import ASSIGNMENT_SCOPE_KEY, UNCONDITIONAL_SCOPE, CmdbAccessAssignment, \
    assignment_scope_key
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261203
CONDITIONS: list[dict[str, Any]] = [{'within': 5}, {'value': 'active', 'op': 'equals', 'field': 'status'}]


def test_the_frozen_literals_match_the_code() -> None:
    """The collection, the keys and the unconditional scope the code names today"""
    assert module.ASSIGNMENTS == CmdbAccessAssignment.COLLECTION
    assert module.SCOPE_KEY == ASSIGNMENT_SCOPE_KEY
    assert module.UNCONDITIONAL_SCOPE == UNCONDITIONAL_SCOPE


@pytest.mark.parametrize('scope', ['*', CONDITIONS, []], ids=['unconditional', 'conditions', 'empty'])
def test_the_frozen_text_is_the_managers(scope: Any) -> None:
    """A stamped document must clash exactly where one the manager writes would"""
    assert scope_text(scope) == assignment_scope_key(scope)


def _update(stored: list[dict[str, Any]], dropped: bool = True) -> tuple[Update20261203, MagicMock]:
    """An update on a stood-in collection answering the stored assignments"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find.return_value = stored
    dbm.drop_index.return_value = dropped
    update = Update20261203(dbm, 'db')
    update.increase_updater_version = MagicMock()

    return update, collection


def test_every_assignment_without_a_key_is_stamped_then_the_index_dropped() -> None:
    """Only the documents without the key are read; each gets its own text"""
    update, collection = _update([{'_id': 'a', 'scope': '*'}, {'_id': 'b', 'scope': CONDITIONS}])

    update.start_update()

    collection.find.assert_called_once_with({'scope_key': {'$exists': False}}, {'_id': 1, 'scope': 1})
    assert collection.update_one.call_args_list == [
        call({'_id': 'a'}, {'$set': {'scope_key': '*'}}),
        call({'_id': 'b'}, {'$set': {'scope_key': scope_text(CONDITIONS)}}),
    ]
    update.dbm.drop_index.assert_called_once_with('access.assignments', 'db', 'group_role_scope')
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_second_run_writes_nothing_and_still_stamps_the_version() -> None:
    """Nothing without the key, the index already gone"""
    update, collection = _update([], dropped=False)

    update.start_update()

    collection.update_one.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """A refused stamp - two scopes of one canonical text - stops the update unstamped"""
    update, collection = _update([{'_id': 'a', 'scope': '*'}])
    failure = RuntimeError('duplicate key')
    collection.update_one.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
