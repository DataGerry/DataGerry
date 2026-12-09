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
Unit tests for the group members change helpers

The split into added / removed / unchanged; each user's refusal and their precedence; one answer naming every refused
user (403 when one of them is a 403); the administrator group's last active member judged for the removed users
together; the beyond-the-caller check only when someone is added; the LDAP-managed users; the write recording each
half's inverse before it runs. Pure tests with stub managers - flask.abort raises a werkzeug HTTPException
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.class_schema.user_model.cmdb_user_schema import MAX_GROUPS_PER_USER
from cmdb.framework.write_ledger import WriteLedger
from cmdb.manager import UsersManager
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.user_model import CmdbUser
from cmdb.security.auth.providers.ldap_constants import LDAP_PROVIDER_CLASS_NAME
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups import group_members_helper
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.group_members_helper import (
    MemberRefusal,
    MembersChange,
    abort_if_in_both,
    abort_if_last_administrators_leave,
    abort_if_removing_from_new_group,
    abort_if_unknown_users,
    abort_on_member_refusals,
    abort_unless_members_writable,
    judge_members_change,
    ldap_managed_ids,
    member_refusal,
    members_ldap_managed,
    read_members_change,
    split_members_change,
    write_and_sync_members,
    write_members_change,
)
from cmdb.framework.person_sync.sync_engine import SyncResult
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.routes.user_management_routes.users_constants import UserAccessRight
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import (
    GROUP_CREATE_MEMBERS_REMOVE_MSG,
    GROUP_MEMBERS_RIGHT_MSG,
    MEMBER_ADMINISTRATOR_REASON,
    MEMBER_BOOTSTRAP_ADMIN_REASON,
    MEMBER_GROUP_LIMIT_REASON,
    MEMBER_ONLY_GROUP_REASON,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP: int = 7
OTHER_GROUP: int = 8
THIRD_GROUP: int = 9
ADDED_USER: int = 21
REMOVED_USER: int = 22
MEMBER_ALREADY: int = 23
NOT_A_MEMBER: int = 24
USERS_COLLECTION: str = 'management.users'
LOCAL_PROVIDER: str = 'LocalAuthenticationProvider'
SAVED_RIGHT: str = 'base.framework.object.view'
CALLER_USER: CmdbUser = CmdbUser(public_id=98, user_name='caller', active=True, group_ids=[OTHER_GROUP])


def _user(public_id: int, group_ids: list[int], authenticator: str = LOCAL_PROVIDER) -> CmdbUser:
    """A stored user in the given groups"""
    return CmdbUser(public_id=public_id, user_name=f'user-{public_id}', active=True, group_ids=group_ids,
                    authenticator=authenticator)


def _status(call: Any, *args: Any) -> int:
    """The status the call aborts with"""
    with pytest.raises(HTTPException) as exc_info:
        call(*args)

    return exc_info.value.code


def _description(call: Any, *args: Any) -> str:
    """The message the call aborts with"""
    with pytest.raises(HTTPException) as exc_info:
        call(*args)

    return str(exc_info.value.description)


class TestAbortIfInBoth:
    """abort_if_in_both"""

    def test_disjoint_lists_pass(self) -> None:
        """Nothing named twice"""
        abort_if_in_both({ADDED_USER}, {REMOVED_USER})

    def test_a_user_in_both_is_a_400_naming_each(self) -> None:
        """Sorted"""
        message: str = _description(abort_if_in_both, {REMOVED_USER, ADDED_USER, 1}, {REMOVED_USER, ADDED_USER})

        assert f'[{ADDED_USER}, {REMOVED_USER}]' in message
        assert _status(abort_if_in_both, {ADDED_USER}, {ADDED_USER}) == HTTPStatus.BAD_REQUEST


class TestAbortIfUnknownUsers:
    """abort_if_unknown_users"""

    def test_every_user_found_passes(self) -> None:
        """No refusal"""
        abort_if_unknown_users({ADDED_USER}, {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])})

    def test_the_missing_ones_are_a_400_naming_each(self) -> None:
        """Sorted, the found one not named"""
        message: str = _description(abort_if_unknown_users, {NOT_A_MEMBER, REMOVED_USER, ADDED_USER},
                                    {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])})

        assert f'[{REMOVED_USER}, {NOT_A_MEMBER}]' in message
        assert _status(abort_if_unknown_users, {ADDED_USER}, {}) == HTTPStatus.BAD_REQUEST


class TestSplitMembersChange:
    """split_members_change"""

    def test_each_user_lands_where_the_change_puts_it(self) -> None:
        """An add of a member and a remove of a non-member change nothing"""
        stored: dict[int, CmdbUser] = {
            ADDED_USER: _user(ADDED_USER, [OTHER_GROUP]),
            REMOVED_USER: _user(REMOVED_USER, [GROUP, OTHER_GROUP]),
            MEMBER_ALREADY: _user(MEMBER_ALREADY, [GROUP]),
            NOT_A_MEMBER: _user(NOT_A_MEMBER, [OTHER_GROUP]),
        }

        change: MembersChange = split_members_change(GROUP, {ADDED_USER, MEMBER_ALREADY},
                                                     {REMOVED_USER, NOT_A_MEMBER}, stored)

        assert change == MembersChange([ADDED_USER], [REMOVED_USER], [MEMBER_ALREADY, NOT_A_MEMBER])

    def test_nobody_is_in_a_new_group(self) -> None:
        """Every named user joins it"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [GROUP]), NOT_A_MEMBER: _user(NOT_A_MEMBER, [])}

        assert split_members_change(None, {ADDED_USER, NOT_A_MEMBER}, set(), stored) == MembersChange(
            [ADDED_USER, NOT_A_MEMBER], [], [])

    def test_the_answer_names_every_list(self) -> None:
        """The route's body"""
        change = MembersChange([ADDED_USER], [REMOVED_USER], [MEMBER_ALREADY])

        assert change.answer(GROUP, [ADDED_USER]) == {
            'group_id': GROUP, 'added': [ADDED_USER], 'removed': [REMOVED_USER], 'unchanged': [MEMBER_ALREADY],
            'ldap_managed': [ADDED_USER]}


class TestMemberRefusal:
    """member_refusal"""

    @pytest.mark.parametrize('adding', [True, False], ids=['add', 'remove'])
    def test_a_non_administrator_never_changes_an_administrator(self, adding: bool) -> None:
        """403, ahead of every other reason"""
        user: CmdbUser = _user(ADDED_USER, [ADMIN_GROUP_ID, GROUP])

        assert member_refusal(GROUP, user, adding, False) == MemberRefusal(
            ADDED_USER, MEMBER_ADMINISTRATOR_REASON, HTTPStatus.FORBIDDEN)

    def test_an_administrator_changes_an_administrator(self) -> None:
        """The same change by an administrator passes"""
        assert member_refusal(GROUP, _user(ADDED_USER, [ADMIN_GROUP_ID, GROUP]), False, True) is None

    def test_a_user_at_the_group_limit_takes_no_more(self) -> None:
        """400 naming the limit"""
        refusal: MemberRefusal | None = member_refusal(
            GROUP, _user(ADDED_USER, list(range(100, 100 + MAX_GROUPS_PER_USER))), True, True)

        assert refusal == MemberRefusal(ADDED_USER, MEMBER_GROUP_LIMIT_REASON.format(limit=MAX_GROUPS_PER_USER),
                                        HTTPStatus.BAD_REQUEST)

    def test_a_user_below_the_limit_joins(self) -> None:
        """One group short of the limit"""
        user: CmdbUser = _user(ADDED_USER, list(range(100, 100 + MAX_GROUPS_PER_USER - 1)))

        assert member_refusal(GROUP, user, True, False) is None

    def test_the_bootstrap_administrator_keeps_the_administrator_group(self) -> None:
        """400, even for an administrator caller"""
        user: CmdbUser = _user(CmdbUser.ADMIN_PUBLIC_ID, [ADMIN_GROUP_ID, OTHER_GROUP])

        assert member_refusal(ADMIN_GROUP_ID, user, False, True) == MemberRefusal(
            CmdbUser.ADMIN_PUBLIC_ID, MEMBER_BOOTSTRAP_ADMIN_REASON, HTTPStatus.BAD_REQUEST)

    def test_the_bootstrap_administrator_leaves_another_group(self) -> None:
        """Only the administrator group is kept"""
        user: CmdbUser = _user(CmdbUser.ADMIN_PUBLIC_ID, [ADMIN_GROUP_ID, GROUP])

        assert member_refusal(GROUP, user, False, True) is None

    def test_a_users_only_group_stays(self) -> None:
        """400"""
        assert member_refusal(GROUP, _user(REMOVED_USER, [GROUP]), False, False) == MemberRefusal(
            REMOVED_USER, MEMBER_ONLY_GROUP_REASON, HTTPStatus.BAD_REQUEST)

    def test_a_user_with_another_group_leaves(self) -> None:
        """No refusal"""
        assert member_refusal(GROUP, _user(REMOVED_USER, [GROUP, OTHER_GROUP]), False, False) is None


class TestAbortOnMemberRefusals:
    """abort_on_member_refusals"""

    def test_none_passes(self) -> None:
        """No refusal, no abort"""
        abort_on_member_refusals(GROUP, [])

    def test_every_refused_user_is_named(self) -> None:
        """One answer, each user with its reason, in order"""
        message: str = _description(abort_on_member_refusals, GROUP, [
            MemberRefusal(ADDED_USER, 'first', HTTPStatus.BAD_REQUEST),
            MemberRefusal(REMOVED_USER, 'second', HTTPStatus.BAD_REQUEST)])

        assert f'User {ADDED_USER}: first; User {REMOVED_USER}: second' in message
        assert f'ID:{GROUP}' in message

    @pytest.mark.parametrize('statuses, expected', [
        ([HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST], HTTPStatus.BAD_REQUEST),
        ([HTTPStatus.BAD_REQUEST, HTTPStatus.FORBIDDEN], HTTPStatus.FORBIDDEN),
    ], ids=['all-400', 'one-403'])
    def test_a_403_among_them_makes_the_answer_a_403(self, statuses: list[HTTPStatus], expected: int) -> None:
        """The caller's standing outranks a user's state"""
        refusals: list[MemberRefusal] = [MemberRefusal(index, 'r', status) for index, status in enumerate(statuses)]

        assert _status(abort_on_member_refusals, GROUP, refusals) == expected


class TestAbortIfLastAdministratorsLeave:
    """abort_if_last_administrators_leave"""

    def test_another_group_reads_nothing(self) -> None:
        """Only the administrator group has a last member to keep"""
        users_manager = MagicMock(spec=UsersManager)

        abort_if_last_administrators_leave(users_manager, GROUP, [REMOVED_USER])

        users_manager.has_active_member_besides.assert_not_called()

    def test_no_removal_reads_nothing(self) -> None:
        """Adding never empties the group"""
        users_manager = MagicMock(spec=UsersManager)

        abort_if_last_administrators_leave(users_manager, ADMIN_GROUP_ID, [])

        users_manager.has_active_member_besides.assert_not_called()

    def test_the_removed_ones_are_counted_together(self) -> None:
        """One count leaving all of them out; another active one remains, so it passes"""
        users_manager = MagicMock(spec=UsersManager)
        users_manager.has_active_member_besides.return_value = True

        abort_if_last_administrators_leave(users_manager, ADMIN_GROUP_ID, [ADDED_USER, REMOVED_USER])

        users_manager.has_active_member_besides.assert_called_once_with(ADMIN_GROUP_ID, [ADDED_USER, REMOVED_USER])

    def test_none_left_is_a_400_naming_them(self) -> None:
        """Each of them might have been allowed alone"""
        users_manager = MagicMock(spec=UsersManager)
        users_manager.has_active_member_besides.return_value = False

        assert _status(abort_if_last_administrators_leave, users_manager, ADMIN_GROUP_ID,
                       [REMOVED_USER]) == HTTPStatus.BAD_REQUEST
        assert f'[{REMOVED_USER}]' in _description(abort_if_last_administrators_leave, users_manager,
                                                    ADMIN_GROUP_ID, [REMOVED_USER])


class TestJudgeMembersChange:
    """judge_members_change"""

    ADMINISTRATOR: CmdbUser = _user(CmdbUser.ADMIN_PUBLIC_ID, [ADMIN_GROUP_ID])
    EDITOR: CmdbUser = _user(99, [OTHER_GROUP])

    def test_a_non_administrator_adding_to_the_administrator_group_is_a_403(self) -> None:
        """Before any user is judged"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])}

        assert _status(judge_members_change, self.EDITOR, MagicMock(spec=UsersManager), ADMIN_GROUP_ID,
                       MembersChange([ADDED_USER], [], []), stored) == HTTPStatus.FORBIDDEN

    def test_the_refusals_of_both_lists_are_named_together(self) -> None:
        """An added administrator and a removed user's only group, one answer"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [ADMIN_GROUP_ID]),
                                       REMOVED_USER: _user(REMOVED_USER, [GROUP])}

        message: str = _description(judge_members_change, self.EDITOR, MagicMock(spec=UsersManager), GROUP,
                                    MembersChange([ADDED_USER], [REMOVED_USER], []), stored)

        assert f'User {ADDED_USER}: {MEMBER_ADMINISTRATOR_REASON}' in message
        assert f'User {REMOVED_USER}: {MEMBER_ONLY_GROUP_REASON}' in message

    def test_an_addition_is_judged_against_the_callers_holdings(self) -> None:
        """The group is judged once"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])}

        with patch.object(group_members_helper, 'abort_if_adding_groups_beyond') as beyond:
            judge_members_change(self.EDITOR, MagicMock(spec=UsersManager), GROUP,
                                 MembersChange([ADDED_USER], [], []), stored)

        beyond.assert_called_once_with(self.EDITOR, [GROUP], None)

    def test_an_update_s_saved_rights_are_judged(self) -> None:
        """The group as the same request saves it"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])}

        with patch.object(group_members_helper, 'abort_if_adding_groups_beyond') as beyond:
            judge_members_change(self.EDITOR, MagicMock(spec=UsersManager), GROUP,
                                 MembersChange([ADDED_USER], [], []), stored, [SAVED_RIGHT])

        beyond.assert_called_once_with(self.EDITOR, [GROUP], {GROUP: [SAVED_RIGHT]})

    def test_a_new_group_is_judged_on_the_users_alone(self) -> None:
        """No stored group to read - the create judged its rights already"""
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP])}

        with patch.object(group_members_helper, 'abort_if_adding_groups_beyond') as beyond:
            judge_members_change(self.EDITOR, MagicMock(spec=UsersManager), None,
                                 MembersChange([ADDED_USER], [], []), stored)

        beyond.assert_not_called()

    def test_a_new_group_still_refuses_a_user_at_the_limit(self) -> None:
        """The user's own checks run for a new group too"""
        full: CmdbUser = _user(ADDED_USER, list(range(100, 100 + MAX_GROUPS_PER_USER)))

        assert _status(judge_members_change, self.EDITOR, MagicMock(spec=UsersManager), None,
                       MembersChange([ADDED_USER], [], []), {ADDED_USER: full}) == HTTPStatus.BAD_REQUEST

    def test_a_removal_alone_is_no_escalation(self) -> None:
        """Nothing added, the caller's holdings are not read"""
        stored: dict[int, CmdbUser] = {REMOVED_USER: _user(REMOVED_USER, [GROUP, OTHER_GROUP])}

        with patch.object(group_members_helper, 'abort_if_adding_groups_beyond') as beyond:
            judge_members_change(self.EDITOR, MagicMock(spec=UsersManager), GROUP,
                                 MembersChange([], [REMOVED_USER], []), stored)

        beyond.assert_not_called()

    def test_the_last_administrators_are_judged_on_the_removals(self) -> None:
        """An administrator taking out the remaining administrators is refused"""
        users_manager = MagicMock(spec=UsersManager)
        users_manager.has_active_member_besides.return_value = False
        stored: dict[int, CmdbUser] = {REMOVED_USER: _user(REMOVED_USER, [ADMIN_GROUP_ID, GROUP])}

        assert _status(judge_members_change, self.ADMINISTRATOR, users_manager, ADMIN_GROUP_ID,
                       MembersChange([], [REMOVED_USER], []), stored) == HTTPStatus.BAD_REQUEST


class TestLdapManagedIds:
    """ldap_managed_ids"""

    @staticmethod
    def _settings(group_sync: bool) -> dict[str, Any]:
        """An LDAP entry with the group as its default group"""
        return {'providers': [{'class_name': LDAP_PROVIDER_CLASS_NAME,
                               'config': {'default_group': GROUP, 'groups': {'active': group_sync}}}]}

    def test_the_directory_users_of_a_synced_group(self) -> None:
        """A local user is no LDAP user"""
        users: list[CmdbUser] = [_user(REMOVED_USER, [GROUP], LDAP_PROVIDER_CLASS_NAME),
                                 _user(ADDED_USER, [OTHER_GROUP], LDAP_PROVIDER_CLASS_NAME),
                                 _user(MEMBER_ALREADY, [GROUP])]

        assert ldap_managed_ids(GROUP, users, self._settings(True)) == [ADDED_USER, REMOVED_USER]

    def test_none_while_the_group_sync_is_off(self) -> None:
        """A login then leaves the groups alone"""
        users: list[CmdbUser] = [_user(ADDED_USER, [OTHER_GROUP], LDAP_PROVIDER_CLASS_NAME)]

        assert not ldap_managed_ids(GROUP, users, self._settings(False))

    def test_none_for_a_group_the_settings_do_not_name(self) -> None:
        """Another group is hand-assigned and stays"""
        users: list[CmdbUser] = [_user(ADDED_USER, [GROUP], LDAP_PROVIDER_CLASS_NAME)]

        assert not ldap_managed_ids(THIRD_GROUP, users, self._settings(True))


class TestWriteMembersChange:
    """write_members_change"""

    @staticmethod
    def _users_manager() -> MagicMock:
        """A stub users manager on the users collection"""
        users_manager = MagicMock(spec=UsersManager)
        users_manager.collection = USERS_COLLECTION

        return users_manager

    def test_each_half_is_recorded_before_it_runs(self) -> None:
        """The add after one entry, the remove after two"""
        users_manager: MagicMock = self._users_manager()
        ledger = WriteLedger()
        recorded: list[int] = []
        users_manager.add_group_to_users.side_effect = lambda *_args: recorded.append(len(ledger.entries))
        users_manager.remove_group_from_users.side_effect = lambda *_args: recorded.append(len(ledger.entries))

        write_members_change(ledger, users_manager, GROUP, MembersChange([ADDED_USER], [REMOVED_USER], []))

        assert recorded == [1, 2]
        users_manager.add_group_to_users.assert_called_once_with([ADDED_USER], GROUP)
        users_manager.remove_group_from_users.assert_called_once_with([REMOVED_USER], GROUP)

    def test_the_undo_is_the_inverse_on_the_same_users(self) -> None:
        """Newest first: the removed users get the group back, the added ones lose it"""
        users_manager: MagicMock = self._users_manager()
        ledger = WriteLedger()
        write_members_change(ledger, users_manager, GROUP, MembersChange([ADDED_USER], [REMOVED_USER], []))
        users_manager.reset_mock()
        users_manager.count_documents.side_effect = [1, 0]

        assert not ledger.undo()
        users_manager.add_group_to_users.assert_called_once_with([REMOVED_USER], GROUP)
        users_manager.remove_group_from_users.assert_called_once_with([ADDED_USER], GROUP)

    def test_an_undo_that_did_not_take_is_residue(self) -> None:
        """The added user still holds the group"""
        users_manager: MagicMock = self._users_manager()
        ledger = WriteLedger()
        write_members_change(ledger, users_manager, GROUP, MembersChange([ADDED_USER], [], []))
        users_manager.count_documents.return_value = 1

        assert [item.collection for item in ledger.undo()] == [USERS_COLLECTION]

    def test_nothing_to_change_writes_nothing(self) -> None:
        """No entry, no write"""
        users_manager: MagicMock = self._users_manager()
        ledger = WriteLedger()

        write_members_change(ledger, users_manager, GROUP, MembersChange([], [], [MEMBER_ALREADY]))

        assert not ledger.entries
        users_manager.add_group_to_users.assert_not_called()
        users_manager.remove_group_from_users.assert_not_called()


class TestAbortUnlessMembersWritable:
    """abort_unless_members_writable"""

    def test_without_the_user_edit_right_a_403_naming_it(self) -> None:
        """The level is not asked then"""
        with patch.object(group_members_helper, 'user_has_right', return_value=False) as has_right, \
                patch.object(group_members_helper, 'abort_below_api_level') as level:
            with pytest.raises(HTTPException) as raised:
                abort_unless_members_writable(CALLER_USER)

        assert (raised.value.code, raised.value.description) == (
            HTTPStatus.FORBIDDEN, GROUP_MEMBERS_RIGHT_MSG.format(right=UserAccessRight.EDIT.value))
        has_right.assert_called_once_with(UserAccessRight.EDIT.value, CALLER_USER)
        level.assert_not_called()

    def test_with_the_right_the_super_admin_level_is_asked(self) -> None:
        """The API-key channel's level, as the members route asks it"""
        with patch.object(group_members_helper, 'user_has_right', return_value=True), \
                patch.object(group_members_helper, 'abort_below_api_level') as level:
            abort_unless_members_writable(CALLER_USER)

        level.assert_called_once_with(ApiLevel.SUPER_ADMIN)


class TestAbortIfRemovingFromNewGroup:
    """abort_if_removing_from_new_group"""

    @pytest.mark.parametrize('members', [{}, {'add': [ADDED_USER]}, {'remove': []}], ids=['empty', 'add', 'no-ids'])
    def test_no_removal_passes(self, members: dict[str, Any]) -> None:
        """Nothing to refuse"""
        abort_if_removing_from_new_group(members)

    def test_a_removal_is_a_400_naming_each_once(self) -> None:
        """Ascending"""
        with pytest.raises(HTTPException) as raised:
            abort_if_removing_from_new_group({'remove': [REMOVED_USER, ADDED_USER, REMOVED_USER]})

        assert (raised.value.code, raised.value.description) == (
            HTTPStatus.BAD_REQUEST, GROUP_CREATE_MEMBERS_REMOVE_MSG.format(ids=[ADDED_USER, REMOVED_USER]))


class TestReadMembersChange:
    """read_members_change"""

    def test_the_named_users_are_read_once_and_split(self) -> None:
        """One lookup for both lists"""
        users_manager = MagicMock(spec=UsersManager)
        stored: dict[int, CmdbUser] = {ADDED_USER: _user(ADDED_USER, [OTHER_GROUP]),
                                       REMOVED_USER: _user(REMOVED_USER, [GROUP, OTHER_GROUP])}
        users_manager.get_user_lookup.return_value = stored

        change, read = read_members_change(users_manager, GROUP, {'add': [ADDED_USER], 'remove': [REMOVED_USER]})

        assert (change, read) == (MembersChange([ADDED_USER], [REMOVED_USER], []), stored)
        users_manager.get_user_lookup.assert_called_once_with([ADDED_USER, REMOVED_USER])

    def test_no_user_named_reads_nothing(self) -> None:
        """An empty change"""
        users_manager = MagicMock(spec=UsersManager)

        assert read_members_change(users_manager, GROUP, {}) == (MembersChange([], [], []), {})
        users_manager.get_user_lookup.assert_not_called()

    def test_a_user_in_both_lists_is_refused_before_any_read(self) -> None:
        """400"""
        users_manager = MagicMock(spec=UsersManager)

        assert _status(read_members_change, users_manager, GROUP,
                       {'add': [ADDED_USER], 'remove': [ADDED_USER]}) == HTTPStatus.BAD_REQUEST
        users_manager.get_user_lookup.assert_not_called()

    def test_an_unknown_user_is_a_400(self) -> None:
        """Not stored"""
        users_manager = MagicMock(spec=UsersManager)
        users_manager.get_user_lookup.return_value = {}

        assert _status(read_members_change, users_manager, GROUP, {'add': [ADDED_USER]}) == HTTPStatus.BAD_REQUEST


class TestMembersLdapManaged:
    """members_ldap_managed"""

    def test_the_changed_users_are_judged_on_the_stored_auth_settings(self) -> None:
        """The unchanged ones are not named"""
        settings_manager = MagicMock()
        settings_manager.get_all_values_from_section.return_value = {'auth': 'settings'}
        stored: dict[int, CmdbUser] = {user_id: _user(user_id, [GROUP])
                                       for user_id in (ADDED_USER, REMOVED_USER, MEMBER_ALREADY)}

        with patch.object(group_members_helper.ManagerProvider, 'get_manager', return_value=settings_manager), \
                patch.object(group_members_helper, 'ldap_managed_ids', return_value=[ADDED_USER]) as managed:
            assert members_ldap_managed(CALLER_USER, GROUP, MembersChange([ADDED_USER], [REMOVED_USER],
                                                                          [MEMBER_ALREADY]), stored) == [ADDED_USER]

        managed.assert_called_once_with(GROUP, [stored[ADDED_USER], stored[REMOVED_USER]], {'auth': 'settings'})


class TestWriteAndSyncMembers:
    """write_and_sync_members"""

    def test_a_change_is_written_then_its_users_synced(self) -> None:
        """The changed users, ascending"""
        ledger, context, users_manager = WriteLedger(), MagicMock(), MagicMock(spec=UsersManager)
        change = MembersChange([ADDED_USER], [REMOVED_USER], [])
        synced = SyncResult(created=[5])

        with patch.object(group_members_helper, 'write_members_change') as write, \
                patch.object(group_members_helper, 'sync_regrouped_users', return_value=synced) as sync:
            assert write_and_sync_members(context, ledger, users_manager, GROUP, change) is synced

        write.assert_called_once_with(ledger, users_manager, GROUP, change)
        sync.assert_called_once_with(context, ledger, [ADDED_USER, REMOVED_USER], [])

    def test_nobody_changed_writes_and_syncs_nothing(self) -> None:
        """An empty result"""
        with patch.object(group_members_helper, 'write_members_change') as write, \
                patch.object(group_members_helper, 'sync_regrouped_users') as sync:
            result: SyncResult = write_and_sync_members(MagicMock(), WriteLedger(), MagicMock(spec=UsersManager),
                                                        GROUP, MembersChange([], [], [MEMBER_ALREADY]))

        assert result == SyncResult()
        write.assert_not_called()
        sync.assert_not_called()
