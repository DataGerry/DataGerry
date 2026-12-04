# DATAGERRY - OpenSource Enterprise CMDB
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

# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Unit tests for cmdb.database.updater.versions.updater_20261130

The migration regroups the user sync's stored type overrides one entry per Type. Pinned here: the frozen literals
against the code's own, the regrouping (per-user entries, grouped entries, a mix, the order, unusable entries), that
grouped settings are left alone, the version stamp and the failure tail
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261130 as module
from cmdb.database.updater.versions.updater_20261130 import Update20261130, grouped_overrides
from cmdb.framework.person_sync.person_sync_constants import (
    PERSON_SYNC_SETTINGS_SECTION,
    PersonSyncKey,
    TypeOverrideKey,
)
from cmdb.errors.updater import UpdaterException

VERSION: int = 20261130
SERVERS, DESKS = 31, 32


def test_the_frozen_literals_match_the_code() -> None:
    """The section and the keys the settings use"""
    assert (module.SECTION_ID, module.USERS, module.TYPE_OVERRIDES, module.TYPE_ID, module.USER_IDS) == (
        PERSON_SYNC_SETTINGS_SECTION, PersonSyncKey.USERS.value, PersonSyncKey.TYPE_OVERRIDES.value,
        TypeOverrideKey.TYPE_ID.value, TypeOverrideKey.USER_IDS.value)


@pytest.mark.parametrize('entries, expected', [
    ([{'user_id': 7, 'type_id': DESKS}, {'user_id': 3, 'type_id': SERVERS}, {'user_id': 5, 'type_id': DESKS}],
     [{'type_id': SERVERS, 'user_ids': [3]}, {'type_id': DESKS, 'user_ids': [5, 7]}]),
    ([{'type_id': DESKS, 'user_ids': [9]}, {'user_id': 2, 'type_id': DESKS}],
     [{'type_id': DESKS, 'user_ids': [2, 9]}]),
    ([{'user_id': 1}, 'broken', {'type_id': SERVERS, 'user_ids': []}, {'user_id': 4, 'type_id': SERVERS}],
     [{'type_id': SERVERS, 'user_ids': [4]}]),
], ids=['per-user', 'mixed', 'unusable-dropped'])
def test_the_entries_are_regrouped_one_per_type(entries: list[Any], expected: list[dict[str, Any]]) -> None:
    """Types and users ascending; a grouped entry's users merged"""
    assert grouped_overrides(entries) == expected


@pytest.mark.parametrize('entries', [[{'type_id': SERVERS, 'user_ids': [1, 2]}], [], None, 'broken'],
                         ids=['grouped', 'empty', 'missing', 'not-a-list'])
def test_settings_already_grouped_need_no_change(entries: Any) -> None:
    """None: nothing is written"""
    assert grouped_overrides(entries) is None


def _update(section: Any) -> tuple[Update20261130, MagicMock]:
    """An update on a stood-in settings collection"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find_one.return_value = section
    update = Update20261130(dbm, 'db')
    update.increase_updater_version = MagicMock()

    return update, collection


def test_a_per_user_section_is_rewritten_and_stamped() -> None:
    """One $set of the overrides"""
    update, collection = _update({'_id': 'person_sync', 'users': {'type_overrides': [{'user_id': 1,
                                                                                       'type_id': SERVERS}]}})

    update.start_update()

    collection.update_one.assert_called_once_with(
        {'_id': 'person_sync'}, {'$set': {'users.type_overrides': [{'type_id': SERVERS, 'user_ids': [1]}]}})
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_no_section_is_only_stamped() -> None:
    """A database that never stored the sync"""
    update, collection = _update(None)

    update.start_update()

    collection.update_one.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """The exception itself, not its text"""
    update, collection = _update(None)
    failure = RuntimeError('down')
    collection.find_one.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
