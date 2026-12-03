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
import { RenderResult } from '../models/cmdb-render';
import { AccessLockableField, FieldAccessLocks } from '../models/field-access-lock.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Locks the fields the user may only read or the server fills; they are neither required nor sent. */
export function applyFieldAccessLocks(result: RenderResult | null | undefined): FieldAccessLocks {
    const access = result?.type_information?.field_access ?? {};
    const fields: AccessLockableField[] = result?.fields ?? [];
    const locks: FieldAccessLocks = { readOnly: [], system: [] };

    for (const field of fields) {
        const fieldAccess = field?.name ? access[field.name] : undefined;

        if (fieldAccess !== 'read' && fieldAccess !== 'system') {
            continue;
        }

        field.disabled = true;
        field.required = false;
        (fieldAccess === 'read' ? locks.readOnly : locks.system).push(field.label || field.name);
    }

    return locks;
}


/** Why some fields are locked for the user, or null when none are. */
export function fieldAccessNote(locks: FieldAccessLocks): string | null {
    const parts: string[] = [];

    if (locks.readOnly.length) {
        parts.push(`You may not change ${locks.readOnly.join(', ')}.`);
    }

    if (locks.system.length) {
        parts.push(`${locks.system.join(', ')} ${locks.system.length === 1 ? 'is' : 'are'} set by the system.`);
    }

    return parts.length ? parts.join(' ') : null;
}


/** The fields the user may not write on this object; a copy leaves them to the server. */
export function lockedFieldNames(result: RenderResult | null | undefined): Set<string> {
    const access = result?.type_information?.field_access ?? {};

    return new Set(Object.keys(access).filter(name => access[name] === 'read' || access[name] === 'system'));
}
