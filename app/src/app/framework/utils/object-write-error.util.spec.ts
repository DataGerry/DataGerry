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

import { isFieldRefusedError, isOutsideAccessError, objectWriteErrorMessage } from './object-write-error.util';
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
});
