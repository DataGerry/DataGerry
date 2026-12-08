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
import { FieldKindEntry } from '../../../models/field-kind-change';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A change to or from these kinds empties the field on every object, so it is warned about. */
const RESET_WARNED_KINDS: ReadonlySet<string> = new Set(['link', 'icon']);


/** Copies the field kinds of a Type, so later edits of its fields leave the copy untouched. */
export function snapshotFieldKinds(fields: ReadonlyArray<unknown> | null | undefined): FieldKindEntry[] {
    return (fields ?? [])
        .filter((field): field is Record<string, unknown> => typeof field === 'object' && field !== null)
        .filter(field => typeof field['name'] === 'string' && typeof field['type'] === 'string')
        .map(field => ({
            name: field['name'] as string,
            type: field['type'] as string,
            label: typeof field['label'] === 'string' && field['label'] ? field['label'] : field['name'] as string
        }));
}


/** Fields kept by name whose kind changes to or from a warned kind; the server empties them on every object. */
export function findResettingKindChanges(
    stored: ReadonlyArray<FieldKindEntry>,
    fields: ReadonlyArray<unknown> | null | undefined
): FieldKindEntry[] {
    const storedKinds = new Map(stored.map(entry => [entry.name, entry.type]));

    return snapshotFieldKinds(fields).filter(field => {
        const storedKind = storedKinds.get(field.name);

        return storedKind !== undefined && storedKind !== field.type
            && (RESET_WARNED_KINDS.has(storedKind) || RESET_WARNED_KINDS.has(field.type));
    });
}
