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
Unit tests for cmdb.database.updater.versions.updater_20261201

The frozen literals match the code; every stored Type carrying an ``acl`` loses it in one write and the version is
stamped; a failure is the UpdaterException carrying the error
"""
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261201 as module
from cmdb.database.updater.versions.updater_20261201 import Update20261201
from cmdb.errors.updater import UpdaterException
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261201
REMOVED_COUNT: int = 3


def test_the_frozen_literals_match_the_code() -> None:
    """The collection and the key the code names today"""
    assert module.TYPES == CmdbType.COLLECTION
    assert module.ACL == LEGACY_ACL_KEY


def _update(modified: int) -> tuple[Update20261201, MagicMock]:
    """An update on a stood-in types collection whose write reports `modified` documents"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.update_many.return_value = MagicMock(modified_count=modified)
    update = Update20261201(dbm, 'db')
    update.increase_updater_version = MagicMock()

    return update, collection


@pytest.mark.parametrize('modified', [REMOVED_COUNT, 0], ids=['types carried it', 'none did'])
def test_one_unset_of_every_carried_acl_then_the_stamp(modified: int) -> None:
    """The same write either way - a database without such a Type is stamped all the same"""
    update, collection = _update(modified)

    update.start_update()

    collection.update_many.assert_called_once_with({'acl': {'$exists': True}}, {'$unset': {'acl': ''}})
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """The exception itself, not its text"""
    update, collection = _update(0)
    failure = RuntimeError('down')
    collection.update_many.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
