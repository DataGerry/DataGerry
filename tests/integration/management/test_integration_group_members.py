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
Integration tests: a group's members change and its undo, on real Mongo

The add pushes the group into each list in sorted place and skips a user already holding it or at the group limit;
both halves touch only this group, so a change to another group of the same user - made between the judgement and the
write, or between the write and the undo - survives. The undo takes back exactly this group. The last-administrator
count leaves out every removed user and counts only active members
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from cmdb.class_schema.user_model.cmdb_user_schema import MAX_GROUPS_PER_USER
from cmdb.database import MongoDatabaseManager
from cmdb.framework.write_ledger import WriteLedger
from cmdb.manager import UsersManager
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.group_members_helper import (
    MembersChange,
    write_members_change,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOW_GROUP: int = 94901
GROUP: int = 94905
HIGH_GROUP: int = 94909
CONCURRENT_GROUP: int = 94907
JOINER: int = 94911
LEAVER: int = 94912
MEMBER: int = 94913
FULL: int = 94914
INACTIVE: int = 94915
USER_IDS: list[int] = [JOINER, LEAVER, MEMBER, FULL, INACTIVE]


@pytest.fixture(name='users')
def fixture_users(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """A joiner around the group's id, a leaver, a member, a user at the group limit, an inactive member"""
    users = database_manager.get_collection(CmdbUser.COLLECTION, database_name)

    def _purge() -> None:
        users.delete_many({'public_id': {'$in': USER_IDS}})

    _purge()
    users.insert_many([
        _document(JOINER, [LOW_GROUP, HIGH_GROUP]),
        _document(LEAVER, [LOW_GROUP, GROUP]),
        _document(MEMBER, [GROUP]),
        _document(FULL, list(range(1, MAX_GROUPS_PER_USER + 1))),
        _document(INACTIVE, [GROUP], active=False),
    ])

    yield users

    _purge()


@pytest.fixture(name='users_manager')
def fixture_users_manager(database_manager: MongoDatabaseManager, database_name: str) -> UsersManager:
    """The manager on the test database"""
    return UsersManager(database_manager, database_name)


def _document(public_id: int, group_ids: list[int], active: bool = True) -> dict[str, Any]:
    """A stored user"""
    return {'public_id': public_id, 'user_name': f'members-int-{public_id}', 'active': active, 'group_ids': group_ids,
            'registration_time': datetime(2026, 1, 1, tzinfo=timezone.utc)}


def _groups(users: Any, user_id: int) -> list[int]:
    """A user's stored groups"""
    return users.find_one({'public_id': user_id})['group_ids']


class TestAddGroupToUsers:
    """UsersManager.add_group_to_users"""

    def test_the_group_lands_in_sorted_place(self, users: Any, users_manager: UsersManager) -> None:
        """Between the lower and the higher group"""
        users_manager.add_group_to_users([JOINER], GROUP)

        assert _groups(users, JOINER) == [LOW_GROUP, GROUP, HIGH_GROUP]

    def test_a_member_and_a_full_user_are_left_alone(self, users: Any, users_manager: UsersManager) -> None:
        """No second copy; nothing past the limit"""
        users_manager.add_group_to_users([MEMBER, FULL], GROUP)

        assert _groups(users, MEMBER) == [GROUP]
        assert len(_groups(users, FULL)) == MAX_GROUPS_PER_USER

    def test_a_concurrent_change_to_another_group_survives(self, users: Any, users_manager: UsersManager) -> None:
        """Another group added after the judgement read is kept beside this one"""
        users.update_one({'public_id': JOINER}, {'$push': {'group_ids': {'$each': [CONCURRENT_GROUP], '$sort': 1}}})

        users_manager.add_group_to_users([JOINER], GROUP)

        assert _groups(users, JOINER) == [LOW_GROUP, GROUP, CONCURRENT_GROUP, HIGH_GROUP]


class TestWriteAndUndo:
    """write_members_change and the ledger's undo"""

    def test_the_change_lands_and_the_undo_takes_back_only_this_group(self, users: Any,
                                                                       users_manager: UsersManager) -> None:
        """A group given to the joiner between the write and the undo stays"""
        ledger = WriteLedger()

        write_members_change(ledger, users_manager, GROUP, MembersChange([JOINER], [LEAVER], []))

        assert (_groups(users, JOINER), _groups(users, LEAVER)) == ([LOW_GROUP, GROUP, HIGH_GROUP], [LOW_GROUP])

        users.update_one({'public_id': JOINER}, {'$push': {'group_ids': {'$each': [CONCURRENT_GROUP], '$sort': 1}}})

        assert not ledger.undo()
        assert (_groups(users, JOINER), _groups(users, LEAVER)) == (
            [LOW_GROUP, CONCURRENT_GROUP, HIGH_GROUP], [LOW_GROUP, GROUP])

    def test_a_remove_never_leaves_a_user_without_a_group(self, users: Any, users_manager: UsersManager) -> None:
        """The backstop of the judgement: a member down to this one group keeps it"""
        write_members_change(WriteLedger(), users_manager, GROUP, MembersChange([], [MEMBER], []))

        assert _groups(users, MEMBER) == [GROUP]


class TestHasActiveMemberBesides:
    """UsersManager.has_active_member_besides"""

    def test_the_left_out_users_and_inactive_members_do_not_count(self, users: Any,
                                                                   users_manager: UsersManager) -> None:
        """Without the leaver and the member only the inactive one is left; without the leaver alone the member counts"""
        assert not users_manager.has_active_member_besides(GROUP, [LEAVER, MEMBER])
        assert users_manager.has_active_member_besides(GROUP, [LEAVER])
