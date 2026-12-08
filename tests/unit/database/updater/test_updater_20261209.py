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
Unit tests for cmdb.database.updater.versions.updater_20261209

The frozen literals match the code; an assignment is listed when its scope compares a reserved name a Type of its role
(or any Type, for a role on every Type) carries as a field - and only then; nothing is written; the version is stamped;
a failure is the UpdaterException carrying the error
"""
import logging
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261209 as module
from cmdb.database.updater.versions.updater_20261209 import (
    Update20261209,
    carried_names,
    reserved_names_compared,
    shadowed_assignments,
)
from cmdb.errors.updater import UpdaterException
from cmdb.framework.scope_compiler import OBJECT_KEY_KINDS
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.type_model import CmdbType
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261209
DATABASE: str = 'db'
CARRIERS: dict[int, set[str]] = {5: {'author_id'}, 6: {'creation_time', 'editor_id'}}


def _assignment(public_id: int, role_id: int, *names: str) -> dict[str, Any]:
    """A stored assignment comparing the names"""
    return {'public_id': public_id, 'role_id': role_id,
            'scope': [{'field': name, 'op': 'exists'} for name in names] or '*'}


def test_the_frozen_literals_match_the_code() -> None:
    """The collections and the reserved names the scope compiler uses today"""
    assert module.ASSIGNMENT_COLLECTION == CmdbAccessAssignment.COLLECTION
    assert module.ROLE_COLLECTION == CmdbScopeRole.COLLECTION
    assert module.TYPE_COLLECTION == CmdbType.COLLECTION
    assert set(module.RESERVED_NAMES) == set(OBJECT_KEY_KINDS)


@pytest.mark.parametrize('scope, expected', [
    ('*', set()), ([{'field': 'host', 'op': 'exists'}], set()), ([{'within': 3}], set()), (None, set()),
    ([{'field': 'author_id', 'op': 'exists'}, {'field': 'host', 'op': 'exists'}], {'author_id'}),
], ids=['unconditional', 'type-field', 'block', 'malformed', 'reserved'])
def test_the_names_a_scope_compares(scope: Any, expected: set[str]) -> None:
    """Only the reserved ones"""
    assert reserved_names_compared(scope) == expected


@pytest.mark.parametrize('role_types, expected', [
    ([5], {'author_id'}), ([5, 6], {'author_id', 'creation_time', 'editor_id'}), ([7], set()),
    ('*', {'author_id', 'creation_time', 'editor_id'}), (None, set()),
], ids=['one-type', 'two-types', 'no-carrier', 'every-type', 'gone-role'])
def test_the_names_a_role_s_types_carry(role_types: Any, expected: set[str]) -> None:
    """A role on every Type reaches every carrier"""
    assert carried_names(role_types, CARRIERS) == expected


def test_only_an_assignment_comparing_a_carried_name_is_listed() -> None:
    """Compared and carried - the intersection, sorted"""
    assignments = [_assignment(1, 10, 'author_id', 'editor_id'), _assignment(2, 11, 'author_id'),
                   _assignment(3, 12, 'editor_id', 'creation_time')]

    assert shadowed_assignments(assignments, {10: [5], 11: [7], 12: '*'}, CARRIERS) == {
        1: ['author_id'], 3: ['creation_time', 'editor_id']}


def _update(assignments: list[dict[str, Any]], roles: list[dict[str, Any]],
            types: list[dict[str, Any]]) -> tuple[Update20261209, dict[str, MagicMock]]:
    """An update on stood-in collections"""
    collections: dict[str, MagicMock] = {name: MagicMock() for name in (
        'access.assignments', 'access.scopeRoles', 'framework.types')}
    collections['access.assignments'].find.return_value = assignments
    collections['access.scopeRoles'].find.return_value = roles
    collections['framework.types'].find.return_value = types
    dbm = MagicMock()
    dbm.get_collection.side_effect = lambda name, _database: collections[name]
    update = Update20261209(dbm, DATABASE)
    update.increase_updater_version = MagicMock()

    return update, collections


def test_a_shadowed_condition_is_logged_and_nothing_written(caplog: pytest.LogCaptureFixture) -> None:
    """One warning per assignment, naming its names; only reads"""
    update, collections = _update([_assignment(1, 10, 'author_id')], [{'public_id': 10, 'types': [5]}],
                                  [{'public_id': 5, 'fields': [{'name': 'author_id'}, {'name': 'host'}]}])

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        update.start_update()

    assert [record.getMessage() for record in caplog.records] == [
        "[updater_20261209] Assignment 1 compares ['author_id'] - a Type of its role has a field of that name; the "
        "condition now compares the object's own key"]
    collections['access.assignments'].find.assert_called_once_with(
        {'scope.field': {'$in': list(module.RESERVED_NAMES)}}, {'public_id': 1, 'role_id': 1, 'scope': 1})
    for collection in collections.values():
        collection.update_one.assert_not_called()
        collection.update_many.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_no_assignment_comparing_a_reserved_name_reads_nothing_more(caplog: pytest.LogCaptureFixture) -> None:
    """The usual case: one read, no warning"""
    update, collections = _update([], [], [])

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        update.start_update()

    assert not caplog.records
    collections['access.scopeRoles'].find.assert_not_called()
    collections['framework.types'].find.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """Unstamped, the error itself carried"""
    update, collections = _update([], [], [])
    failure = RuntimeError('down')
    collections['access.assignments'].find.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
