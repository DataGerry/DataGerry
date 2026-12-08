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
import { FormControl, FormGroup } from '@angular/forms';

import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { fieldAccessRequiredValidator, fieldClassNameValidator } from './access-validators.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('access-validators.utils', () => {
    describe('fieldClassNameValidator', () => {
        const check = (value: string) => fieldClassNameValidator(new FormControl(value));

        it('takes free text', () => {
            expect(check('Finance & Audit data')).toBeNull();
            expect(check('1st-level Ümlaut')).toBeNull();
        });

        it('refuses spaces at either end instead of trimming them', () => {
            expect(check(' Finance')).toEqual({ edgeWhitespace: true });
            expect(check('Finance\t')).toEqual({ edgeWhitespace: true });
        });

        it('refuses "system" in any casing', () => {
            expect(check('System')).toEqual({ reservedName: true });
            expect(check('SYSTEM')).toEqual({ reservedName: true });
            expect(check('System data')).toBeNull();
        });

        it('leaves an empty or blank name to the other validators', () => {
            expect(check('')).toBeNull();
            expect(check('   ')).toBeNull();
        });
    });

    describe('fieldAccessRequiredValidator', () => {
        const form = (operations: AccessOperation[], writeRegular = false, classes: string[] = []) => new FormGroup({
            operations: new FormControl(operations),
            write_regular_fields: new FormControl(writeRegular),
            field_classes: new FormControl(classes)
        });

        it('asks for a field choice only when the role may create or edit', () => {
            expect(fieldAccessRequiredValidator(form(['edit']))).toEqual({ fieldAccessRequired: true });
            expect(fieldAccessRequiredValidator(form(['create'], false, ['Finance data']))).toBeNull();
            expect(fieldAccessRequiredValidator(form(['edit'], true))).toBeNull();
            expect(fieldAccessRequiredValidator(form(['view', 'delete']))).toBeNull();
        });
    });
});
