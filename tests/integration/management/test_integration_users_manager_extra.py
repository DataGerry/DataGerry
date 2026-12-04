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
Integration tests for the query + group-membership surface of UsersManager

Complements test_integration_users_crud.py by pinning the read helpers (``get_user_by``,
``get_user_lookup``) and the group-delete redistribution
(``handle_users_on_group_delete``: MOVE reassigns members, a MOVE with no target raises an update
error, DELETE removes members, an admin member refuses deletion, an empty group is a no-op) against a
real MongoDB. Also covers the manager's error-wrapping (every CRUD path maps an underlying BaseManager failure to
its typed UsersManager error, and lets a programming error through as itself) by patching the BaseManager
primitives to raise. And the listing by group: ``iterate`` with ``{group_ids: <id>}`` finds a user by any of its
groups and counts each once - the user list's group filter.
"""
from datetime import datetime, timezone
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager.query_builder.builder_parameters import BuilderParameters
from cmdb.manager.users_manager import UsersManager
from cmdb.models.group_model import GroupDeleteMode
from cmdb.models.user_model import CmdbUser

from cmdb.errors.manager import (
    BaseManagerDeleteError,
    BaseManagerGetError,
    BaseManagerInsertError,
    BaseManagerIterationError,
    BaseManagerUpdateError,
)
from cmdb.errors.manager.users_manager import (
    UsersManagerGetError,
    UsersManagerInsertError,
    UsersManagerUpdateError,
    UsersManagerDeleteError,
    UsersManagerIterationError,
)
# -------------------------------------------------------------------------------------------------------------------- #

ADMIN_USER_ID: int = 1

SRC_GROUP_ID: int = 9910
DST_GROUP_ID: int = 9911
EMPTY_GROUP_ID: int = 9912

USER_A: int = 9901
USER_B: int = 9902
USER_C: int = 9903
MISSING_USER_ID: int = 9999

USER_A_EMAIL: str = 'user-a@example.com'

ALL_USER_IDS: list[int] = [USER_A, USER_B, USER_C]


def _user_data(public_id: int, group_id: int, email: str | None = None) -> dict[str, Any]:
    """Builds a minimal CmdbUser payload acceptable to ``UsersManager.insert_user``."""
    return {
        'public_id': public_id,
        'user_name': f'user-{public_id}',
        'active': True,
        'group_ids': [group_id],
        'api_level': 0,
        'registration_time': datetime.now(timezone.utc),
        'email': email,
    }


@pytest.fixture(name='users_manager')
def fixture_users_manager(database_manager: MongoDatabaseManager) -> UsersManager:
    """Provides a UsersManager wired to the test database."""
    return UsersManager(database_manager)


@pytest.fixture(autouse=True)
def _cleanup(database_manager: MongoDatabaseManager, database_name: str):
    """Removes any test users seeded by a test, before and after each test."""
    def _purge() -> None:
        database_manager.get_collection(CmdbUser.COLLECTION, database_name)\
            .delete_many({'public_id': {'$in': ALL_USER_IDS}})

    _purge()
    yield
    _purge()


def _seed(users_manager: UsersManager, public_id: int, group_id: int, email: str | None = None) -> None:
    """Inserts a user directly through the manager."""
    users_manager.insert_user(_user_data(public_id, group_id, email))


def _raiser(exc: Exception):
    """Returns a function that ignores its args and raises the given exception."""
    def _fail(*_args, **_kwargs):
        raise exc
    return _fail


class TestIterateByGroup:
    """The group filter of the user list, on real multikey data."""

    @staticmethod
    def _member_ids(users_manager: UsersManager, group_id: int) -> tuple[list[int], int]:
        """The seeded members iterate answers for one group, and its total"""
        result = users_manager.iterate(BuilderParameters(
            criteria={'group_ids': group_id, 'public_id': {'$in': ALL_USER_IDS}}, limit=0,
        ))

        return sorted(user.public_id for user in result.results), result.total

    def test_a_user_is_found_by_any_of_its_groups(self, users_manager: UsersManager) -> None:
        """A in SRC + DST, B in DST only: SRC answers A, DST answers both - each once"""
        users_manager.insert_user({**_user_data(USER_A, SRC_GROUP_ID), 'group_ids': [SRC_GROUP_ID, DST_GROUP_ID]})
        _seed(users_manager, USER_B, DST_GROUP_ID)

        assert self._member_ids(users_manager, SRC_GROUP_ID) == ([USER_A], 1)
        assert self._member_ids(users_manager, DST_GROUP_ID) == ([USER_A, USER_B], 2)

    def test_a_group_nobody_is_in_answers_nothing(self, users_manager: UsersManager) -> None:
        """No member, total 0"""
        _seed(users_manager, USER_A, SRC_GROUP_ID)

        assert self._member_ids(users_manager, EMPTY_GROUP_ID) == ([], 0)


class TestReadHelpers:
    """get_user_by / get_user_lookup resolve the seeded users."""

    def test_get_user_by_returns_match(self, users_manager: UsersManager) -> None:
        """get_user_by resolves a user through a non-id query field."""
        _seed(users_manager, USER_A, SRC_GROUP_ID, USER_A_EMAIL)

        result = users_manager.get_user_by({'email': USER_A_EMAIL})

        assert isinstance(result, CmdbUser)
        assert result.public_id == USER_A

    def test_get_user_by_returns_none_when_absent(self, users_manager: UsersManager) -> None:
        """get_user_by returns None when nothing matches."""
        assert users_manager.get_user_by({'email': 'nobody@example.com'}) is None

    def test_get_user_lookup_maps_id_to_user(self, users_manager: UsersManager) -> None:
        """get_user_lookup returns a public_id -> CmdbUser mapping for the requested ids."""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, SRC_GROUP_ID)

        lookup = users_manager.get_user_lookup([USER_A, USER_B])

        assert set(lookup) == {USER_A, USER_B}
        assert all(isinstance(user, CmdbUser) for user in lookup.values())


class TestHandleUsersOnGroupDelete:
    """handle_users_on_group_delete redistributes or removes a deleted group's members."""

    def test_move_reassigns_members(self, users_manager: UsersManager) -> None:
        """MOVE reassigns every member of the source group to the target group."""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, SRC_GROUP_ID)

        users_manager.handle_users_on_group_delete(SRC_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID)

        assert users_manager.get_user(USER_A).group_ids == [DST_GROUP_ID]
        assert users_manager.get_user(USER_B).group_ids == [DST_GROUP_ID]

    def test_move_without_target_raises_update_error(self, users_manager: UsersManager) -> None:
        """A MOVE with no target group raises UsersManagerUpdateError (not a delete error)."""
        _seed(users_manager, USER_A, SRC_GROUP_ID)

        with pytest.raises(UsersManagerUpdateError):
            users_manager.handle_users_on_group_delete(SRC_GROUP_ID, GroupDeleteMode.MOVE, None)

    def test_delete_removes_members(self, users_manager: UsersManager) -> None:
        """DELETE removes every member of the group."""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, SRC_GROUP_ID)

        users_manager.handle_users_on_group_delete(SRC_GROUP_ID, GroupDeleteMode.DELETE, None)

        assert users_manager.get_user(USER_A) is None
        assert users_manager.get_user(USER_B) is None

    def test_delete_refused_when_admin_is_member(
        self,
        users_manager: UsersManager,
        database_manager: MongoDatabaseManager,
        database_name: str,
    ) -> None:
        """DELETE refuses (and deletes nothing) when the bootstrap admin is a member of the group."""
        collection = database_manager.get_collection(CmdbUser.COLLECTION, database_name)
        original_admin = collection.find_one({'public_id': ADMIN_USER_ID})
        original_group_ids = original_admin['group_ids']

        _seed(users_manager, USER_A, SRC_GROUP_ID)
        collection.update_one({'public_id': ADMIN_USER_ID}, {'$set': {'group_ids': [SRC_GROUP_ID]}})
        try:
            with pytest.raises(UsersManagerDeleteError):
                users_manager.handle_users_on_group_delete(SRC_GROUP_ID, GroupDeleteMode.DELETE, None)

            # the guard fires before any deletion, so the member is untouched
            assert users_manager.get_user(USER_A) is not None
        finally:
            collection.update_one({'public_id': ADMIN_USER_ID}, {'$set': {'group_ids': original_group_ids}})

    def test_empty_group_is_noop(self, users_manager: UsersManager) -> None:
        """A group with no members returns without error."""
        assert users_manager.handle_users_on_group_delete(EMPTY_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID) is None

    def test_member_lookup_failure_wraps_as_get_error(self, users_manager: UsersManager, monkeypatch) -> None:
        """A BaseManager failure fetching the group's members is converted, not leaked to the route."""
        monkeypatch.setattr(users_manager, 'find', _raiser(BaseManagerGetError('boom')))

        with pytest.raises(UsersManagerGetError):
            users_manager.handle_users_on_group_delete(SRC_GROUP_ID, GroupDeleteMode.DELETE, None)


class TestErrorWrapping:
    """Every CRUD path maps an underlying BaseManager failure to its typed UsersManager error."""

    def test_insert_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """insert_user wraps a failure as UsersManagerInsertError."""
        monkeypatch.setattr(users_manager, 'insert', _raiser(BaseManagerInsertError('x')))

        with pytest.raises(UsersManagerInsertError):
            users_manager.insert_user(_user_data(USER_A, SRC_GROUP_ID))

    def test_get_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """get_user wraps a failure as UsersManagerGetError."""
        monkeypatch.setattr(users_manager, 'get_one', _raiser(BaseManagerGetError('x')))

        with pytest.raises(UsersManagerGetError):
            users_manager.get_user(USER_A)

    def test_get_by_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """get_user_by wraps a failure as UsersManagerGetError."""
        monkeypatch.setattr(users_manager, 'get_one_by', _raiser(BaseManagerGetError('x')))

        with pytest.raises(UsersManagerGetError):
            users_manager.get_user_by({'email': USER_A_EMAIL})

    def test_iterate_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """iterate wraps a failure as UsersManagerIterationError."""
        monkeypatch.setattr(users_manager, 'iterate_query',
                            _raiser(BaseManagerIterationError('x')))

        with pytest.raises(UsersManagerIterationError):
            users_manager.iterate(BuilderParameters(criteria={}))

    def test_update_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """update_user wraps a failure as UsersManagerUpdateError."""
        monkeypatch.setattr(users_manager, 'update', _raiser(BaseManagerUpdateError('x')))

        with pytest.raises(UsersManagerUpdateError):
            users_manager.update_user(USER_A, _user_data(USER_A, SRC_GROUP_ID))

    def test_delete_wraps(self, users_manager: UsersManager, monkeypatch) -> None:
        """delete_user wraps a failure as UsersManagerDeleteError."""
        monkeypatch.setattr(users_manager, 'delete', _raiser(BaseManagerDeleteError('x')))

        with pytest.raises(UsersManagerDeleteError):
            users_manager.delete_user(USER_A)

    @pytest.mark.parametrize('primitive, call', [
        ('insert', lambda manager: manager.insert_user(_user_data(USER_A, SRC_GROUP_ID))),
        ('get_one', lambda manager: manager.get_user(USER_A)),
        ('get_one_by', lambda manager: manager.get_user_by({'email': USER_A_EMAIL})),
        ('update', lambda manager: manager.update_user(USER_A, _user_data(USER_A, SRC_GROUP_ID))),
        ('delete', lambda manager: manager.delete_user(USER_A)),
    ], ids=['insert_user', 'get_user', 'get_user_by', 'update_user', 'delete_user'])
    def test_a_programming_error_propagates(self, users_manager: UsersManager, monkeypatch,
                                            primitive: str, call: Any) -> None:
        """Not a failure of the call: it reaches the route as itself, which answers 500 instead of 400"""
        monkeypatch.setattr(users_manager, primitive, _raiser(TypeError('bug')))

        with pytest.raises(TypeError, match='bug'):
            call(users_manager)

    def test_an_unreadable_stored_user_is_a_get_error(self, users_manager: UsersManager) -> None:
        """A stored document the model refuses (no user_name) is the read's error, refused at login like no user"""
        # Written past the collection's validator, the way a drifted document got there
        users_manager.dbm.get_collection(CmdbUser.COLLECTION, users_manager.db_name).insert_one(
            {'public_id': USER_C, 'active': True}, bypass_document_validation=True,
        )

        with pytest.raises(UsersManagerGetError):
            users_manager.get_user(USER_C)


class TestGetMinimalUsersByIds:
    """get_minimal_users_by_ids returns a minimal projection for the requested ids in one query."""

    def test_returns_minimal_projection_for_requested_ids(self, users_manager: UsersManager) -> None:
        """Only the display fields are returned, for exactly the existing requested users."""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, SRC_GROUP_ID)

        result = users_manager.get_minimal_users_by_ids([USER_A, USER_B, MISSING_USER_ID])

        by_id = {user['public_id']: user for user in result}
        # the missing id is simply absent
        assert set(by_id) == {USER_A, USER_B}
        # only minimal display fields are ever exposed - never password / group_id / etc.
        assert set(by_id[USER_A]) <= {'public_id', 'first_name', 'last_name', 'image', 'user_name'}
        assert by_id[USER_A]['public_id'] == USER_A
        assert 'user_name' in by_id[USER_A]

    def test_empty_ids_returns_empty_without_query(self, users_manager: UsersManager) -> None:
        """No ids yields an empty list."""
        assert users_manager.get_minimal_users_by_ids([]) == []


class TestHasOtherActiveMember:
    """The last-administrator guard's question, against the real collection."""

    def test_another_active_member_counts(self, users_manager: UsersManager) -> None:
        """Two active members: each has another"""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, SRC_GROUP_ID)

        assert users_manager.has_other_active_member(SRC_GROUP_ID, USER_A) is True

    def test_the_user_itself_does_not_count(self, users_manager: UsersManager) -> None:
        """The only member has no other"""
        _seed(users_manager, USER_A, SRC_GROUP_ID)

        assert users_manager.has_other_active_member(SRC_GROUP_ID, USER_A) is False

    def test_an_inactive_member_does_not_count(self, users_manager: UsersManager) -> None:
        """A deactivated member could not administrate"""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        users_manager.insert_user({**_user_data(USER_B, SRC_GROUP_ID), 'active': False})

        assert users_manager.has_other_active_member(SRC_GROUP_ID, USER_A) is False

    def test_a_member_of_another_group_does_not_count(self, users_manager: UsersManager) -> None:
        """Only the named group's members"""
        _seed(users_manager, USER_A, SRC_GROUP_ID)
        _seed(users_manager, USER_B, DST_GROUP_ID)

        assert users_manager.has_other_active_member(SRC_GROUP_ID, USER_A) is False

