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
import { RenderResult } from '../models/cmdb-render';
import { applyFieldAccessLocks, fieldAccessNote, lockedFieldNames } from './field-access.util';
/* ------------------------------------------------------------------------------------------------------------------ */

function renderResult(): RenderResult {
    return {
        type_information: {
            field_access: { hostname: 'write', iso_verified: 'read', iso_verified_at: 'system' }
        },
        fields: [
            { name: 'hostname', label: 'Hostname', required: true },
            { name: 'iso_verified', label: 'ISO verified', required: true },
            { name: 'iso_verified_at', label: 'ISO verified at' }
        ]
    } as unknown as RenderResult;
}


describe('field-access.util', () => {
    it('locks the read and system fields and drops their required flag', () => {
        const result = renderResult();
        const locks = applyFieldAccessLocks(result);

        expect(result.fields[0].disabled).toBeUndefined();
        expect(result.fields[0].required).toBeTrue();
        expect(result.fields[1].disabled).toBeTrue();
        expect(result.fields[1].required).toBeFalse();
        expect(result.fields[2].disabled).toBeTrue();
        expect(locks).toEqual({ readOnly: ['ISO verified'], system: ['ISO verified at'] });
    });

    it('names the locked fields in the note', () => {
        expect(fieldAccessNote({ readOnly: ['ISO verified'], system: ['ISO verified at'] }))
            .toBe('You may not change ISO verified. ISO verified at is set by the system.');
        expect(fieldAccessNote({ readOnly: [], system: [] })).toBeNull();
    });

    it('locks nothing without field access', () => {
        const result = renderResult();
        delete result.type_information.field_access;

        expect(applyFieldAccessLocks(result)).toEqual({ readOnly: [], system: [] });
        expect(result.fields.some(field => field.disabled)).toBeFalse();
    });
});


describe('lockedFieldNames', () => {
    it('names the read-only and system fields only', () => {
        const result = { type_information: { field_access: { hostname: 'write', iso: 'read', stamp: 'system' } } };

        expect([...lockedFieldNames(result as unknown as RenderResult)].sort()).toEqual(['iso', 'stamp']);
    });


    it('is empty without field access', () => {
        expect(lockedFieldNames(null).size).toBe(0);
    });
});
