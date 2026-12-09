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
/* ------------------------------------------------------------------------------------------------------------------ */

/** What a user may do with one field: change it, only read it, leave it to the server, or not see it at all. */
export type FieldAccess = 'write' | 'read' | 'system' | 'none';

/** A required field the writer left empty because they may not write its field class. */
export interface FieldWarning {
    field: string;
    message: string;
}

/** The built-in field class of fields only the server writes. */
export const SYSTEM_FIELD_CLASS = 'system';

export const FIELD_ACCESS_LABELS: Readonly<Record<FieldAccess, string>> = {
    write: 'Write',
    read: 'Read only',
    system: 'Set by the system',
    none: 'No access'
};

/** Field keys only the Field Protection routes change; a type or template write sends them as stored. */
export const FIELD_PROTECTION_KEYS = ['protection', 'audit_relevant'] as const;
