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

import { of, throwError } from 'rxjs';

import { fallbackOnForbidden } from './forbidden-fallback.util';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('fallbackOnForbidden', () => {
    it('passes values through', () => {
        let value: number[] | undefined;

        of([1, 2]).pipe(fallbackOnForbidden<number[]>([])).subscribe(result => value = result);

        expect(value).toEqual([1, 2]);
    });

    it('replaces a 403 with the fallback', () => {
        let value: string[] | undefined;
        const forbidden = new HttpErrorResponse({ status: 403 });

        throwError(() => forbidden).pipe(fallbackOnForbidden<string[]>([])).subscribe(result => value = result);

        expect(value).toEqual([]);
    });

    it('rethrows other HTTP errors', () => {
        let error: unknown;
        const serverError = new HttpErrorResponse({ status: 500 });

        throwError(() => serverError).pipe(fallbackOnForbidden<string[]>([])).subscribe({
            error: err => error = err
        });

        expect(error).toBe(serverError);
    });

    it('rethrows errors that are not HTTP responses', () => {
        let error: unknown;
        const failure = new Error('boom');

        throwError(() => failure).pipe(fallbackOnForbidden<string[]>([])).subscribe({
            error: err => error = err
        });

        expect(error).toBe(failure);
    });
});
