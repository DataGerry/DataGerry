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

* You should have received a copy of the GNU Affero General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { Group } from '../models/group';
import { groupHoldsUnheldRight } from './group-rights.util';
/* ------------------------------------------------------------------------------------------------------------------ */

function group(rights: unknown[]): Group {
    return { public_id: 5, name: 'ops', label: 'Ops', rights } as Group;
}


describe('group-rights.util', () => {
    const held = new Set(['base.framework.object.view']);
    const holds = (name: string) => held.has(name);

    it('flags a group holding a right the caller lacks, whether names or right objects', () => {
        expect(groupHoldsUnheldRight(group(['base.access.view']), holds)).toBeTrue();
        expect(groupHoldsUnheldRight(group([{ name: 'base.access.view' }]), holds)).toBeTrue();
    });

    it('passes a group within the caller\'s rights or without rights', () => {
        expect(groupHoldsUnheldRight(group([{ name: 'base.framework.object.view' }]), holds)).toBeFalse();
        expect(groupHoldsUnheldRight(group([]), holds)).toBeFalse();
    });
});
