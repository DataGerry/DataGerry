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
Integration tests: which fixed user groups a boot restores

On a scratch database (the session database never runs the collection validator): a fresh boot seeds the
administrator and the default user group; on premise a later boot brings back a deleted administrator group but not a
deleted user group (deletable there); a cloud tenant's boot brings back both
"""
from typing import Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.database_services.collection_validator import CollectionValidator
from cmdb.models.group_model import ADMIN_GROUP_ID, USER_GROUP_ID, CmdbUserGroup
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-fixed-groups'


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[str]:
    """An empty scratch database, dropped before and after"""
    scratch: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(scratch)

    yield scratch

    client.drop_database(scratch)


def _boot(database_manager: MongoDatabaseManager, scratch: str, on_premise: bool) -> list[int]:
    """One user-management pass; the stored group ids after it"""
    CollectionValidator(scratch, database_manager, on_premise=on_premise).init_management_collections()

    return sorted(group['public_id'] for group in
                  database_manager.connector.client[scratch][CmdbUserGroup.COLLECTION].find({}, {'public_id': 1}))


def _delete_both(database_manager: MongoDatabaseManager, scratch: str) -> None:
    """Removes the two fixed groups directly"""
    database_manager.connector.client[scratch][CmdbUserGroup.COLLECTION].delete_many(
        {'public_id': {'$in': [ADMIN_GROUP_ID, USER_GROUP_ID]}})


def test_on_premise_a_deleted_user_group_stays_deleted(database_manager: MongoDatabaseManager, scratch: str) -> None:
    """Fresh: both; after deleting both: the administrator group only comes back"""
    assert _boot(database_manager, scratch, True) == [ADMIN_GROUP_ID, USER_GROUP_ID]

    _delete_both(database_manager, scratch)

    assert _boot(database_manager, scratch, True) == [ADMIN_GROUP_ID]


def test_a_cloud_tenant_restores_both(database_manager: MongoDatabaseManager, scratch: str) -> None:
    """Fresh and after deleting both"""
    assert _boot(database_manager, scratch, False) == [ADMIN_GROUP_ID, USER_GROUP_ID]

    _delete_both(database_manager, scratch)

    assert _boot(database_manager, scratch, False) == [ADMIN_GROUP_ID, USER_GROUP_ID]
