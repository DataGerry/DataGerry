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
A UserGroup's members changed from the group's side - ``PATCH /groups/<id>/members``, or the ``members`` key of a
group create or update (the group and its members saved in one call)

Membership lives on the user (``CmdbUser.group_ids``). The change is judged whole before anything is written, by the
rules a user update applies to the same change: only an administrator puts users into the administrator group or
changes an administrator's groups, the bootstrap administrator and the last active administrator keep the
administrator group, a user keeps at least one group and at most ``MAX_GROUPS_PER_USER``, and nobody adds a group
holding more than they do. Every refused user is named in one answer; nothing is written then.

The write touches only this group in each user's list (``$push`` / ``$pull``), so a concurrent change to another
group of the same user is never lost, and its undo is the inverse operation on the same users.

A members change writes the users, so it asks what a user update asks: the user edit right and ApiLevel.SUPER_ADMIN
(``abort_unless_members_writable`` - the group routes ask it only when the body carries members)
"""
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from flask import abort

from cmdb.class_schema.user_model.cmdb_user_schema import MAX_GROUPS_PER_USER
from cmdb.framework.person_sync.sync_engine import SyncContext, SyncResult
from cmdb.framework.write_ledger import WriteLedger
from cmdb.manager import SettingsManager, UsersManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.security_models.auth_settings_constants import AUTH_SETTINGS_ID
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.route_utils import abort_below_api_level, user_has_right
from cmdb.security.auth.providers.ldap_constants import LDAP_PROVIDER_CLASS_NAME
from cmdb.security.auth.providers.ldap_group_references import ldap_synced_group_ids
from cmdb.interface.rest_api.routes.routes_helper import UNKNOWN_REFERENCES_MSG
from cmdb.interface.rest_api.routes.user_management_routes.users_constants import (
    ASSIGN_ADMIN_GROUP_ACTION,
    UserAccessRight,
)
from cmdb.interface.rest_api.routes.user_management_routes.person_sync_hook_helper import sync_regrouped_users
from cmdb.interface.rest_api.routes.user_management_routes.users_helper import (
    abort_unless_administrator,
    is_administrator,
)
from cmdb.interface.rest_api.routes.user_management_routes.group_membership_guard import abort_if_adding_groups_beyond
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_helper import count_members_among
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import (
    GROUP_CREATE_MEMBERS_REMOVE_MSG,
    GROUP_MEMBERS_BOTH_MSG,
    GROUP_MEMBERS_LAST_ADMIN_MSG,
    GROUP_MEMBERS_REFUSED_MSG,
    GROUP_MEMBERS_RIGHT_MSG,
    MEMBER_ADMINISTRATOR_REASON,
    MEMBER_BOOTSTRAP_ADMIN_REASON,
    MEMBER_GROUP_LIMIT_REASON,
    MEMBER_ONLY_GROUP_REASON,
    MEMBER_REFUSAL,
    MEMBER_REFUSAL_SEPARATOR,
    MEMBERS_ADDED_DESCRIPTION,
    MEMBERS_REMOVED_DESCRIPTION,
    USER_LABEL,
    GroupMembersKey,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'MemberRefusal',
    'MembersChange',
    'abort_if_in_both',
    'abort_if_last_administrators_leave',
    'abort_if_removing_from_new_group',
    'abort_if_unknown_users',
    'abort_on_member_refusals',
    'abort_unless_members_writable',
    'judge_members_change',
    'ldap_managed_ids',
    'member_refusal',
    'members_ldap_managed',
    'prepare_members_change',
    'read_members_change',
    'split_members_change',
    'write_and_sync_members',
    'write_members_change',
]


@dataclass(frozen=True)
class MemberRefusal:
    """
    Why one user cannot take a members change

    Attributes:
        user_id (int): The refused user
        reason (str): Why, as the answer names it
        status (HTTPStatus): 403 for a matter of the caller's standing, 400 for one of the user's state
    """
    user_id: int
    reason: str
    status: HTTPStatus


@dataclass(frozen=True)
class MembersChange:
    """
    A members change split by what it does to each named user

    Attributes:
        added (list[int]): The users joining the group, ascending
        removed (list[int]): The users leaving it, ascending
        unchanged (list[int]): The users named who already are where the change would put them, ascending
    """
    added: list[int]
    removed: list[int]
    unchanged: list[int]

    def answer(self, group_id: int, ldap_managed: list[int]) -> dict[str, Any]:
        """
        The route's answer

        Args:
            group_id (int): The group changed
            ldap_managed (list[int]): The changed users whose membership the next LDAP login replaces

        Returns:
            dict[str, Any]: One ``GroupMembersKey`` per list
        """
        return {
            GroupMembersKey.GROUP_ID.value: group_id,
            GroupMembersKey.ADDED.value: list(self.added),
            GroupMembersKey.REMOVED.value: list(self.removed),
            GroupMembersKey.UNCHANGED.value: list(self.unchanged),
            GroupMembersKey.LDAP_MANAGED.value: list(ldap_managed),
        }


def abort_if_in_both(add: set[int], remove: set[int]) -> None:
    """
    Refuses a user named both to add and to remove

    Args:
        add (set[int]): The users to add
        remove (set[int]): The users to remove

    Raises:
        HTTPException: 400 naming every such user
    """
    both: set[int] = add & remove

    if both:
        abort(HTTPStatus.BAD_REQUEST, GROUP_MEMBERS_BOTH_MSG.format(ids=sorted(both)))


def abort_if_unknown_users(named: set[int], stored: dict[int, CmdbUser]) -> None:
    """
    Refuses a user id no CmdbUser carries

    Args:
        named (set[int]): Every user the change names
        stored (dict[int, CmdbUser]): The users found, by public_id

    Raises:
        HTTPException: 400 naming every unknown id
    """
    unknown: list[int] = sorted(named - set(stored))

    if unknown:
        abort(HTTPStatus.BAD_REQUEST, UNKNOWN_REFERENCES_MSG.format(entity_label=USER_LABEL, unknown=unknown))


def split_members_change(group_id: int | None, add: set[int], remove: set[int],
                         stored: dict[int, CmdbUser]) -> MembersChange:
    """
    Splits a change into the users it adds, removes and leaves as they are

    Args:
        group_id (int | None): The group changed; None for a group not stored yet - nobody is in it
        add (set[int]): The users to add
        remove (set[int]): The users to remove
        stored (dict[int, CmdbUser]): Every named user as stored, by public_id

    Returns:
        MembersChange: The split, each list ascending
    """
    added: list[int] = sorted(user_id for user_id in add if group_id not in stored[user_id].group_ids)
    removed: list[int] = sorted(user_id for user_id in remove if group_id in stored[user_id].group_ids)

    return MembersChange(added, removed, sorted((add | remove) - set(added) - set(removed)))


def member_refusal(group_id: int | None, user: CmdbUser, adding: bool,
                   caller_is_administrator: bool) -> MemberRefusal | None:
    """
    Whether one user cannot take the change, and why

    Args:
        group_id (int | None): The group changed; None for a group not stored yet
        user (CmdbUser): The user as stored
        adding (bool): True when the user joins the group, False when it leaves it
        caller_is_administrator (bool): Whether the caller is in the administrator group

    Returns:
        MemberRefusal | None: The first reason that applies; None when the user can take it
    """
    if not caller_is_administrator and is_administrator(user):
        return MemberRefusal(user.public_id, MEMBER_ADMINISTRATOR_REASON, HTTPStatus.FORBIDDEN)

    if adding:
        if len(user.group_ids) >= MAX_GROUPS_PER_USER:
            return MemberRefusal(user.public_id, MEMBER_GROUP_LIMIT_REASON.format(limit=MAX_GROUPS_PER_USER),
                                 HTTPStatus.BAD_REQUEST)

        return None

    if group_id == ADMIN_GROUP_ID and user.public_id == CmdbUser.ADMIN_PUBLIC_ID:
        return MemberRefusal(user.public_id, MEMBER_BOOTSTRAP_ADMIN_REASON, HTTPStatus.BAD_REQUEST)

    if list(user.group_ids) == [group_id]:
        return MemberRefusal(user.public_id, MEMBER_ONLY_GROUP_REASON, HTTPStatus.BAD_REQUEST)

    return None


def abort_on_member_refusals(group_id: int, refusals: list[MemberRefusal]) -> None:
    """
    Refuses the change when any user cannot take it, naming every one

    Args:
        group_id (int): The group changed
        refusals (list[MemberRefusal]): The refused users

    Raises:
        HTTPException: 403 when one of them is a 403, else 400
    """
    if not refusals:
        return

    status: HTTPStatus = HTTPStatus.FORBIDDEN if any(
        refusal.status == HTTPStatus.FORBIDDEN for refusal in refusals) else HTTPStatus.BAD_REQUEST
    parts: list[str] = [MEMBER_REFUSAL.format(user_id=refusal.user_id, reason=refusal.reason) for refusal in refusals]

    abort(status, GROUP_MEMBERS_REFUSED_MSG.format(public_id=group_id,
                                                   refusals=MEMBER_REFUSAL_SEPARATOR.join(parts)))


def abort_if_last_administrators_leave(users_manager: UsersManager, group_id: int | None, removed: list[int]) -> None:
    """
    Refuses taking every active member out of the administrator group - judged for the removed users together

    Args:
        users_manager (UsersManager): The users of the request's tenant
        group_id (int | None): The group changed; None for a group not stored yet
        removed (list[int]): The users leaving it

    Raises:
        HTTPException: 400 when no active administrator would remain
        UsersManagerGetError: When the members could not be counted
    """
    if group_id != ADMIN_GROUP_ID or not removed:
        return

    if not users_manager.has_active_member_besides(ADMIN_GROUP_ID, removed):
        abort(HTTPStatus.BAD_REQUEST, GROUP_MEMBERS_LAST_ADMIN_MSG.format(user_ids=removed))


def judge_members_change(request_user: CmdbUser, users_manager: UsersManager, group_id: int | None,
                         change: MembersChange, stored: dict[int, CmdbUser],
                         saved_rights: list[str] | None = None) -> None:
    """
    Judges a members change before anything is written

    A group not stored yet (a create carrying its members) holds no assignment, and the create already refused
    rights beyond the caller - its members are judged on the users alone

    Args:
        request_user (CmdbUser): The caller
        users_manager (UsersManager): The users of the request's tenant
        group_id (int | None): The group changed; None for a group not stored yet
        change (MembersChange): The split change
        stored (dict[int, CmdbUser]): Every named user as stored, by public_id
        saved_rights (list[str] | None): The group's right names once the same request has saved it (an update
            carrying its members) - judged instead of the stored ones; None judges the stored group

    Raises:
        HTTPException: 403 when a non-administrator adds to the administrator group, changes an administrator, or
            adds a group holding more than the caller; 400 when a user cannot take the change or the administrator
            group would be left without an active member
        UsersManagerGetError: When the administrators could not be counted
    """
    if change.added and group_id == ADMIN_GROUP_ID:
        abort_unless_administrator(request_user, ASSIGN_ADMIN_GROUP_ACTION)

    caller_is_administrator: bool = is_administrator(request_user)
    refusals: list[MemberRefusal | None] = [
        member_refusal(group_id, stored[user_id], adding, caller_is_administrator)
        for adding, user_ids in ((True, change.added), (False, change.removed)) for user_id in user_ids
    ]
    abort_on_member_refusals(group_id, [refusal for refusal in refusals if refusal])
    abort_if_last_administrators_leave(users_manager, group_id, change.removed)

    if change.added and group_id is not None:
        abort_if_adding_groups_beyond(request_user, [group_id],
                                      None if saved_rights is None else {group_id: saved_rights})


def ldap_managed_ids(group_id: int, users: list[CmdbUser], auth_settings: Any) -> list[int]:
    """
    The users whose membership in the group their next LDAP login replaces

    Args:
        group_id (int): The group changed
        users (list[CmdbUser]): The changed users
        auth_settings (Any): The stored auth settings section

    Returns:
        list[int]: The directory users among them, ascending; empty when no LDAP group sync names the group
    """
    if group_id not in ldap_synced_group_ids(auth_settings):
        return []

    return sorted(user.public_id for user in users if user.authenticator == LDAP_PROVIDER_CLASS_NAME)


def write_members_change(ledger: WriteLedger, users_manager: UsersManager, group_id: int,
                         change: MembersChange) -> None:
    """
    Writes a judged members change, each half's inverse recorded before it runs

    Args:
        ledger (WriteLedger): The request's ledger
        users_manager (UsersManager): The users of the request's tenant
        group_id (int): The group changed
        change (MembersChange): The judged change

    Raises:
        BaseManagerUpdateError: When a write failed
    """
    added: list[int] = list(change.added)
    removed: list[int] = list(change.removed)

    if added:
        ledger.compensated(
            users_manager.collection,
            MEMBERS_ADDED_DESCRIPTION.format(user_ids=added, group_id=group_id),
            undo=lambda: users_manager.remove_group_from_users(added, group_id),
            verify=lambda: count_members_among(users_manager, added, group_id) == 0,
        )
        users_manager.add_group_to_users(added, group_id)

    if removed:
        ledger.compensated(
            users_manager.collection,
            MEMBERS_REMOVED_DESCRIPTION.format(user_ids=removed, group_id=group_id),
            undo=lambda: users_manager.add_group_to_users(removed, group_id),
            verify=lambda: count_members_among(users_manager, removed, group_id) == len(removed),
        )
        users_manager.remove_group_from_users(removed, group_id)


def abort_unless_members_writable(request_user: CmdbUser) -> None:
    """
    Refuses a members change to a caller without what changing users' groups asks: the user edit right, and on the
    cloud API-key channel ApiLevel.SUPER_ADMIN

    Args:
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 403 without the right or below the level
        GroupsManagerGetError: When the caller's groups could not be read
    """
    if not user_has_right(UserAccessRight.EDIT.value, request_user):
        abort(HTTPStatus.FORBIDDEN, GROUP_MEMBERS_RIGHT_MSG.format(right=UserAccessRight.EDIT.value))

    abort_below_api_level(ApiLevel.SUPER_ADMIN)


def abort_if_removing_from_new_group(members: dict[str, Any]) -> None:
    """
    Refuses a group create whose members change removes users - a new group has no members yet

    Args:
        members (dict[str, Any]): The create's validated members change

    Raises:
        HTTPException: 400 naming the users
    """
    removed: list[int] = sorted(set(members.get(GroupMembersKey.REMOVE.value) or []))

    if removed:
        abort(HTTPStatus.BAD_REQUEST, GROUP_CREATE_MEMBERS_REMOVE_MSG.format(ids=removed))


def read_members_change(users_manager: UsersManager, group_id: int | None,
                        members: dict[str, Any]) -> tuple[MembersChange, dict[int, CmdbUser]]:
    """
    Reads the users a members change names and splits it - a user named twice or unknown refused

    Args:
        users_manager (UsersManager): The users of the request's tenant
        group_id (int | None): The group changed; None for a group not stored yet
        members (dict[str, Any]): The validated ``{add, remove}``

    Raises:
        HTTPException: 400 for a user both to add and to remove, or an unknown user
        UsersManagerGetError: When the users could not be read

    Returns:
        tuple[MembersChange, dict[int, CmdbUser]]: The split change, and every named user as stored by public_id
    """
    add: set[int] = set(members.get(GroupMembersKey.ADD.value) or [])
    remove: set[int] = set(members.get(GroupMembersKey.REMOVE.value) or [])
    abort_if_in_both(add, remove)

    stored: dict[int, CmdbUser] = users_manager.get_user_lookup(sorted(add | remove)) if add | remove else {}
    abort_if_unknown_users(add | remove, stored)

    return split_members_change(group_id, add, remove, stored), stored


def prepare_members_change(request_user: CmdbUser, users_manager: UsersManager, group_id: int | None,
                           members: dict[str, Any],
                           saved_rights: list[str] | None = None) -> tuple[MembersChange, dict[int, CmdbUser]]:
    """
    Reads and judges a members change, before anything is written

    Args:
        request_user (CmdbUser): The caller
        users_manager (UsersManager): The users of the request's tenant
        group_id (int | None): The group changed; None for a group not stored yet
        members (dict[str, Any]): The validated ``{add, remove}``
        saved_rights (list[str] | None): The group's right names once the same request has saved it

    Raises:
        HTTPException: 400 / 403 as ``read_members_change`` and ``judge_members_change`` answer
        UsersManagerGetError: When the users could not be read or the administrators counted

    Returns:
        tuple[MembersChange, dict[int, CmdbUser]]: The judged change, and every named user as stored by public_id
    """
    change, stored = read_members_change(users_manager, group_id, members)
    judge_members_change(request_user, users_manager, group_id, change, stored, saved_rights)

    return change, stored


def members_ldap_managed(request_user: CmdbUser, group_id: int, change: MembersChange,
                         stored: dict[int, CmdbUser]) -> list[int]:
    """
    The changed users whose membership in the group their next LDAP login replaces - one read of the auth settings

    Args:
        request_user (CmdbUser): The caller - whose database is read
        group_id (int): The group changed
        change (MembersChange): The judged change
        stored (dict[int, CmdbUser]): Every named user as stored, by public_id

    Returns:
        list[int]: The directory users among the changed ones, ascending
    """
    settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)

    return ldap_managed_ids(group_id, [stored[user_id] for user_id in change.added + change.removed],
                            settings_manager.get_all_values_from_section(AUTH_SETTINGS_ID, default={}))


def write_and_sync_members(context: SyncContext, ledger: WriteLedger, users_manager: UsersManager, group_id: int,
                           change: MembersChange) -> SyncResult:
    """
    Writes a judged members change and syncs the changed users' persons, on the request's ledger

    Args:
        context (SyncContext): The person sync's context
        ledger (WriteLedger): The request's ledger
        users_manager (UsersManager): The users of the request's tenant
        group_id (int): The group changed
        change (MembersChange): The judged change

    Raises:
        BaseManagerUpdateError: When a write failed
        PersonSyncError: When the sync failed

    Returns:
        SyncResult: What the sync wrote; empty when the change changes nobody
    """
    if not change.added and not change.removed:
        return SyncResult()

    write_members_change(ledger, users_manager, group_id, change)

    # The changed users' persons follow their groups
    return sync_regrouped_users(context, ledger, sorted(change.added + change.removed), [])
