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

import { FieldWarning } from 'src/app/core/models/field-access.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const FIELD_WARNINGS_HEADER = 'X-Field-Warnings';


/** The well-formed warnings of a write answer, each once; a bulk write repeats them per object. */
export function parseFieldWarnings(value: unknown): FieldWarning[] {
    if (!Array.isArray(value)) {
        return [];
    }

    const seen = new Set<string>();

    return value.filter((warning): warning is FieldWarning => {
        if (typeof warning?.field !== 'string' || typeof warning?.message !== 'string') {
            return false;
        }

        const key = JSON.stringify([warning.field, warning.message]);

        if (seen.has(key)) {
            return false;
        }

        seen.add(key);
        return true;
    });
}


/** Unreadable when the browser hides the header from a cross-origin answer. */
export function readFieldWarningsHeader(headers: HttpHeaders | null | undefined): FieldWarning[] {
    const raw = headers?.get(FIELD_WARNINGS_HEADER);

    if (!raw) {
        return [];
    }

    try {
        return parseFieldWarnings(JSON.parse(raw));
    } catch {
        return [];
    }
}
