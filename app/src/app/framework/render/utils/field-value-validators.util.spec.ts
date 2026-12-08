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
import { UntypedFormControl } from '@angular/forms';

import { fieldValueValidators } from './field-value-validators.util';
import { FieldValueRuleSource } from '../../models/field-value-rules';

describe('fieldValueValidators', () => {

    const errorsOf = (field: FieldValueRuleSource, value: unknown, stored?: unknown) =>
        new UntypedFormControl(value, fieldValueValidators(field, stored)).errors;

    it('caps the length per kind', () => {
        expect(errorsOf({ type: 'text' }, 'a'.repeat(256))?.['maxlength']).toBeDefined();
        expect(errorsOf({ type: 'text' }, 'a'.repeat(255))).toBeNull();
        expect(errorsOf({ type: 'textarea' }, 'a'.repeat(65537))?.['maxlength']).toBeDefined();
    });

    it('checks a link value as a web address', () => {
        expect(errorsOf({ type: 'link' }, 'www.example.com')?.['webLink']).toBe('must start with http:// or https://');
        expect(errorsOf({ type: 'link' }, 'https://www.example.com')).toBeNull();
        expect(errorsOf({ type: 'link' }, `https://example.com/${'a'.repeat(2048)}`)?.['webLink']).toContain('at most 2048');
    });

    it('checks the field regex', () => {
        expect(errorsOf({ type: 'text', regex: '[A-Z]+' }, 'abc')?.['pattern']).toBeDefined();
    });

    it('applies no pattern to an icon, but its required check', () => {
        expect(errorsOf({ type: 'icon', regex: '[A-Z]+' }, 'data:image/png;base64,iVBORw0KGgo=')).toBeNull();
        expect(errorsOf({ type: 'icon', required: true }, null)?.['required']).toBeTrue();
    });

    it('lets a value kept as stored pass the value rules, but not the required check', () => {
        const stored = 'a'.repeat(300);

        expect(errorsOf({ type: 'text', regex: '[A-Z]+' }, stored, stored)).toBeNull();
        expect(errorsOf({ type: 'text' }, `${stored}b`, stored)?.['maxlength']).toBeDefined();
        expect(errorsOf({ type: 'text', required: true }, '', 'old')?.['required']).toBeTrue();
    });
});
