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
Unit tests for cmdb.database.updater.versions.updater_20261208

The frozen literals match the code; an untouched earlier default (either one, in any order) is replaced by the new one
with a write naming the rights read; a changed, missing or malformed group is left; the version is stamped; a failure
is the UpdaterException carrying the error
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261208 as module
from cmdb.database.updater.versions.updater_20261208 import (
    DEFAULT_BEFORE_RACKS,
    DEFAULT_WITH_RACKS,
    NEW_DEFAULT,
    Update20261208,
    holds_an_earlier_default,
    holds_the_new_default,
)
from cmdb.database.updater.versions.updater_20261211 import PREVIOUS_DEFAULT
from cmdb.errors.updater import UpdaterException
from cmdb.models.group_model import USER_GROUP_ID, CmdbUserGroup
from cmdb.models.right_model.all_rights import ALL_RIGHT_NAMES
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261208
DATABASE: str = 'db'
CUSTOMISED: list[str] = [*sorted(DEFAULT_WITH_RACKS), 'base.framework.report.view']


def test_the_frozen_literals_match_the_code() -> None:
    """The collection, the group id and the default the next change starts from; every right exists"""
    assert module.GROUP_COLLECTION == CmdbUserGroup.COLLECTION
    assert module.USER_GROUP_ID == USER_GROUP_ID
    assert frozenset(NEW_DEFAULT) == PREVIOUS_DEFAULT
    assert set(NEW_DEFAULT) <= set(ALL_RIGHT_NAMES)


def test_the_new_default_drops_the_logs_and_the_administration_views() -> None:
    """And adds the CI Explorer and the cabling"""
    assert {'base.framework.log.view', 'base.user-management.user.view', 'base.user-management.group.view',
            'base.framework.object.*'}.isdisjoint(NEW_DEFAULT)
    assert {'base.framework.ciExplorer.view', 'base.framework.port.view', 'base.framework.connection.view',
            'base.framework.rack.view'} <= set(NEW_DEFAULT)


@pytest.mark.parametrize('rights', [sorted(DEFAULT_BEFORE_RACKS), sorted(DEFAULT_WITH_RACKS),
                                    sorted(DEFAULT_WITH_RACKS, reverse=True)],
                         ids=['before-racks', 'with-racks', 'other-order'])
def test_an_earlier_default_is_recognised(rights: list[str]) -> None:
    """Compared as a set"""
    assert holds_an_earlier_default(rights) is True


@pytest.mark.parametrize('rights', [CUSTOMISED, sorted(DEFAULT_WITH_RACKS)[1:], NEW_DEFAULT,
                                    [*sorted(DEFAULT_WITH_RACKS), 'base.framework.rack.view'], None, 'base.*',
                                    [*sorted(DEFAULT_WITH_RACKS)[1:], 7]],
                         ids=['added', 'removed', 'new', 'duplicate', 'none', 'not-a-list', 'not-a-name'])
def test_anything_else_is_not_an_earlier_default(rights: Any) -> None:
    """Changed, already new or malformed"""
    assert holds_an_earlier_default(rights) is False


def test_the_new_default_in_any_order_is_recognised() -> None:
    """Nothing to report then"""
    assert holds_the_new_default(list(reversed(NEW_DEFAULT))) is True
    assert holds_the_new_default(CUSTOMISED) is False
    assert holds_the_new_default(None) is False


def _update(group: dict[str, Any] | None) -> tuple[Update20261208, MagicMock]:
    """An update on a stood-in groups collection answering ``group``"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find_one.return_value = group
    update = Update20261208(dbm, DATABASE)
    update.increase_updater_version = MagicMock()

    return update, collection


def test_an_untouched_default_is_replaced_by_a_write_naming_what_was_read() -> None:
    """One read, one guarded write, the version stamped"""
    stored: list[str] = sorted(DEFAULT_BEFORE_RACKS)
    update, collection = _update({'rights': stored})

    update.start_update()

    update.dbm.get_collection.assert_called_once_with('management.groups', DATABASE)
    collection.find_one.assert_called_once_with({'public_id': USER_GROUP_ID}, {'rights': 1})
    collection.update_one.assert_called_once_with({'public_id': USER_GROUP_ID, 'rights': stored},
                                                  {'$set': {'rights': NEW_DEFAULT}})
    update.increase_updater_version.assert_called_once_with(VERSION)


@pytest.mark.parametrize('group', [{'rights': CUSTOMISED}, {'rights': NEW_DEFAULT}, None, {'rights': 'base.*'}],
                         ids=['customised', 'second-run', 'deleted-group', 'malformed'])
def test_anything_else_is_left_and_still_stamped(group: dict[str, Any] | None) -> None:
    """No write"""
    update, collection = _update(group)

    update.start_update()

    collection.update_one.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


@pytest.mark.parametrize('failing', ['find_one', 'update_one'])
def test_a_failure_is_the_updater_exception_carrying_the_error(failing: str) -> None:
    """The read or the write fails: unstamped, the error itself carried"""
    update, collection = _update({'rights': sorted(DEFAULT_WITH_RACKS)})
    failure = RuntimeError('down')
    getattr(collection, failing).side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
