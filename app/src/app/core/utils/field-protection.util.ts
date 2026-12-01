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
import { FIELD_PROTECTION_KEYS } from '../models/field-access.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A new field starts unprotected; the backend refuses a class or flag on a field it has not stored. */
export function withoutFieldProtection<T extends object>(field: T): T {
    const copy = { ...field };

    stripFieldProtection(copy);

    return copy;
}


/** In place, for a field object other model parts still reference. */
export function stripFieldProtection(field: object | null | undefined): void {
    for (const key of FIELD_PROTECTION_KEYS) {
        delete (field as Record<string, unknown> | null | undefined)?.[key];
    }
}
