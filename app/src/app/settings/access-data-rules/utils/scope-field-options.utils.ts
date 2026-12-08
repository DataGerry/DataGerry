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
import {
    SCOPE_PERSON_KIND,
    ScopeCatalogue,
    ScopeFieldOption,
    ScopeOption,
    ScopeTypeFields
} from '../models/scope-condition.model';
import { isOptionKind, isRecord } from './scope-value.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const MULTI_DATA_SECTION = 'multi-data-section';

/**
 * The object keys, then the fields of the role's Types a condition may compare, as the backend resolves them:
 * comparable kinds only, no field of a multi-data section, and no field whose Types disagree on its kind.
 */
export function buildScopeFieldOptions(types: ScopeTypeFields[], catalogue: ScopeCatalogue): ScopeFieldOption[] {
    const objectKeys = objectKeyOptions(catalogue);
    const byName = new Map<string, ScopeFieldOption>();
    // A Type field named like an object key compares the object's key instead.
    const conflicting = new Set<string>(objectKeys.map(option => option.name));

    for (const type of types) {
        const mdsNames = multiDataFieldNames(type);

        for (const field of type.fields ?? []) {
            const option = toFieldOption(field, catalogue);

            if (!option || mdsNames.has(option.name) || conflicting.has(option.name)) {
                continue;
            }

            const known = byName.get(option.name);

            if (!known) {
                byName.set(option.name, option);
            } else if (known.kind !== option.kind) {
                byName.delete(option.name);
                conflicting.add(option.name);
            } else {
                known.options = [...new Set([...known.options, ...option.options])];
                known.selectable = [...new Set([...known.selectable, ...option.selectable])];
            }
        }
    }

    return [...objectKeys, ...[...byName.values()].sort((left, right) => left.label.localeCompare(right.label))];
}


/** A stored user id stays selectable even when the user is gone, since the backend keeps it. */
export function withStoredUsers(users: ScopeOption[], storedIds: ReadonlyArray<string | null>): ScopeOption[] {
    const known = new Set(users.map(user => user.value));
    const missing = [...new Set(storedIds)]
        .filter((id): id is string => !!id && !known.has(id))
        .map(id => ({ value: id, label: `User #${id}` }));

    return missing.length ? [...users, ...missing] : users;
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function objectKeyOptions(catalogue: ScopeCatalogue): ScopeFieldOption[] {
    return (catalogue.object_keys ?? [])
        .filter(key => !!catalogue.kind_operators[key.kind])
        .map(key => ({ name: key.name, label: key.label, kind: key.kind, options: [], selectable: [], objectKey: true }));
}


function toFieldOption(field: unknown, catalogue: ScopeCatalogue): ScopeFieldOption | null {
    if (!isRecord(field) || typeof field['name'] !== 'string' || typeof field['type'] !== 'string') {
        return null;
    }

    const kind = field['type'] === SCOPE_PERSON_KIND && field['multiple'] === true
        ? catalogue.multiple_person_kind
        : field['type'];

    if (!catalogue.kind_operators[kind]) {
        return null;
    }

    const label = typeof field['label'] === 'string' && field['label'].trim() ? field['label'] : field['name'];

    return {
        name: field['name'],
        label: label === field['name'] ? label : `${label} (${field['name']})`,
        kind,
        options: optionNames(field),
        selectable: Array.isArray(field['selectable'])
            ? field['selectable'].filter((marker): marker is string => typeof marker === 'string')
            : []
    };
}


function optionNames(field: Record<string, unknown>): string[] {
    if (!isOptionKind(field['type'] as string) || !Array.isArray(field['options'])) {
        return [];
    }

    return field['options']
        .map(option => isRecord(option) ? option['name'] : null)
        .filter((name): name is string => typeof name === 'string');
}


function multiDataFieldNames(type: ScopeTypeFields): Set<string> {
    const names = new Set<string>();

    for (const section of type.render_meta?.sections ?? []) {
        if (isRecord(section) && section['type'] === MULTI_DATA_SECTION && Array.isArray(section['fields'])) {
            section['fields'].filter((name): name is string => typeof name === 'string').forEach(name => names.add(name));
        }
    }

    return names;
}
