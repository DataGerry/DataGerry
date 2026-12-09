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
Integration tests for cmdb.database.updater.versions.updater_20261211 against a real MongoDB

A scratch database holding the default user group as an existing install stores it. Pinned: the previous default is
replaced by the new one, a second run changes nothing, a customised group and the administrator group keep their
rights, a database without the user group (deleted on premise) is only stamped, and the update chained behind the one
before it turns an untouched older default into today's
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261208 import DEFAULT_WITH_RACKS, Update20261208
from cmdb.database.updater.versions.updater_20261211 import NEW_DEFAULT, PREVIOUS_DEFAULT, Update20261211
from cmdb.models.group_model import ADMIN_GROUP_ID, USER_GROUP_ID, CmdbUserGroup
from cmdb.models.user_management_constants import USER_GROUP_RIGHT_NAMES
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261211'
ADMIN_RIGHTS: list[str] = ['base.*']


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """The groups collection of an existing install with the administrator group; dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    collection = client[name][CmdbUserGroup.COLLECTION]
    collection.insert_one({'public_id': ADMIN_GROUP_ID, 'name': 'admin', 'label': 'Administrator',
                           'rights': list(ADMIN_RIGHTS)})

    yield name, collection

    client.drop_database(name)


def _insert_user_group(collection: Any, rights: list[str]) -> None:
    """The default user group with ``rights``"""
    collection.insert_one({'public_id': USER_GROUP_ID, 'name': 'user', 'label': 'User', 'rights': rights})


def _rights(collection: Any, public_id: int) -> list[str] | None:
    """A group's stored rights; None when it is missing"""
    group: dict[str, Any] | None = collection.find_one({'public_id': public_id})

    return None if group is None else group['rights']


def test_the_previous_default_gets_the_new_one_once(database_manager: MongoDatabaseManager,
                                                    scratch: tuple[str, Any]) -> None:
    """Replaced; a second run leaves it; the administrator group untouched"""
    name, collection = scratch
    _insert_user_group(collection, sorted(PREVIOUS_DEFAULT, reverse=True))

    Update20261211(database_manager, name).start_update()
    assert _rights(collection, USER_GROUP_ID) == NEW_DEFAULT

    Update20261211(database_manager, name).start_update()
    assert _rights(collection, USER_GROUP_ID) == NEW_DEFAULT
    assert _rights(collection, ADMIN_GROUP_ID) == ADMIN_RIGHTS


def test_a_customised_group_keeps_its_rights(database_manager: MongoDatabaseManager,
                                             scratch: tuple[str, Any]) -> None:
    """The DocAPI right taken away by an administrator already - not the previous default any more"""
    name, collection = scratch
    customised: list[str] = sorted(PREVIOUS_DEFAULT - {'base.docapi.template.view'})
    _insert_user_group(collection, customised)

    Update20261211(database_manager, name).start_update()

    assert _rights(collection, USER_GROUP_ID) == customised


def test_a_deleted_user_group_is_not_created(database_manager: MongoDatabaseManager,
                                             scratch: tuple[str, Any]) -> None:
    """On premise it may be gone"""
    name, collection = scratch

    Update20261211(database_manager, name).start_update()

    assert _rights(collection, USER_GROUP_ID) is None


def test_an_older_untouched_default_ends_as_the_seeded_one(database_manager: MongoDatabaseManager,
                                                           scratch: tuple[str, Any]) -> None:
    """The two updates in their order: an install that skipped both ends where a fresh install starts"""
    name, collection = scratch
    _insert_user_group(collection, sorted(DEFAULT_WITH_RACKS))

    Update20261208(database_manager, name).start_update()
    Update20261211(database_manager, name).start_update()

    assert _rights(collection, USER_GROUP_ID) == USER_GROUP_RIGHT_NAMES
