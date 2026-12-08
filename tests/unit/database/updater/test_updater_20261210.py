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
Unit tests for cmdb.database.updater.versions.updater_20261210

The frozen literals match the code. A Type is formerly open when no assigned role names it - none when a role names
every Type. The person Types are listed first. The update logs the formerly open Types with their object counts, the
administrator group's assignments and the active webhooks of owners outside it - and writes nothing; the version is
stamped; a failure is the UpdaterException carrying the error
"""
import logging
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261210 as module
from cmdb.database.updater.versions.updater_20261210 import (
    Update20261210,
    formerly_open_type_ids,
    persons_first,
    type_line,
)
from cmdb.errors.updater import UpdaterException
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.object_model import CmdbObject
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.models.webhook_model.cmdb_webhook_model import CmdbWebhook
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261210
DATABASE: str = 'db'
SERVER_TYPE: int = 5
ROUTER_TYPE: int = 6
PERSON_TYPE: int = 7
NAMED_TYPE: int = 8
VIEW_ROLE: int = 10
USER_GROUP: int = 2
ADMIN_ASSIGNMENT: int = 21
USER_ASSIGNMENT: int = 22
ADMIN_OWNER: int = 31
USER_OWNER: int = 32
ADMIN_WEBHOOK: int = 41
USER_WEBHOOK: int = 42
SERVER_COUNT: int = 3
PERSON_COUNT: int = 4
COLLECTIONS: tuple[str, ...] = (CmdbAccessAssignment.COLLECTION, CmdbScopeRole.COLLECTION, CmdbType.COLLECTION,
                                CmdbObject.COLLECTION, CmdbWebhook.COLLECTION, CmdbUser.COLLECTION)


def _type(public_id: int, special_type: str | None = None) -> dict[str, Any]:
    """A stored Type as the update projects it"""
    return {'public_id': public_id, 'label': f'Label {public_id}', 'name': f'name-{public_id}',
            'special_type': special_type}


def test_the_frozen_literals_match_the_code() -> None:
    """The collections, the administrator group and the person markers the code uses today"""
    assert (module.ASSIGNMENT_COLLECTION, module.ROLE_COLLECTION, module.TYPE_COLLECTION, module.OBJECT_COLLECTION,
            module.WEBHOOK_COLLECTION, module.USER_COLLECTION) == COLLECTIONS
    assert module.ADMIN_GROUP_ID == ADMIN_GROUP_ID
    assert set(module.PERSON_MARKERS) == {member.value for member in SpecialType.get_multiple_types()}


@pytest.mark.parametrize('role_types, expected', [
    ([], [SERVER_TYPE, ROUTER_TYPE, PERSON_TYPE]),
    ([[SERVER_TYPE], [PERSON_TYPE, 'x']], [ROUTER_TYPE]),
    ([[SERVER_TYPE], '*'], []),
    ([None, [ROUTER_TYPE]], [SERVER_TYPE, PERSON_TYPE]),
], ids=['nothing-assigned', 'named', 'every-type', 'malformed'])
def test_the_formerly_open_types(role_types: list[Any], expected: list[int]) -> None:
    """Every Type no assigned role names, ascending - a malformed value names nothing"""
    assert formerly_open_type_ids([PERSON_TYPE, SERVER_TYPE, ROUTER_TYPE], role_types) == sorted(expected)


def test_the_person_types_come_first() -> None:
    """Persons and person groups, then the rest - each ascending"""
    types = [_type(ROUTER_TYPE), _type(PERSON_TYPE, 'PERSON_GROUP'), _type(SERVER_TYPE),
             _type(NAMED_TYPE, 'PERSON')]

    ordered: list[int] = [a_type['public_id'] for a_type in persons_first(types)]

    assert ordered == [PERSON_TYPE, NAMED_TYPE, SERVER_TYPE, ROUTER_TYPE]


def test_a_type_line() -> None:
    """Id, label, the person marker for a person Type, the count - zero when no object counted"""
    assert type_line(_type(PERSON_TYPE, 'PERSON'), {PERSON_TYPE: PERSON_COUNT}) == \
        f"{PERSON_TYPE} 'Label {PERSON_TYPE}' [PERSON] ({PERSON_COUNT} objects)"
    assert type_line({**_type(SERVER_TYPE), 'label': None}, {}) == f"{SERVER_TYPE} 'name-{SERVER_TYPE}' (0 objects)"


def _update(assignments: list[dict[str, Any]], roles: list[dict[str, Any]], types: list[dict[str, Any]],
            counts: list[dict[str, Any]], webhooks: list[dict[str, Any]],
            admins: list[dict[str, Any]]) -> tuple[Update20261210, dict[str, MagicMock]]:
    """An update on stood-in collections"""
    collections: dict[str, MagicMock] = {name: MagicMock() for name in COLLECTIONS}
    collections[CmdbAccessAssignment.COLLECTION].find.return_value = assignments
    collections[CmdbScopeRole.COLLECTION].find.return_value = roles
    collections[CmdbType.COLLECTION].find.return_value = types
    collections[CmdbObject.COLLECTION].aggregate.return_value = counts
    collections[CmdbWebhook.COLLECTION].find.return_value = webhooks
    collections[CmdbUser.COLLECTION].find.return_value = admins
    dbm = MagicMock()
    dbm.get_collection.side_effect = lambda name, _database: collections[name]
    update = Update20261210(dbm, DATABASE)
    update.increase_updater_version = MagicMock()

    return update, collections


def test_everything_concerned_is_logged_and_nothing_written(caplog: pytest.LogCaptureFixture) -> None:
    """The open Types (person first, counted), the admin assignment, the non-admin owner's webhook; only reads"""
    update, collections = _update(
        [{'public_id': ADMIN_ASSIGNMENT, 'group_id': ADMIN_GROUP_ID, 'role_id': VIEW_ROLE},
         {'public_id': USER_ASSIGNMENT, 'group_id': USER_GROUP, 'role_id': VIEW_ROLE}],
        [{'types': [ROUTER_TYPE]}],
        [_type(SERVER_TYPE), _type(ROUTER_TYPE), _type(PERSON_TYPE, 'PERSON')],
        [{'_id': SERVER_TYPE, 'count': SERVER_COUNT}, {'_id': PERSON_TYPE, 'count': PERSON_COUNT}],
        [{'public_id': ADMIN_WEBHOOK, 'owner_id': ADMIN_OWNER}, {'public_id': USER_WEBHOOK, 'owner_id': USER_OWNER}],
        [{'public_id': ADMIN_OWNER}])

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        update.start_update()

    messages: list[str] = [record.getMessage() for record in caplog.records]
    assert len(messages) == 3
    assert messages[0].endswith(f"{PERSON_TYPE} 'Label {PERSON_TYPE}' [PERSON] ({PERSON_COUNT} objects); "
                                f"{SERVER_TYPE} 'Label {SERVER_TYPE}' ({SERVER_COUNT} objects)")
    assert f'[{ADMIN_ASSIGNMENT}]' in messages[1] and str(USER_ASSIGNMENT) not in messages[1]
    assert f'[{USER_WEBHOOK}]' in messages[2] and str(ADMIN_WEBHOOK) not in messages[2]
    collections[CmdbObject.COLLECTION].aggregate.assert_called_once_with([
        {'$match': {'type_id': {'$in': [SERVER_TYPE, PERSON_TYPE]}}},
        {'$group': {'_id': '$type_id', 'count': {'$sum': 1}}}])
    collections[CmdbScopeRole.COLLECTION].find.assert_called_once_with({'public_id': {'$in': [VIEW_ROLE]}},
                                                                       {'types': 1})
    collections[CmdbUser.COLLECTION].find.assert_called_once_with(
        {'public_id': {'$in': [ADMIN_OWNER, USER_OWNER]}, 'group_ids': ADMIN_GROUP_ID}, {'public_id': 1})
    for collection in collections.values():
        collection.update_one.assert_not_called()
        collection.update_many.assert_not_called()
        collection.insert_one.assert_not_called()
        collection.delete_many.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_nothing_concerned_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    """A role on every Type, no admin assignment, no webhook: no count, no user read, no warning"""
    update, collections = _update([{'public_id': USER_ASSIGNMENT, 'group_id': USER_GROUP, 'role_id': VIEW_ROLE}],
                                  [{'types': '*'}], [_type(SERVER_TYPE)], [], [], [])

    with caplog.at_level(logging.WARNING, logger=module.__name__):
        update.start_update()

    assert not caplog.records
    collections[CmdbObject.COLLECTION].aggregate.assert_not_called()
    collections[CmdbUser.COLLECTION].find.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_it() -> None:
    """The error itself, not its text"""
    update, collections = _update([], [], [], [], [], [])
    error: RuntimeError = RuntimeError('read failed')
    collections[CmdbAccessAssignment.COLLECTION].find.side_effect = error

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is error
    update.increase_updater_version.assert_not_called()
