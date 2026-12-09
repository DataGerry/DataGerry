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
Unit tests for cmdb.database.updater.versions.updater_20261211

The frozen literals match the code; the new default is the previous one with the IPAM view right in place of the DocAPI
template view right; an untouched previous default (in any order) is replaced with a write naming the rights read; a
changed, missing or malformed group is left; the version is stamped; a failure is the UpdaterException carrying the
error
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261211 as module
from cmdb.database.updater.versions.updater_20261211 import (
    GRANTED_RIGHT,
    NEW_DEFAULT,
    PREVIOUS_DEFAULT,
    WITHDRAWN_RIGHT,
    Update20261211,
    holds_the_new_default,
    holds_the_previous_default,
)
from cmdb.errors.updater import UpdaterException
from cmdb.models.group_model import USER_GROUP_ID, CmdbUserGroup
from cmdb.models.right_model.all_rights import ALL_RIGHT_NAMES
from cmdb.models.user_management_constants import USER_GROUP_RIGHT_NAMES
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261211
DATABASE: str = 'db'
IPAM_VIEW: str = 'base.framework.ipam.view'
DOCAPI_TEMPLATE_VIEW: str = 'base.docapi.template.view'
PREVIOUS: list[str] = sorted(PREVIOUS_DEFAULT)
CUSTOMISED: list[str] = [*PREVIOUS, 'base.framework.report.view']


def test_the_frozen_literals_match_the_code() -> None:
    """The collection, the group id and the new default the seeding uses today; every right exists"""
    assert module.GROUP_COLLECTION == CmdbUserGroup.COLLECTION
    assert module.USER_GROUP_ID == USER_GROUP_ID
    assert NEW_DEFAULT == USER_GROUP_RIGHT_NAMES
    assert set(NEW_DEFAULT) | PREVIOUS_DEFAULT <= set(ALL_RIGHT_NAMES)


def test_the_new_default_swaps_the_docapi_view_for_the_ipam_view() -> None:
    """Nothing else changes; the IPAM edit right is not granted"""
    assert (GRANTED_RIGHT, WITHDRAWN_RIGHT) == (IPAM_VIEW, DOCAPI_TEMPLATE_VIEW)
    assert set(NEW_DEFAULT) == (PREVIOUS_DEFAULT - {DOCAPI_TEMPLATE_VIEW}) | {IPAM_VIEW}
    assert 'base.framework.ipam.edit' not in NEW_DEFAULT
    assert len(NEW_DEFAULT) == len(set(NEW_DEFAULT))


@pytest.mark.parametrize('rights', [PREVIOUS, list(reversed(PREVIOUS))], ids=['sorted', 'other-order'])
def test_the_previous_default_is_recognised(rights: list[str]) -> None:
    """Compared as a set"""
    assert holds_the_previous_default(rights) is True


@pytest.mark.parametrize('rights', [CUSTOMISED, PREVIOUS[1:], NEW_DEFAULT, [*PREVIOUS, PREVIOUS[0]], None, 'base.*',
                                    [*PREVIOUS[1:], 7]],
                         ids=['added', 'removed', 'new', 'duplicate', 'none', 'not-a-list', 'not-a-name'])
def test_anything_else_is_not_the_previous_default(rights: Any) -> None:
    """Changed, already new or malformed"""
    assert holds_the_previous_default(rights) is False


def test_the_new_default_in_any_order_is_recognised() -> None:
    """Nothing to report then"""
    assert holds_the_new_default(list(reversed(NEW_DEFAULT))) is True
    assert holds_the_new_default([*NEW_DEFAULT, NEW_DEFAULT[0]]) is False
    assert holds_the_new_default(PREVIOUS) is False
    assert holds_the_new_default(None) is False


def _update(group: dict[str, Any] | None) -> tuple[Update20261211, MagicMock]:
    """An update on a stood-in groups collection answering ``group``"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find_one.return_value = group
    update = Update20261211(dbm, DATABASE)
    update.increase_updater_version = MagicMock()

    return update, collection


def test_an_untouched_default_is_replaced_by_a_write_naming_what_was_read() -> None:
    """One read, one guarded write, the version stamped"""
    stored: list[str] = list(reversed(PREVIOUS))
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
    update, collection = _update({'rights': PREVIOUS})
    failure = RuntimeError('down')
    getattr(collection, failing).side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
