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
Unit tests for cmdb.manager.users_manager.UsersManager

Pure tests: no Mongo. Each method is driven against a ``MagicMock(spec=UsersManager)`` with its
database primitives (find / get_one / get_one_by / insert / update / update_many / delete /
delete_many / delete_many_from_other_collection) stubbed, so only the manager's own behaviour is
exercised - the projections it reads with, the queries it builds, the admin refusals, the settings
cascade and the mapping of every BaseManager failure onto this manager's error family.

The group-delete redistribution gets the most attention here, because a mistake in it is silent: a
user left pointing at a deleted group still authenticates but is refused every right (see
``route_utils.user_has_right``, which resolves their group to None). The same paths also run
against real MongoDB in the integration tier.
"""
# pylint: disable=protected-access
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from pymongo import UpdateOne

from cmdb.class_schema.user_model.cmdb_user_schema import MAX_GROUPS_PER_USER
from cmdb.manager.base_manager import BaseManager
from cmdb.manager.users_manager import UsersManager, without_password_digest
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.users_manager_constants import (
    PASSWORD_EXCLUSION_PROJECTION,
    MINIMAL_USER_PROJECTION,
    USER_ID_PROJECTION,
    WITHOUT_PASSWORD_PROJECTION,
)
from cmdb.models.group_model import GroupDeleteMode
from cmdb.models.settings_model import CmdbUserSetting, UserSettingKey
from cmdb.models.user_model import CmdbUser

from cmdb.utils import find_cause
from cmdb.errors.database import (
    DocumentDuplicateKeyError,
    DocumentInsertDuplicateKeyError,
    DocumentLockTimeoutError,
    DocumentNetworkError,
)
from cmdb.errors.manager import (
    BaseManagerDeleteError,
    BaseManagerGetError,
    BaseManagerInsertError,
    BaseManagerIterationError,
    BaseManagerUpdateError,
)
from cmdb.errors.models.cmdb_user import CmdbUserInitFromDataError, CmdbUserToJsonError
from cmdb.errors.manager.users_manager import (
    UsersManagerActionError,
    UsersManagerAdminMemberError,
    UsersManagerDeleteError,
    UsersManagerGetError,
    UsersManagerInsertError,
    UsersManagerIterationError,
    UsersManagerUpdateError,
)
# -------------------------------------------------------------------------------------------------------------------- #

USER_ID: int = 42
OTHER_USER_ID: int = 43
SRC_GROUP_ID: int = 9910
DST_GROUP_ID: int = 9911

SAMPLE_USER_DICT: dict[str, Any] = {
    'public_id': USER_ID,
    'user_name': 'tester',
    'active': True,
    'group_ids': [SRC_GROUP_ID],
}


def _mock_manager() -> MagicMock:
    """A MagicMock standing in for a UsersManager instance."""
    return MagicMock(spec=UsersManager)


def _user(public_id: int = USER_ID) -> CmdbUser:
    """A CmdbUser carrying only what these tests read off it."""
    return CmdbUser(public_id=public_id, user_name=f'user-{public_id}', active=True, group_ids=[SRC_GROUP_ID])


# -------------------------------------------------------------------------------------------------------------------- #
#                                                       __init__                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestInit:
    """Wiring the manager onto its collection."""

    def test_binds_the_user_collection(self) -> None:
        """Every read and write below targets whatever collection is set here."""
        manager = UsersManager(MagicMock())

        assert manager.collection == CmdbUser.COLLECTION

    def test_the_constructor_catches_nothing(self) -> None:
        """Building the manager touches no database: a failure in it is a programming error and propagates"""
        with patch.object(BaseManager, '__init__', side_effect=RuntimeError('no connection')):
            with pytest.raises(RuntimeError, match='no connection'):
                UsersManager(MagicMock())


# -------------------------------------------------------------------------------------------------------------------- #
#                                              get_minimal_users_by_ids                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGetMinimalUsersByIds:
    """The display-only read: one query, a fixed projection, and no query at all for no ids."""

    def test_no_ids_skips_the_query(self) -> None:
        """An empty id list must not become {'$in': []}, which would be a pointless round-trip."""
        mgr = _mock_manager()

        assert UsersManager.get_minimal_users_by_ids(mgr, []) == []
        mgr.find.assert_not_called()

    def test_reads_with_the_minimal_projection(self) -> None:
        """The password digest and the rest of the account record must not leave the database."""
        mgr = _mock_manager()
        mgr.find.return_value = [{'public_id': USER_ID}]

        result = UsersManager.get_minimal_users_by_ids(mgr, [USER_ID, OTHER_USER_ID])

        mgr.find.assert_called_once_with(
            criteria={'public_id': {'$in': [USER_ID, OTHER_USER_ID]}},
            projection=MINIMAL_USER_PROJECTION,
        )
        assert result == [{'public_id': USER_ID}]

    def test_wraps_a_read_failure(self) -> None:
        """A BaseManagerGetError must not reach the route, which has no arm for it (500)."""
        mgr = _mock_manager()
        mgr.find.side_effect = BaseManagerGetError('boom')

        with pytest.raises(UsersManagerGetError):
            UsersManager.get_minimal_users_by_ids(mgr, [USER_ID])


# -------------------------------------------------------------------------------------------------------------------- #
#                                                     insert_user                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
class TestInsertUser:
    """A CmdbUser is serialised first; a dict is stored as given."""

    def test_serialises_a_cmdb_user(self) -> None:
        """The model instance is converted, never handed to pymongo as an object."""
        mgr = _mock_manager()
        mgr.insert.return_value = USER_ID

        result = UsersManager.insert_user(mgr, _user())

        assert result == USER_ID
        assert isinstance(mgr.insert.call_args.args[0], dict)

    def test_stores_a_dict_unchanged(self) -> None:
        """A dict payload reaches insert as-is."""
        mgr = _mock_manager()
        mgr.insert.return_value = USER_ID

        UsersManager.insert_user(mgr, dict(SAMPLE_USER_DICT))

        mgr.insert.assert_called_once_with(SAMPLE_USER_DICT, id_from_counter=False)

    def test_wraps_an_insert_failure(self) -> None:
        """A failed insert surfaces as this manager's insert error, carrying the failure itself."""
        mgr = _mock_manager()
        failure = BaseManagerInsertError('insert failed')
        mgr.insert.side_effect = failure

        with pytest.raises(UsersManagerInsertError) as caught:
            UsersManager.insert_user(mgr, dict(SAMPLE_USER_DICT))

        assert caught.value.args[0] is failure

    def test_a_duplicate_user_name_is_findable_by_type_beneath_the_insert_error(self) -> None:
        """The route's abort_if_duplicate looks for exactly this: the typed refusal in the cause chain."""
        mgr = _mock_manager()
        refusal = DocumentInsertDuplicateKeyError('duplicate', key_pattern={'user_name': 1})
        # What BaseManager.insert raises for it: the refusal wrapped once, chained
        wrapped = BaseManagerInsertError(refusal)
        wrapped.__cause__ = refusal
        mgr.insert.side_effect = wrapped

        with pytest.raises(UsersManagerInsertError) as caught:
            UsersManager.insert_user(mgr, dict(SAMPLE_USER_DICT))

        assert find_cause(caught.value, DocumentDuplicateKeyError) is refusal

    @pytest.mark.parametrize('failure', [
        DocumentNetworkError('connection lost'),
        DocumentLockTimeoutError('lock timeout'),
    ], ids=['network', 'lock-timeout'])
    def test_a_transient_failure_is_raised_unwrapped(self, failure: Exception) -> None:
        """Not the insert error the route answers: a lock timeout or an outage is no fault of the user."""
        mgr = _mock_manager()
        mgr.insert.side_effect = failure

        with pytest.raises(type(failure)) as caught:
            UsersManager.insert_user(mgr, dict(SAMPLE_USER_DICT))

        assert caught.value is failure


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  get_user / get_user_by                                              #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGetUser:
    """Reading one user by public_id."""

    def test_deserialises_the_document(self) -> None:
        """The route layer expects a CmdbUser, not the raw document."""
        mgr = _mock_manager()
        mgr.get_one.return_value = dict(SAMPLE_USER_DICT)

        result = UsersManager.get_user(mgr, USER_ID)

        assert isinstance(result, CmdbUser)
        assert result.public_id == USER_ID

    def test_a_missing_user_is_none_not_an_error(self) -> None:
        """user_has_right and the delete route both branch on None; an error would be a 500."""
        mgr = _mock_manager()
        mgr.get_one.return_value = None

        assert UsersManager.get_user(mgr, USER_ID) is None

    def test_wraps_a_read_failure(self) -> None:
        """A failure is not a missing user - the two must stay distinguishable."""
        mgr = _mock_manager()
        mgr.get_one.side_effect = BaseManagerGetError('boom')

        with pytest.raises(UsersManagerGetError):
            UsersManager.get_user(mgr, USER_ID)


class TestGetUserBy:
    """Reading one user by an arbitrary query - the login path's lookup."""

    def test_delegates_to_get_one_by(self) -> None:
        """Find-one-or-None belongs to BaseManager; this method must not re-implement it."""
        mgr = _mock_manager()
        mgr.get_one_by.return_value = dict(SAMPLE_USER_DICT)

        result = UsersManager.get_user_by(mgr, {'user_name': 'tester'})

        mgr.get_one_by.assert_called_once_with({'user_name': 'tester'})
        assert isinstance(result, CmdbUser)

    def test_a_missing_user_is_none(self) -> None:
        """No match is None - not an exception, and not a fabricated user."""
        mgr = _mock_manager()
        mgr.get_one_by.return_value = None

        assert UsersManager.get_user_by(mgr, {'user_name': 'nobody'}) is None

    def test_wraps_a_read_failure(self) -> None:
        """An outage must not be reported to the caller as 'no such user'."""
        mgr = _mock_manager()
        mgr.get_one_by.side_effect = BaseManagerGetError('boom')

        with pytest.raises(UsersManagerGetError):
            UsersManager.get_user_by(mgr, {'user_name': 'tester'})


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   get_user_lookup                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGetUserLookup:
    """The bulk author/editor lookup behind the type overview and the object render."""

    def test_keys_the_result_by_public_id(self) -> None:
        """Consumers index this by author_id, so the key must be the user's public_id."""
        mgr = _mock_manager()
        mgr.find.return_value = [dict(SAMPLE_USER_DICT), {**SAMPLE_USER_DICT, 'public_id': OTHER_USER_ID}]

        result = UsersManager.get_user_lookup(mgr, [USER_ID, OTHER_USER_ID])

        assert sorted(result) == [USER_ID, OTHER_USER_ID]
        assert all(isinstance(user, CmdbUser) for user in result.values())

    def test_reads_every_id_in_one_query(self) -> None:
        """One $in, not one query per author - this runs for every row of a listing."""
        mgr = _mock_manager()
        mgr.find.return_value = []

        UsersManager.get_user_lookup(mgr, [USER_ID, OTHER_USER_ID])

        mgr.find.assert_called_once_with(
            criteria={'public_id': {'$in': [USER_ID, OTHER_USER_ID]}}, projection=WITHOUT_PASSWORD_PROJECTION,
        )

    def test_the_password_digest_stays_in_the_database(self) -> None:
        """A lookup only shows and judges users - the digest is projected out"""
        assert WITHOUT_PASSWORD_PROJECTION == {'password': 0, '_id': 0}

    def test_takes_any_iterable_of_ids(self) -> None:
        """The type overview hands a set"""
        mgr = _mock_manager()
        mgr.find.return_value = []

        UsersManager.get_user_lookup(mgr, {USER_ID})

        assert mgr.find.call_args.kwargs['criteria'] == {'public_id': {'$in': [USER_ID]}}

    def test_a_document_without_a_public_id_is_an_unreadable_user(self) -> None:
        """Keyed by the built user, so it fails as the lookup's error, not as a raw KeyError"""
        mgr = _mock_manager()
        mgr.find.return_value = [{key: value for key, value in SAMPLE_USER_DICT.items() if key != 'public_id'}]

        with pytest.raises(UsersManagerGetError) as caught:
            UsersManager.get_user_lookup(mgr, [USER_ID])

        assert isinstance(caught.value.args[0], CmdbUserInitFromDataError)

    def test_wraps_a_read_failure(self) -> None:
        """Its callers' error maps know UsersManagerGetError; a BaseManager error becomes a 500."""
        mgr = _mock_manager()
        mgr.find.side_effect = BaseManagerGetError('boom')

        with pytest.raises(UsersManagerGetError):
            UsersManager.get_user_lookup(mgr, [USER_ID])


# -------------------------------------------------------------------------------------------------------------------- #
#                                                       iterate                                                        #
# -------------------------------------------------------------------------------------------------------------------- #
class TestIterate:
    """The paged read behind GET /users."""

    def test_returns_the_total_alongside_the_page(self) -> None:
        """The pager needs the match count, not the page length."""
        mgr = _mock_manager()
        mgr.iterate_query.return_value = ([dict(SAMPLE_USER_DICT)], 17)

        result = UsersManager.iterate(mgr, MagicMock())

        assert result.total == 17
        assert len(result.results) == 1

    def test_wraps_an_iteration_failure(self) -> None:
        """A bad filter has to surface as this manager's iteration error."""
        mgr = _mock_manager()
        mgr.iterate_query.side_effect = BaseManagerIterationError('bad pipeline')

        with pytest.raises(UsersManagerIterationError):
            UsersManager.iterate(mgr, MagicMock())

    def test_the_digest_is_projected_away_ahead_of_the_client_criteria(self) -> None:
        """The criteria the query is built from start with the projection - rows and count alike."""
        mgr = _mock_manager()
        mgr.iterate_query.return_value = ([], 0)
        builder_params = BuilderParameters(criteria=[{'$addFields': {'first_name': '$password'}}])

        UsersManager.iterate(mgr, builder_params)

        assert mgr.iterate_query.call_args.args[0].get_criteria() == [
            {'$project': PASSWORD_EXCLUSION_PROJECTION}, {'$addFields': {'first_name': '$password'}},
        ]


class TestWithoutPasswordDigest:
    """The criteria of a user list behind the digest projection"""

    def test_a_filter_becomes_a_match_behind_the_projection(self) -> None:
        """A dict filter"""
        assert without_password_digest({'user_name': 'a'}) == [
            {'$project': PASSWORD_EXCLUSION_PROJECTION}, {'$match': {'user_name': 'a'}},
        ]

    def test_stages_follow_the_projection(self) -> None:
        """The client's stages, in their order"""
        stages: list[dict[str, Any]] = [{'$match': {'active': True}}, {'$sort': {'user_name': 1}}]

        assert without_password_digest(stages) == [{'$project': PASSWORD_EXCLUSION_PROJECTION}, *stages]

    def test_an_empty_filter_is_the_projection_alone(self) -> None:
        """No empty $match"""
        assert without_password_digest({}) == [{'$project': PASSWORD_EXCLUSION_PROJECTION}]

    def test_the_projection_drops_only_the_digest(self) -> None:
        """An exclusion of the one key - every other key stays"""
        assert PASSWORD_EXCLUSION_PROJECTION == {'password': 0}


# -------------------------------------------------------------------------------------------------------------------- #
#                                                     update_user                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
class TestUpdateUser:
    """Writing one user."""

    def test_matches_on_public_id(self) -> None:
        """Matching on anything else could rewrite the wrong account."""
        mgr = _mock_manager()

        UsersManager.update_user(mgr, USER_ID, dict(SAMPLE_USER_DICT))

        mgr.update.assert_called_once_with(criteria={'public_id': USER_ID}, data=SAMPLE_USER_DICT)

    def test_serialises_a_cmdb_user(self) -> None:
        """A model instance is converted before it reaches the driver."""
        mgr = _mock_manager()

        UsersManager.update_user(mgr, USER_ID, _user())

        assert isinstance(mgr.update.call_args.kwargs['data'], dict)

    def test_wraps_an_update_failure(self) -> None:
        """The route maps this to its own 400."""
        mgr = _mock_manager()
        mgr.update.side_effect = BaseManagerUpdateError('boom')

        with pytest.raises(UsersManagerUpdateError):
            UsersManager.update_user(mgr, USER_ID, dict(SAMPLE_USER_DICT))


# -------------------------------------------------------------------------------------------------------------------- #
#                                            delete_user / _delete_user_settings                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestDeleteUser:
    """Deleting one user, and taking its settings with it."""

    def test_refuses_the_admin_user(self) -> None:
        """The bootstrap admin is the only account that can always administer the system."""
        mgr = _mock_manager()

        with pytest.raises(UsersManagerDeleteError):
            UsersManager.delete_user(mgr, CmdbUser.ADMIN_PUBLIC_ID)

        mgr.delete.assert_not_called()
        mgr.delete_many_from_other_collection.assert_not_called()

    def test_deletes_by_public_id_and_reports_the_outcome(self) -> None:
        """The route answers 200 on the strength of this boolean."""
        mgr = _mock_manager()
        mgr.delete.return_value = True

        assert UsersManager.delete_user(mgr, USER_ID) is True
        mgr.delete.assert_called_once_with({'public_id': USER_ID})

    def test_cascades_into_the_settings_collection(self) -> None:
        """Nothing else prunes user settings, so a skipped cascade orphans them forever."""
        mgr = _mock_manager()
        mgr.delete.return_value = True

        UsersManager.delete_user(mgr, USER_ID)

        mgr._delete_user_settings.assert_called_once_with([USER_ID])

    def test_wraps_a_delete_failure(self) -> None:
        """A driver failure becomes this manager's delete error."""
        mgr = _mock_manager()
        mgr.delete.side_effect = BaseManagerDeleteError('boom')

        with pytest.raises(UsersManagerDeleteError):
            UsersManager.delete_user(mgr, USER_ID)

    def test_a_failing_cascade_is_reported(self) -> None:
        """Silently swallowing it would report a clean delete that left rows behind."""
        mgr = _mock_manager()
        mgr.delete.return_value = True
        mgr._delete_user_settings.side_effect = BaseManagerDeleteError('boom')

        with pytest.raises(UsersManagerDeleteError):
            UsersManager.delete_user(mgr, USER_ID)


class TestDeleteUserSettings:
    """The cross-collection cascade itself."""

    def test_no_ids_skips_the_query(self) -> None:
        """An empty $in would delete nothing but still cost a round-trip."""
        mgr = _mock_manager()

        UsersManager._delete_user_settings(mgr, [])

        mgr.delete_many_from_other_collection.assert_not_called()

    def test_targets_the_settings_collection_by_user_id(self) -> None:
        """Settings reference their user by public_id only - there is no back-reference to follow."""
        mgr = _mock_manager()

        UsersManager._delete_user_settings(mgr, [USER_ID, OTHER_USER_ID])

        mgr.delete_many_from_other_collection.assert_called_once_with(
            CmdbUserSetting.COLLECTION,
            {UserSettingKey.USER_ID.value: {'$in': [USER_ID, OTHER_USER_ID]}},
        )


# -------------------------------------------------------------------------------------------------------------------- #
#                                            handle_users_on_group_delete                                              #
# -------------------------------------------------------------------------------------------------------------------- #
class TestHandleUsersOnGroupDeleteDispatch:
    """Who loses the group, who is moved or deleted - and what happens when the answer is 'neither'."""

    SOLE_ONLY: tuple[list[int], list[int]] = ([USER_ID], [USER_ID])
    SHARED_AND_SOLE: tuple[list[int], list[int]] = ([USER_ID, OTHER_USER_ID], [USER_ID])

    def test_move_puts_the_sole_members_into_the_target(self) -> None:
        """MOVE must not delete anybody."""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID,
                                                  self.SOLE_ONLY)

        mgr.move_users.assert_called_once_with([USER_ID], SRC_GROUP_ID, DST_GROUP_ID)
        mgr.delete_users.assert_not_called()

    def test_delete_deletes_the_sole_members(self) -> None:
        """DELETE must not move anybody."""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.DELETE, None, self.SOLE_ONLY)

        mgr.delete_users.assert_called_once_with([USER_ID])
        mgr.move_users.assert_not_called()

    @pytest.mark.parametrize('action', [GroupDeleteMode.MOVE, GroupDeleteMode.DELETE, None])
    def test_a_member_in_other_groups_only_loses_the_group(self, action: GroupDeleteMode | None) -> None:
        """Whatever the action: the shared member is taken out, never moved or deleted"""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, action, DST_GROUP_ID, ([OTHER_USER_ID], []))

        mgr.remove_group_from_users.assert_called_once_with([OTHER_USER_ID], SRC_GROUP_ID)
        assert mgr.move_users.call_args is None or mgr.move_users.call_args.args[0] == []
        assert mgr.delete_users.call_args is None or mgr.delete_users.call_args.args[0] == []

    def test_shared_and_sole_members_are_told_apart(self) -> None:
        """The sole member is moved, the shared one only taken out"""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID,
                                                  self.SHARED_AND_SOLE)

        mgr.remove_group_from_users.assert_called_once_with([OTHER_USER_ID], SRC_GROUP_ID)
        mgr.move_users.assert_called_once_with([USER_ID], SRC_GROUP_ID, DST_GROUP_ID)

    def test_the_given_member_ids_are_written_and_not_re_read(self) -> None:
        """The ids the caller recorded the undo for are the ids the write selects."""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID,
                                                  ([USER_ID, OTHER_USER_ID], [USER_ID, OTHER_USER_ID]))

        mgr.read_group_members.assert_not_called()
        assert mgr.move_users.call_args.args[0] == [USER_ID, OTHER_USER_ID]

    def test_without_member_ids_they_are_read(self) -> None:
        """The standalone call reads the members and the sole ones itself."""
        mgr = _mock_manager()
        mgr.read_group_members.return_value = ([USER_ID], [USER_ID])

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.DELETE, None)

        mgr.read_group_members.assert_called_once_with(SRC_GROUP_ID)
        mgr.delete_users.assert_called_once_with([USER_ID])

    @pytest.mark.parametrize('action', ['BOGUS', 'null', '', 'move', None])
    def test_an_unsupported_action_for_sole_members_refuses_instead_of_no_op(self, action: Any) -> None:
        """Falling through silently would delete the group and leave the sole members with no group."""
        mgr = _mock_manager()

        with pytest.raises(UsersManagerActionError):
            UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, action, DST_GROUP_ID, self.SOLE_ONLY)

        mgr.remove_group_from_users.assert_not_called()
        mgr.move_users.assert_not_called()
        mgr.delete_users.assert_not_called()

    def test_no_action_without_sole_members_passes(self) -> None:
        """Nobody would be left without a group"""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, None, None, ([OTHER_USER_ID], []))

        mgr.remove_group_from_users.assert_called_once_with([OTHER_USER_ID], SRC_GROUP_ID)

    def test_the_string_form_of_the_enum_still_dispatches(self) -> None:
        """Flask hands query values over as strings; GroupDeleteMode is a str enum for that reason."""
        mgr = _mock_manager()

        UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, 'MOVE', DST_GROUP_ID, self.SOLE_ONLY)

        mgr.move_users.assert_called_once_with([USER_ID], SRC_GROUP_ID, DST_GROUP_ID)


class TestHandleUsersOnGroupDeleteErrorMapping:
    """Every BaseManager failure has to arrive at the route as a UsersManager error."""

    SOLE_ONLY: tuple[list[int], list[int]] = ([USER_ID], [USER_ID])

    def test_a_base_update_error_becomes_an_update_error(self) -> None:
        """A failed move, carrying its cause."""
        mgr = _mock_manager()
        mgr.move_users.side_effect = BaseManagerUpdateError('boom')

        with pytest.raises(UsersManagerUpdateError):
            UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.MOVE, DST_GROUP_ID,
                                                      self.SOLE_ONLY)

    def test_a_failed_removal_is_an_update_error(self) -> None:
        """Taking the group out of a shared member's list fails like a move"""
        mgr = _mock_manager()
        mgr.remove_group_from_users.side_effect = BaseManagerUpdateError('boom')

        with pytest.raises(UsersManagerUpdateError):
            UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, None, None, ([OTHER_USER_ID], []))

    def test_a_base_delete_error_becomes_a_delete_error(self) -> None:
        """Same for a failed member delete."""
        mgr = _mock_manager()
        mgr.delete_users.side_effect = BaseManagerDeleteError('boom')

        with pytest.raises(UsersManagerDeleteError) as caught:
            UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.DELETE, None,
                                                      self.SOLE_ONLY)

        assert not isinstance(caught.value, UsersManagerAdminMemberError)

    @pytest.mark.parametrize(
        'raised',
        [UsersManagerAdminMemberError('admin'), UsersManagerUpdateError('no target')],
        ids=['admin', 'update'],
    )
    def test_this_managers_own_errors_pass_through_unchanged(self, raised: Exception) -> None:
        """Re-wrapping would lose which rule fired, and the route answers a different message per rule."""
        mgr = _mock_manager()
        mgr.delete_users.side_effect = raised

        with pytest.raises(type(raised)) as excinfo:
            UsersManager.handle_users_on_group_delete(mgr, SRC_GROUP_ID, GroupDeleteMode.DELETE, None,
                                                      self.SOLE_ONLY)

        assert excinfo.value is raised


class TestSoleMembers:
    """The members whose only group a UserGroup is."""

    def test_the_criteria_is_the_whole_list_equal_to_the_group(self) -> None:
        """A stored list is canonical, so 'only this group' is the list [group]"""
        assert UsersManager.sole_member_criteria(SRC_GROUP_ID) == {'group_ids': [SRC_GROUP_ID]}

    def test_reads_only_the_sole_members_ids(self) -> None:
        """A projected read on that criteria"""
        mgr = _mock_manager()
        mgr.sole_member_criteria = UsersManager.sole_member_criteria
        mgr.find.return_value = [{'public_id': USER_ID}]

        assert UsersManager.get_sole_member_ids(mgr, SRC_GROUP_ID) == [USER_ID]
        mgr.find.assert_called_once_with(criteria={'group_ids': [SRC_GROUP_ID]}, projection=USER_ID_PROJECTION)

    @pytest.mark.parametrize('count, expected', [(0, False), (1, True)])
    def test_has_sole_members_counts_once(self, count: int, expected: bool) -> None:
        """A limit of one"""
        mgr = _mock_manager()
        mgr.sole_member_criteria = UsersManager.sole_member_criteria
        mgr.count_documents.return_value = count

        assert UsersManager.has_sole_members(mgr, SRC_GROUP_ID) is expected
        mgr.count_documents.assert_called_once_with({'group_ids': [SRC_GROUP_ID]}, limit=1)

    def test_a_failed_read_is_a_get_error(self) -> None:
        """Both reads map to the route's 400"""
        mgr = _mock_manager()
        mgr.sole_member_criteria = UsersManager.sole_member_criteria
        mgr.find.side_effect = BaseManagerGetError('down')
        mgr.count_documents.side_effect = BaseManagerGetError('down')

        with pytest.raises(UsersManagerGetError):
            UsersManager.get_sole_member_ids(mgr, SRC_GROUP_ID)
        with pytest.raises(UsersManagerGetError):
            UsersManager.has_sole_members(mgr, SRC_GROUP_ID)


class TestReadGroupMembers:
    """The members and the sole ones among them, read for one redistribution."""

    def test_a_sole_member_not_read_as_a_member_is_left_out(self) -> None:
        """A user who joined between the two reads is in neither list"""
        mgr = _mock_manager()
        mgr.get_group_member_ids.return_value = [USER_ID]
        mgr.get_sole_member_ids.return_value = [USER_ID, OTHER_USER_ID]

        assert UsersManager.read_group_members(mgr, SRC_GROUP_ID) == ([USER_ID], [USER_ID])

    def test_no_members_reads_no_sole_ones(self) -> None:
        """One read for an empty group"""
        mgr = _mock_manager()
        mgr.get_group_member_ids.return_value = []

        assert UsersManager.read_group_members(mgr, SRC_GROUP_ID) == ([], [])
        mgr.get_sole_member_ids.assert_not_called()


class TestRemoveGroupFromUsers:
    """The members in other groups too: the group pulled from their lists, by id."""

    def test_pulls_the_group_from_the_given_users_with_a_second_group(self) -> None:
        """One update; a user left with only this group in the meantime keeps it"""
        mgr = _mock_manager()

        UsersManager.remove_group_from_users(mgr, [USER_ID, OTHER_USER_ID], SRC_GROUP_ID)

        mgr.update_many_raw.assert_called_once_with(
            {'public_id': {'$in': [USER_ID, OTHER_USER_ID]}, 'group_ids.1': {'$exists': True}},
            {'$pull': {'group_ids': SRC_GROUP_ID}},
        )

    def test_no_users_writes_nothing(self) -> None:
        """No empty $in round-trip"""
        mgr = _mock_manager()

        UsersManager.remove_group_from_users(mgr, [], SRC_GROUP_ID)

        mgr.update_many_raw.assert_not_called()


class TestAddGroupToUsers:
    """The group pushed into the given users' lists, kept sorted, by id."""

    def test_pushes_the_group_sorted_into_users_without_it_and_below_the_limit(self) -> None:
        """One update; a user already holding it, or holding the most groups allowed, is left alone"""
        mgr = _mock_manager()

        UsersManager.add_group_to_users(mgr, [USER_ID, OTHER_USER_ID], DST_GROUP_ID)

        mgr.update_many_raw.assert_called_once_with(
            {'public_id': {'$in': [USER_ID, OTHER_USER_ID]}, 'group_ids': {'$ne': DST_GROUP_ID},
             f'group_ids.{MAX_GROUPS_PER_USER - 1}': {'$exists': False}},
            {'$push': {'group_ids': {'$each': [DST_GROUP_ID], '$sort': 1}}},
        )

    def test_no_users_writes_nothing(self) -> None:
        """No empty $in round-trip"""
        mgr = _mock_manager()

        UsersManager.add_group_to_users(mgr, [], DST_GROUP_ID)

        mgr.update_many_raw.assert_not_called()


class TestGetGroupMemberIds:
    """The members' ids, read with a projection."""

    def test_reads_only_the_member_ids(self) -> None:
        """The redistribution needs the ids; loading whole user documents for them would be waste."""
        mgr = _mock_manager()
        mgr.find.return_value = [{'public_id': USER_ID}, {'public_id': OTHER_USER_ID}]

        assert UsersManager.get_group_member_ids(mgr, SRC_GROUP_ID) == [USER_ID, OTHER_USER_ID]
        mgr.find.assert_called_once_with(criteria={'group_ids': SRC_GROUP_ID}, projection=USER_ID_PROJECTION)

    def test_a_failed_read_is_a_get_error_carrying_the_cause(self) -> None:
        """The route maps it to its own 400."""
        mgr = _mock_manager()
        cause = BaseManagerGetError('db down')
        mgr.find.side_effect = cause

        with pytest.raises(UsersManagerGetError) as exc_info:
            UsersManager.get_group_member_ids(mgr, SRC_GROUP_ID)

        assert exc_info.value.__cause__ is cause


class TestMoveUsers:
    """MOVE: the ids read, the source group swapped for the target, one statement."""

    @staticmethod
    def _moved_list(source: int, target: int) -> dict[str, Any]:
        """The expression the pipeline sets group_ids to"""
        return {'$sortArray': {
            'input': {'$setUnion': [{'$setDifference': ['$group_ids', [source]]}, [target]]}, 'sortBy': 1,
        }}

    def test_moves_the_given_users_in_a_single_update(self) -> None:
        """By id; in each list the source becomes the target, the other groups stay."""
        mgr = _mock_manager()

        UsersManager.move_users(mgr, [USER_ID, OTHER_USER_ID], SRC_GROUP_ID, DST_GROUP_ID)

        mgr.update_many_raw.assert_called_once_with(
            {'public_id': {'$in': [USER_ID, OTHER_USER_ID]}},
            [{'$set': {'group_ids': self._moved_list(SRC_GROUP_ID, DST_GROUP_ID)}}],
        )

    def test_coerces_a_numeric_string_target(self) -> None:
        """The target arrives from a query string, and a group id is stored as an int."""
        mgr = _mock_manager()

        UsersManager.move_users(mgr, [USER_ID], SRC_GROUP_ID, str(DST_GROUP_ID))

        assert mgr.update_many_raw.call_args.args[1] == [
            {'$set': {'group_ids': self._moved_list(SRC_GROUP_ID, DST_GROUP_ID)}},
        ]

    def test_no_users_is_a_no_op(self) -> None:
        """An empty '$in' would match nothing anyway; the statement is not sent."""
        mgr = _mock_manager()

        UsersManager.move_users(mgr, [], SRC_GROUP_ID, DST_GROUP_ID)

        mgr.update_many_raw.assert_not_called()

    @pytest.mark.parametrize('target', [None, 0], ids=['missing', 'zero'])
    def test_refuses_without_a_target(self, target: Any) -> None:
        """Moving to nowhere would strand the members exactly as a silent no-op would."""
        mgr = _mock_manager()

        with pytest.raises(UsersManagerUpdateError):
            UsersManager.move_users(mgr, [USER_ID], SRC_GROUP_ID, target)

        mgr.update_many_raw.assert_not_called()


class TestGroupIdsSnapshot:
    """The read of the members' lists before a move, and the write that puts them back."""

    def test_the_lists_are_read_projected_by_id(self) -> None:
        """public_id -> its list; a document without one reads as empty"""
        mgr = _mock_manager()
        mgr.find.return_value = [{'public_id': USER_ID, 'group_ids': [SRC_GROUP_ID, DST_GROUP_ID]},
                                 {'public_id': OTHER_USER_ID}]

        snapshot = UsersManager.get_group_ids_of(mgr, [USER_ID, OTHER_USER_ID])

        assert snapshot == {USER_ID: [SRC_GROUP_ID, DST_GROUP_ID], OTHER_USER_ID: []}
        mgr.find.assert_called_once_with(criteria={'public_id': {'$in': [USER_ID, OTHER_USER_ID]}},
                                         projection={'public_id': 1, 'group_ids': 1})

    def test_a_failed_read_is_a_get_error(self) -> None:
        """Carrying its cause"""
        mgr = _mock_manager()
        cause = BaseManagerGetError('down')
        mgr.find.side_effect = cause

        with pytest.raises(UsersManagerGetError) as exc_info:
            UsersManager.get_group_ids_of(mgr, [USER_ID])

        assert exc_info.value.__cause__ is cause

    def test_each_list_is_written_back_in_one_bulk_write(self) -> None:
        """One UpdateOne per user"""
        mgr = _mock_manager()

        UsersManager.restore_group_ids(mgr, {USER_ID: [SRC_GROUP_ID], OTHER_USER_ID: [SRC_GROUP_ID, DST_GROUP_ID]})

        mgr.bulk_write.assert_called_once_with([
            UpdateOne({'public_id': USER_ID}, {'$set': {'group_ids': [SRC_GROUP_ID]}}),
            UpdateOne({'public_id': OTHER_USER_ID}, {'$set': {'group_ids': [SRC_GROUP_ID, DST_GROUP_ID]}}),
        ])

    def test_nothing_to_restore_writes_nothing(self) -> None:
        """An empty snapshot sends no statement"""
        mgr = _mock_manager()

        UsersManager.restore_group_ids(mgr, {})

        mgr.bulk_write.assert_not_called()


class TestHasGroupMembers:
    """Whether a group still has members, asked with a limit of one."""

    @pytest.mark.parametrize('count, expected', [(0, False), (1, True)], ids=['empty', 'members'])
    def test_answers_the_limited_count(self, count: int, expected: bool) -> None:
        """One index lookup, whatever the group's size"""
        mgr = _mock_manager()
        mgr.count_documents.return_value = count

        assert UsersManager.has_group_members(mgr, SRC_GROUP_ID) is expected
        mgr.count_documents.assert_called_once_with({'group_ids': SRC_GROUP_ID}, limit=1)

    def test_a_failed_count_is_a_get_error_carrying_the_cause(self) -> None:
        """The route maps it to its own 400; the original error stays reachable"""
        mgr = _mock_manager()
        cause = BaseManagerGetError('db down')
        mgr.count_documents.side_effect = cause

        with pytest.raises(UsersManagerGetError) as exc_info:
            UsersManager.has_group_members(mgr, SRC_GROUP_ID)

        assert exc_info.value.__cause__ is cause


class TestHasOtherActiveMember:
    """Whether another ACTIVE member of a group remains - the last-administrator guard's question."""

    @pytest.mark.parametrize('answer', [False, True], ids=['none', 'another'])
    def test_asks_for_an_active_member_besides_the_user(self, answer: bool) -> None:
        """The one-user form of has_active_member_besides"""
        mgr = _mock_manager()
        mgr.has_active_member_besides.return_value = answer

        assert UsersManager.has_other_active_member(mgr, SRC_GROUP_ID, USER_ID) is answer
        mgr.has_active_member_besides.assert_called_once_with(SRC_GROUP_ID, [USER_ID])


class TestHasActiveMemberBesides:
    """Whether an ACTIVE member of a group remains outside the given users - several leaving at once."""

    @pytest.mark.parametrize('count, expected', [(0, False), (1, True)], ids=['none', 'another'])
    def test_answers_the_limited_count_without_the_users(self, count: int, expected: bool) -> None:
        """One limited count over the group's active members, the users left out"""
        mgr = _mock_manager()
        mgr.count_documents.return_value = count

        assert UsersManager.has_active_member_besides(mgr, SRC_GROUP_ID, [USER_ID, OTHER_USER_ID]) is expected
        mgr.count_documents.assert_called_once_with(
            {'group_ids': SRC_GROUP_ID, 'active': True, 'public_id': {'$nin': [USER_ID, OTHER_USER_ID]}}, limit=1)

    def test_a_failed_count_is_a_get_error_carrying_the_cause(self) -> None:
        """The original error stays reachable"""
        mgr = _mock_manager()
        cause = BaseManagerGetError('db down')
        mgr.count_documents.side_effect = cause

        with pytest.raises(UsersManagerGetError) as exc_info:
            UsersManager.has_active_member_besides(mgr, SRC_GROUP_ID, [USER_ID])

        assert exc_info.value.args[0] is cause

    def test_a_bug_propagates_as_itself(self) -> None:
        """A programming error is no failed read"""
        mgr = _mock_manager()
        mgr.count_documents.side_effect = TypeError('bug')

        with pytest.raises(TypeError):
            UsersManager.has_active_member_besides(mgr, SRC_GROUP_ID, [USER_ID])


class TestDeleteUsers:
    """DELETE: refuse for the admin, then delete the users and their settings."""

    def test_refuses_when_the_admin_is_among_them(self) -> None:
        """The backstop runs before anything is deleted, and is the refusal class, not a failure."""
        mgr = _mock_manager()

        with pytest.raises(UsersManagerAdminMemberError):
            UsersManager.delete_users(mgr, [USER_ID, CmdbUser.ADMIN_PUBLIC_ID])

        mgr.delete_many.assert_not_called()
        mgr._delete_user_settings.assert_not_called()

    def test_no_users_is_a_no_op(self) -> None:
        """No members means nothing to delete and nothing to cascade."""
        mgr = _mock_manager()

        UsersManager.delete_users(mgr, [])

        mgr.delete_many.assert_not_called()
        mgr._delete_user_settings.assert_not_called()

    def test_deletes_exactly_the_given_users_and_cascades_their_settings(self) -> None:
        """By id, not by the group query - a user added in between keeps account and settings together."""
        mgr = _mock_manager()

        UsersManager.delete_users(mgr, [USER_ID, OTHER_USER_ID])

        mgr.delete_many.assert_called_once_with({'public_id': {'$in': [USER_ID, OTHER_USER_ID]}})
        mgr._delete_user_settings.assert_called_once_with([USER_ID, OTHER_USER_ID])


# -------------------------------------------------------------------------------------------------------------------- #
#                                         narrowed arms: a bug is not a failure                                        #
# -------------------------------------------------------------------------------------------------------------------- #
BUG: str = 'a programming error'


@pytest.mark.parametrize('delegate, call', [
    ('find', lambda mgr: UsersManager.get_minimal_users_by_ids(mgr, [USER_ID])),
    ('insert', lambda mgr: UsersManager.insert_user(mgr, dict(SAMPLE_USER_DICT))),
    ('get_one', lambda mgr: UsersManager.get_user(mgr, USER_ID)),
    ('get_one_by', lambda mgr: UsersManager.get_user_by(mgr, {'user_name': 'tester'})),
    ('iterate_query', lambda mgr: UsersManager.iterate(mgr, MagicMock())),
    ('find', lambda mgr: UsersManager.get_user_lookup(mgr, [USER_ID])),
    ('update', lambda mgr: UsersManager.update_user(mgr, USER_ID, dict(SAMPLE_USER_DICT))),
    ('delete', lambda mgr: UsersManager.delete_user(mgr, USER_ID)),
], ids=['get_minimal_users_by_ids', 'insert_user', 'get_user', 'get_user_by', 'iterate', 'get_user_lookup',
        'update_user', 'delete_user'])
def test_a_programming_error_propagates_as_itself(delegate: str, call: Any) -> None:
    """Only what the call raises is wrapped - a bug reaches the route as itself, so it answers 500, not 400"""
    mgr = _mock_manager()
    getattr(mgr, delegate).side_effect = TypeError(BUG)

    with pytest.raises(TypeError, match=BUG):
        call(mgr)


@pytest.mark.parametrize('read, error', [
    (lambda mgr: UsersManager.get_user(mgr, USER_ID), UsersManagerGetError),
    (lambda mgr: UsersManager.get_user_by(mgr, {'user_name': 'tester'}), UsersManagerGetError),
    (lambda mgr: UsersManager.get_user_lookup(mgr, [USER_ID]), UsersManagerGetError),
    (lambda mgr: UsersManager.iterate(mgr, MagicMock()), UsersManagerIterationError),
], ids=['get_user', 'get_user_by', 'get_user_lookup', 'iterate'])
def test_an_unreadable_stored_user_is_the_reads_failure(read: Any, error: type[Exception]) -> None:
    """
    from_data's declared error is the stored document's fault, wrapped like a failed read

    The login depends on it: LocalAuthProvider refuses an unreadable user on UsersManagerGetError, like an
    unknown one - a raw model error would answer the login 500
    """
    mgr = _mock_manager()
    unreadable = CmdbUserInitFromDataError('unreadable')
    mgr.get_one.return_value = dict(SAMPLE_USER_DICT)
    mgr.get_one_by.return_value = dict(SAMPLE_USER_DICT)
    mgr.find.return_value = [dict(SAMPLE_USER_DICT)]
    mgr.iterate_query.return_value = ([dict(SAMPLE_USER_DICT)], 1)

    with patch.object(CmdbUser, 'from_data', side_effect=unreadable), pytest.raises(error) as caught:
        read(mgr)

    assert caught.value.args[0] is unreadable


@pytest.mark.parametrize('write, error', [
    (lambda mgr: UsersManager.insert_user(mgr, _user()), UsersManagerInsertError),
    (lambda mgr: UsersManager.update_user(mgr, USER_ID, _user()), UsersManagerUpdateError),
], ids=['insert_user', 'update_user'])
def test_a_user_that_cannot_be_written_out_is_the_writes_failure(write: Any, error: type[Exception]) -> None:
    """to_json's declared error is the write's failure, carrying the cause"""
    mgr = _mock_manager()
    unwritable = CmdbUserToJsonError('unwritable')

    with patch.object(CmdbUser, 'to_json', side_effect=unwritable), pytest.raises(error) as caught:
        write(mgr)

    assert caught.value.args[0] is unwritable


def test_the_admin_refusal_is_raised_once_not_wrapped_in_itself() -> None:
    """The refusal sits outside the database arm, so its argument is the message, not another DeleteError"""
    mgr = _mock_manager()

    with pytest.raises(UsersManagerDeleteError) as caught:
        UsersManager.delete_user(mgr, CmdbUser.ADMIN_PUBLIC_ID)

    assert isinstance(caught.value.args[0], str)
    assert caught.value.__cause__ is None


def test_a_failed_delete_carries_the_failure_itself() -> None:
    """The wrapper's argument is the database failure"""
    mgr = _mock_manager()
    failure = BaseManagerDeleteError('db')
    mgr.delete.side_effect = failure

    with pytest.raises(UsersManagerDeleteError) as caught:
        UsersManager.delete_user(mgr, USER_ID)

    assert caught.value.args[0] is failure
