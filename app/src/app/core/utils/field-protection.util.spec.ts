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
import { stripFieldProtection, withoutFieldProtection } from './field-protection.util';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('withoutFieldProtection', () => {
    it('drops the class and the audit flag and keeps the rest', () => {
        const field = { name: 'iso_verified', type: 'checkbox', protection: 'compliance', audit_relevant: true };

        expect(withoutFieldProtection(field)).toEqual({ name: 'iso_verified', type: 'checkbox' } as typeof field);
    });


    it('leaves the given field unchanged', () => {
        const field = { name: 'hostname', protection: 'system' };

        withoutFieldProtection(field);

        expect(field.protection).toBe('system');
    });
});


describe('stripFieldProtection', () => {
    it('removes the keys from the given field', () => {
        const field: Record<string, unknown> = { name: 'hostname', protection: 'compliance', audit_relevant: false };

        stripFieldProtection(field);

        expect(field).toEqual({ name: 'hostname' });
    });


    it('accepts a missing field', () => {
        expect(() => stripFieldProtection(undefined)).not.toThrow();
    });
});
