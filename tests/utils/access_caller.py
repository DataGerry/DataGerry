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
A caller outside the administrator group, for the tests of what the access rules let a user see and do

Every Type is denied by default to a user outside the administrator group, and an administrator holds every Type: a
test of a refusal or a narrowed list needs a caller that is not an administrator. ``seed_access_caller(database)``
stores a user group holding every functional right (``base.*``) - so only the access rules decide - and one active
user in it; ``remove_access_caller`` removes both. ``act_as(monkeypatch, rest_api, user)`` makes the session's test
client send that user for the rest of the test - every request without its own ``user=`` - and the monkeypatch
restores the administrator afterwards. The caller's group holds nothing until the test grants it Types with
``type_access_seed.seed_type_access(database, caller.group_id, ...)``
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pytest
from pymongo.database import Database

from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

# Far above what any test stores itself
CALLER_GROUP_ID: int = 8_100_001
CALLER_ID: int = 8_100_002
CALLER_NAME: str = 'access-caller'
# Every functional right - the access rules alone decide what the caller sees
EVERY_RIGHT: str = 'base.*'
AUTHORIZATION_KEY: str = 'HTTP_AUTHORIZATION'
BEARER: str = 'Bearer {token}'


@dataclass(frozen=True)
class AccessCaller:
    """
    The seeded caller

    Attributes:
        group_id (int): Its user group - grant it Types with ``seed_type_access``
        user (CmdbUser): The user, for ``user=`` on a request or for ``act_as``
    """
    group_id: int
    user: CmdbUser

    @property
    def kwargs(self) -> dict[str, Any]:
        """The request keywords sending this caller"""
        return {'user': self.user}


def seed_access_caller(database: Database, rights: list[str] | None = None) -> AccessCaller:
    """
    Stores the caller's user group and the user, replacing what an earlier test left

    Args:
        database (Database): The test database
        rights (list[str] | None): The group's rights; every functional right when None

    Returns:
        AccessCaller: The caller
    """
    remove_access_caller(database)
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': CALLER_GROUP_ID, 'name': CALLER_NAME,
                                                   'label': 'Access caller', 'rights': rights or [EVERY_RIGHT]})
    database[CmdbUser.COLLECTION].insert_one({'public_id': CALLER_ID, 'user_name': CALLER_NAME, 'active': True,
                                              'group_ids': [CALLER_GROUP_ID],
                                              'registration_time': datetime.now(timezone.utc)})

    return AccessCaller(group_id=CALLER_GROUP_ID, user=CmdbUser(public_id=CALLER_ID, user_name=CALLER_NAME,
                                                                active=True, group_ids=[CALLER_GROUP_ID]))


def remove_access_caller(database: Database) -> None:
    """
    Removes the caller's user and user group

    Args:
        database (Database): The test database
    """
    database[CmdbUser.COLLECTION].delete_many({'public_id': CALLER_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': CALLER_GROUP_ID})


def act_as(monkeypatch: pytest.MonkeyPatch, rest_api: Any, user: CmdbUser) -> None:
    """
    Makes the test client send the user on every request without its own ``user=``, for the rest of the test

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch - it restores the default user
        rest_api (Any): The session's REST API test client
        user (CmdbUser): The user to send
    """
    token: str = rest_api.token_for(user.public_id)
    monkeypatch.setitem(rest_api.environ_base, AUTHORIZATION_KEY, BEARER.format(token=token))
