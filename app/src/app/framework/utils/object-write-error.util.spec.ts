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
import { HttpErrorResponse } from '@angular/common/http';

import { FormControl, FormGroup } from '@angular/forms';

import {
    isFieldRefusedError,
    isOutsideAccessError,
    markRefusedValues,
    objectWriteErrorMessage,
    refusedValueMessages
} from './object-write-error.util';
/* ------------------------------------------------------------------------------------------------------------------ */

function httpError(status: number, message?: string): HttpErrorResponse {
    return new HttpErrorResponse({ status, error: message === undefined ? null : { message } });
}


describe('object-write-error.util', () => {
    it('adds the outside-access hint to an operation refusal', () => {
        const error = httpError(403, 'You may not edit objects of Type 7!');

        expect(isOutsideAccessError(error)).toBeTrue();
        expect(objectWriteErrorMessage(error, 'fallback')).toContain('outside your access');
        expect(objectWriteErrorMessage(error, 'fallback')).toContain('You may not edit objects of Type 7!');
    });

    it('leaves a refused field write and other errors as the backend says', () => {
        const fields = httpError(403, 'You may not write the fields ip, hostname of objects of Type 7!');

        expect(isOutsideAccessError(fields)).toBeFalse();
        expect(isFieldRefusedError(fields)).toBeTrue();
        expect(isFieldRefusedError(httpError(403, 'You may not edit objects of Type 7!'))).toBeFalse();
        expect(objectWriteErrorMessage(fields, 'fallback')).not.toContain('outside your access');
        expect(objectWriteErrorMessage(httpError(400, 'Bad value'), 'fallback')).toBe('Bad value');
        expect(objectWriteErrorMessage(httpError(500), 'fallback')).toBe('fallback');
    });

    it('reads refused field values from a 400 and puts them on their fields', () => {
        const error = httpError(400, "Value of field 'docs' must start with http:// or https:// | "
            + "Value of field 'code' does not match the field's pattern '[A-Z]{2}-\\d+'");
        const form = new FormGroup({ docs: new FormControl('www.example.com'), other: new FormControl('x') });

        expect([...refusedValueMessages(error).keys()]).toEqual(['docs', 'code']);
        expect(markRefusedValues(form, error)).toBeTrue();
        expect(form.get('docs').errors?.['backendValidation']?.message).toContain('must start with http://');
        expect(form.get('other').errors).toBeNull();
    });

    it('ignores errors that refuse no field value', () => {
        expect(refusedValueMessages(httpError(403, "Value of field 'docs' x")).size).toBe(0);
        expect(markRefusedValues(new FormGroup({}), httpError(400, 'Bad value'))).toBeFalse();
    });
});
