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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { ScopeRole } from '../models/scope-role.model';
import { hasFieldChoice, needsFieldChoice, rolesBlockingClassDelete } from './scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

function role(publicId: number, extra: Partial<ScopeRole>): ScopeRole {
    return {
        public_id: publicId,
        name: `Role ${publicId}`,
        description: '',
        types: '*',
        operations: ['edit'],
        write_regular_fields: false,
        field_classes: [],
        ...extra
    };
}


describe('scope-role.utils', () => {
    it('needs a field choice only for create or edit', () => {
        expect(needsFieldChoice(['view', 'create'])).toBeTrue();
        expect(needsFieldChoice(['edit'])).toBeTrue();
        expect(needsFieldChoice(['view', 'delete'])).toBeFalse();
        expect(needsFieldChoice([])).toBeFalse();
    });

    it('takes regular fields, a class or both as a field choice', () => {
        expect(hasFieldChoice(true, [])).toBeTrue();
        expect(hasFieldChoice(false, ['Finance data'])).toBeTrue();
        expect(hasFieldChoice(false, [])).toBeFalse();
    });

    it('names the writing roles whose only field choice is the class', () => {
        const roles = [
            role(1, { field_classes: ['Finance data'] }),
            role(2, { field_classes: ['Finance data'], write_regular_fields: true }),
            role(3, { field_classes: ['Finance data', 'Audit'] }),
            role(4, { field_classes: ['Finance data'], operations: ['view'] }),
            role(5, { field_classes: ['finance data'] })
        ];

        expect(rolesBlockingClassDelete('Finance data', roles).map(item => item.public_id)).toEqual([1]);
    });
});
