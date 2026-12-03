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
import { HttpHeaders } from '@angular/common/http';

import { parseFieldWarnings, readFieldWarningsHeader } from './field-warnings.util';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('field-warnings.util', () => {
    const warning = { field: 'iso_verified', message: "'iso_verified' is required - left empty" };

    it('keeps only well-formed warnings', () => {
        expect(parseFieldWarnings([warning, { field: 1 }, null])).toEqual([warning]);
        expect(parseFieldWarnings({ field: 'x' })).toEqual([]);
    });

    it('keeps a repeated warning once', () => {
        expect(parseFieldWarnings([warning, { ...warning }, warning])).toEqual([warning]);
    });

    it('reads the header and ignores a broken one', () => {
        expect(readFieldWarningsHeader(new HttpHeaders({ 'X-Field-Warnings': JSON.stringify([warning]) })))
            .toEqual([warning]);
        expect(readFieldWarningsHeader(new HttpHeaders({ 'X-Field-Warnings': '{not json' }))).toEqual([]);
        expect(readFieldWarningsHeader(new HttpHeaders())).toEqual([]);
        expect(readFieldWarningsHeader(null)).toEqual([]);
    });
});
