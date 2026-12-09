/*
* DATAGERRY - OpenSource Enterprise CMDB
* Copyright (C) 2026 becon GmbH
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU Affero General Public License as
* published by the Free Software Foundation, either version 3 of the
* License, or (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU Affero General Public License for more details.
*
* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { User } from '../../models/user';
import {
    GroupMemberOption,
    GroupMembersChange,
    GroupMembersChangeMessages,
    GroupMembersChangeResponse
} from '../../models/group';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Who the edited selection adds to the group and who it takes out. */
export function membersDiff(storedIds: readonly number[], selectedIds: readonly number[]): Required<GroupMembersChange> {
    const stored = new Set(storedIds);
    const selected = new Set(selectedIds);

    return {
        add: [...selected].filter(userId => !stored.has(userId)),
        remove: [...stored].filter(userId => !selected.has(userId))
    };
}


/** The members part of a group save; undefined when nothing changes, so the save needs no user edit right. */
export function toMembersChange({ add, remove }: GroupMembersChange): GroupMembersChange | undefined {
    if (!add?.length && !remove?.length) {
        return undefined;
    }

    return {
        ...(add?.length ? { add } : {}),
        ...(remove?.length ? { remove } : {})
    };
}


/** The users holding the group. */
export function memberIdsOf(users: readonly User[], groupId: number): number[] {
    return users.filter(user => user.group_ids?.includes(groupId)).map(user => user.public_id);
}


export function toMemberOption(user: User): GroupMemberOption {
    const fullName = [user.first_name, user.last_name].filter(Boolean).join(' ');

    return { public_id: user.public_id, label: fullName ? `${user.user_name} (${fullName})` : user.user_name };
}


/** What to tell the user after a members change; empty strings for nothing to say. */
export function describeMembersChange(
    response: GroupMembersChangeResponse,
    userNames: ReadonlyMap<number, string>
): GroupMembersChangeMessages {
    const added = response.added ?? [];
    const removed = response.removed ?? [];
    const unchanged = response.unchanged ?? [];
    const ldapManaged = response.ldap_managed ?? [];

    const success = [
        added.length ? `Added ${namesOf(added, userNames)} to the group.` : '',
        removed.length ? `Removed ${namesOf(removed, userNames)} from the group.` : ''
    ].filter(Boolean).join(' ');

    return {
        success,
        info: unchanged.length ? `${namesOf(unchanged, userNames)} already matched the selection.` : '',
        warning: ldapManaged.length
            ? `${namesOf(ldapManaged, userNames)} ${ldapManaged.length === 1 ? 'signs' : 'sign'} in through LDAP: `
                + 'the next login replaces this membership with the groups the directory names.'
            : ''
    };
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function namesOf(userIds: number[], userNames: ReadonlyMap<number, string>): string {
    return userIds.map(userId => userNames.get(userId) ?? `User ${userId}`).join(', ');
}
