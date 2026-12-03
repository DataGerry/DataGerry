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
Unit tests for cmdb.database.updater.versions.updater_20261126

The migration switches off a user group sync stored as on without a default Type. Pinned here: the frozen literals
against the code's own, the one update (its filter selects only such a section, so a re-run finds none), the version
stamped whether or not a section changed, and the failure tail. Its run against a real database is the integration
test's
"""
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261126 as module
from cmdb.database.updater.versions.updater_20261126 import Update20261126
from cmdb.framework.person_sync.person_sync_constants import PERSON_SYNC_SETTINGS_SECTION, PersonSyncKey
from cmdb.manager.system_manager.settings_manager import SettingsManager
from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261126
GROUPS_ACTIVE: str = f'{PersonSyncKey.GROUPS.value}.{PersonSyncKey.ACTIVE.value}'
GROUPS_DEFAULT: str = f'{PersonSyncKey.GROUPS.value}.{PersonSyncKey.DEFAULT_TYPE_ID.value}'


@pytest.mark.parametrize('frozen, live', [
    (module.SETTINGS, SettingsManager.COLLECTION),
    (module.SECTION_ID, PERSON_SYNC_SETTINGS_SECTION),
    (module.GROUPS_ACTIVE, GROUPS_ACTIVE),
    (module.GROUPS_DEFAULT, GROUPS_DEFAULT),
], ids=['settings', 'section', 'groups-active', 'groups-default'])
def test_the_frozen_literals_still_match_the_code(frozen: object, live: object) -> None:
    """The literals were frozen from the code's own"""
    assert frozen == live


def _update(modified: int = 1) -> tuple[Update20261126, MagicMock]:
    """An update on a stood-in database manager; the settings collection answers the modified count"""
    collection = MagicMock()
    collection.update_one.return_value = MagicMock(modified_count=modified)
    update = Update20261126(MagicMock(), 'db')
    update.dbm.get_collection.return_value = collection
    update.increase_updater_version = MagicMock()

    return update, collection


@pytest.mark.parametrize('modified', [1, 0], ids=['switched-off', 'nothing-to-do'])
def test_one_update_of_the_section_then_the_stamp(modified: int) -> None:
    """Only a section on without a default (absent or null) is selected; the group sync alone is switched off"""
    update, collection = _update(modified)
    update.start_update()

    update.dbm.get_collection.assert_called_once_with(SettingsManager.COLLECTION, 'db')
    collection.update_one.assert_called_once_with(
        {'_id': PERSON_SYNC_SETTINGS_SECTION, GROUPS_ACTIVE: True, GROUPS_DEFAULT: None},
        {'$set': {GROUPS_ACTIVE: False}})
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_it() -> None:
    """The exception itself, not its text; no stamp"""
    cause = RuntimeError('down')
    update, collection = _update()
    collection.update_one.side_effect = cause

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is cause
    update.increase_updater_version.assert_not_called()

