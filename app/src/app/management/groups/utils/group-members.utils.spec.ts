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
import { GroupMembersChangeResponse } from '../../models/group';
import { describeMembersChange, memberIdsOf, membersDiff, toMemberOption, toMembersChange } from './group-members.utils';

describe('group members utils', () => {

    const names = new Map([[12, 'alice'], [15, 'bob']]);

    const answer = (changes: Partial<GroupMembersChangeResponse>): GroupMembersChangeResponse => ({
        group_id: 5, added: [], removed: [], unchanged: [], ldap_managed: [], ...changes
    });

    describe('membersDiff', () => {

        it('adds the newly selected users and removes the deselected ones', () => {
            expect(membersDiff([12, 15], [15, 20, 21])).toEqual({ add: [20, 21], remove: [12] });
        });

        it('is empty when the selection is unchanged', () => {
            expect(membersDiff([12, 15], [15, 12])).toEqual({ add: [], remove: [] });
        });
    });

    describe('toMembersChange', () => {

        it('is undefined when nothing changes, so the save sends no members', () => {
            expect(toMembersChange({ add: [], remove: [] })).toBeUndefined();
            expect(toMembersChange({ add: [] })).toBeUndefined();
        });

        it('drops the empty list', () => {
            expect(toMembersChange({ add: [20], remove: [] })).toEqual({ add: [20] });
            expect(toMembersChange({ add: [], remove: [12] })).toEqual({ remove: [12] });
        });

        it('keeps both lists when both change', () => {
            expect(toMembersChange({ add: [20], remove: [12] })).toEqual({ add: [20], remove: [12] });
        });
    });

    describe('memberIdsOf', () => {

        it('returns the users holding the group', () => {
            const users = [
                { public_id: 12, group_ids: [1, 5] },
                { public_id: 15, group_ids: [2] },
                { public_id: 20 }
            ] as User[];

            expect(memberIdsOf(users, 5)).toEqual([12]);
        });
    });

    describe('toMemberOption', () => {

        it('adds the full name when there is one', () => {
            expect(toMemberOption({ public_id: 3, user_name: 'jdoe', first_name: 'Jane', last_name: 'Doe' } as User).label)
                .toBe('jdoe (Jane Doe)');
            expect(toMemberOption({ public_id: 4, user_name: 'svc' } as User).label).toBe('svc');
        });
    });

    describe('describeMembersChange', () => {

        it('names the added and the removed users', () => {
            expect(describeMembersChange(answer({ added: [12], removed: [15] }), names).success)
                .toBe('Added alice to the group. Removed bob from the group.');
        });

        it('reports users that already matched instead of failing', () => {
            const messages = describeMembersChange(answer({ unchanged: [12] }), names);

            expect(messages.success).toBe('');
            expect(messages.info).toBe('alice already matched the selection.');
        });

        it('warns about users whose LDAP login replaces the membership', () => {
            const messages = describeMembersChange(answer({ removed: [15], ldap_managed: [15] }), names);

            expect(messages.warning).toContain('bob signs in through LDAP');
        });

        it('falls back to the id for an unknown user', () => {
            expect(describeMembersChange(answer({ added: [99] }), names).success).toBe('Added User 99 to the group.');
        });
    });
});
