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

import { accessErrorMessage, missingRightHint } from './access-error.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

function httpError(status: number, message?: string): HttpErrorResponse {
    return new HttpErrorResponse({ status, error: message === undefined ? null : { message } });
}


describe('access-error.utils', () => {
    it('names a known missing right', () => {
        expect(missingRightHint('User has not the required right base.access.assignment.edit'))
            .toBe('You also need the right to edit assignments.');
    });


    it('joins alternative rights with "or"', () => {
        expect(missingRightHint(
            'User has not the required right base.access.assignment.edit or base.access.assignment.delegate'
        )).toBe('You also need the right to edit assignments or the right to delegate assignments.');
    });


    it('names the edit right for a delegate beyond their own access', () => {
        expect(missingRightHint('Scope role 4 grants more than your own access - you may delegate assignments only '
            + 'within it: view on Types [3]')).toBe('You also need the right to edit assignments.');
    });


    it('gives no hint for an unknown right or another message', () => {
        expect(missingRightHint('User has not the required right base.unknown.right')).toBe('');
        expect(missingRightHint('Not found')).toBe('');
    });


    it('adds the hint only to a 403', () => {
        const message = 'User has not the required right base.access.scoperole.edit';

        expect(accessErrorMessage(httpError(403, message), 'Failed.'))
            .toBe(`${message}. You also need the right to edit scope roles.`);
        expect(accessErrorMessage(httpError(400, message), 'Failed.')).toBe(message);
    });


    it('falls back without a backend message', () => {
        expect(accessErrorMessage(httpError(500), 'Failed.')).toBe('Failed.');
        expect(accessErrorMessage(new Error('boom'), 'Failed.')).toBe('Failed.');
    });
});
