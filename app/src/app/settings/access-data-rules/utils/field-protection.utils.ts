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
import { FIELD_ACCESS_LABELS, SYSTEM_FIELD_CLASS } from 'src/app/core/models/field-access.model';
import { FieldClass } from '../models/field-class.model';
import {
    FIELD_SOURCE_LABELS,
    FieldClassOption,
    FieldProtectionRow,
    FieldProtectionTableRow
} from '../models/field-protection.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export const SYSTEM_FIELD_CLASS_LABEL = 'System (set only by the server)';


export function fieldClassOptions(fieldClasses: FieldClass[]): FieldClassOption[] {
    return [
        ...fieldClasses.map(fieldClass => ({ name: fieldClass.name, label: fieldClass.label })),
        { name: SYSTEM_FIELD_CLASS, label: SYSTEM_FIELD_CLASS_LABEL }
    ];
}


export function toTableRows(rows: FieldProtectionRow[], classLabels: ReadonlyMap<string, string>): FieldProtectionTableRow[] {
    return rows.map(row => ({
        ...row,
        key: `${row.source}:${row.source_id}:${row.name}`,
        classLabel: fieldClassLabel(row.protection, classLabels)
    }));
}


export function fieldClassLabel(protection: string | null, classLabels: ReadonlyMap<string, string>): string {
    if (!protection) {
        return '';
    }

    return protection === SYSTEM_FIELD_CLASS ? 'System' : classLabels.get(protection) ?? protection;
}


export function describeSource(row: FieldProtectionRow): string {
    return `${FIELD_SOURCE_LABELS[row.source] ?? row.source}: ${row.source_name}`;
}


/** One access for a single Type; per Type labels when a template field reaches several. */
export function describeGroupAccess(row: FieldProtectionRow, typeLabels: ReadonlyMap<number, string>): string {
    const entries = row.group ?? [];

    if (!entries.length) {
        return '';
    }

    const describe = (access: keyof typeof FIELD_ACCESS_LABELS, required: boolean) =>
        required ? `${FIELD_ACCESS_LABELS[access]}, required` : FIELD_ACCESS_LABELS[access];
    const distinct = new Set(entries.map(entry => describe(entry.access, entry.required)));

    if (distinct.size === 1) {
        return [...distinct][0];
    }

    return entries
        .map(entry => `${typeLabels.get(entry.type_id) ?? `Type ${entry.type_id}`}: ${describe(entry.access, entry.required)}`)
        .join('; ');
}


export function matchesSearch(row: FieldProtectionTableRow, search: string): boolean {
    const needle = search.trim().toLowerCase();

    return !needle || [row.name, row.label, row.kind, row.source_name, row.classLabel, row.regex ?? '']
        .some(value => value.toLowerCase().includes(needle));
}


export function sortRows(rows: FieldProtectionTableRow[], key: string, order: number): FieldProtectionTableRow[] {
    const value = (row: FieldProtectionTableRow): string | number => {
        switch (key) {
            case 'source_name': return row.source_name;
            case 'classLabel': return row.classLabel;
            case 'kind': return row.kind;
            case 'audit_relevant': return row.audit_relevant ? 1 : 0;
            case 'required': return row.required ? 1 : 0;
            default: return row.label || row.name;
        }
    };

    return [...rows].sort((left, right) => {
        const a = value(left);
        const b = value(right);
        const compared = typeof a === 'number' && typeof b === 'number'
            ? a - b
            : String(a).localeCompare(String(b), undefined, { sensitivity: 'base' });

        return compared * order;
    });
}
