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
import { FieldClass, FieldClassFieldOption } from '../models/field-class.model';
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
        ...fieldClasses.map(fieldClass => ({ name: fieldClass.name, label: fieldClass.name })),
        { name: SYSTEM_FIELD_CLASS, label: SYSTEM_FIELD_CLASS_LABEL }
    ];
}


export function toTableRows(rows: FieldProtectionRow[]): FieldProtectionTableRow[] {
    return rows.map(row => ({
        ...row,
        key: fieldKey(row),
        classLabel: fieldClassLabel(row.protection)
    }));
}


/** A field name repeats across sources, so the key names the source too. */
export function fieldKey(field: Pick<FieldProtectionRow, 'source' | 'source_id' | 'name'>): string {
    return `${field.source}:${field.source_id}:${field.name}`;
}


export function fieldClassLabel(protection: string | null): string {
    if (!protection) {
        return '';
    }

    return protection === SYSTEM_FIELD_CLASS ? 'System' : protection;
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


/** Regular fields where they are defined; a template field also names the Types it reaches. */
export function toFieldClassFieldOptions(
    rows: FieldProtectionRow[],
    typeLabels: ReadonlyMap<number, string>,
    className: string | null = null
): FieldClassFieldOption[] {
    return rows
        .filter(row => !row.protection || row.protection === className)
        .map(row => ({
            key: fieldKey(row),
            label: `${row.label || row.name} (${row.source_name})`,
            // The technical name tells apart two fields sharing a label.
            detail: row.source === 'template'
                ? `${row.name} · ${describeSource(row)}; on ${describeReach(row.reach, typeLabels)}`
                : `${row.name} · ${describeSource(row)}`,
            ref: { source: row.source, source_id: row.source_id, name: row.name }
        }))
        .sort((left, right) => left.label.localeCompare(right.label, undefined, { sensitivity: 'base' }));
}


/** Keys of the fields carrying the class. */
export function fieldKeysWithClass(rows: FieldProtectionRow[], className: string): string[] {
    return rows.filter(row => row.protection === className).map(fieldKey);
}


export function matchesFieldClassFieldOption(term: string, option: FieldClassFieldOption): boolean {
    const needle = term.trim().toLowerCase();

    return !needle || `${option.label} ${option.detail}`.toLowerCase().includes(needle);
}


function describeReach(typeIds: number[], typeLabels: ReadonlyMap<number, string>): string {
    return typeIds.length
        ? typeIds.map(typeId => typeLabels.get(typeId) ?? `Type ${typeId}`).join(', ')
        : 'no Type yet';
}
