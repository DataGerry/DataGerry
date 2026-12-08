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

import { ObjectLogRuleChange } from '../../../../models/cmdb-log';
import { FieldChangeEntry, FieldChangeRow } from './object-log-change-view.types';
import { toSafeIconSrc } from 'src/app/core/utils/icon-value.util';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The diff only lists changed entries, so a field added or removed by the save sits on one side only. */
export function pairByFieldName(oldEntries: FieldChangeEntry[], newEntries: FieldChangeEntry[]): FieldChangeRow[] {
    const oldByName = new Map(oldEntries.map(entry => [entry.name, entry]));
    const newByName = new Map(newEntries.map(entry => [entry.name, entry]));
    const names = [...new Set([...oldByName.keys(), ...newByName.keys()])].sort();

    return names.map(name => {
        const oldValue = oldByName.get(name)?.value;
        const newValue = newByName.get(name)?.value;

        return {
            name,
            oldValue,
            newValue,
            added: !oldByName.has(name),
            removed: !newByName.has(name),
            oldEmpty: isEmptyValue(oldValue),
            newEmpty: isEmptyValue(newValue),
            oldIconSrc: toSafeIconSrc(oldValue),
            newIconSrc: toSafeIconSrc(newValue)
        };
    });
}

/** Names the rules on the rows they wrote; a rule change on a field without a row gets its own. */
export function markRuleChanges(rows: FieldChangeRow[], ruleChanges: ObjectLogRuleChange[]): FieldChangeRow[] {
    const marked = rows.map(row => ({ ...row, ruleNames: [] as string[] }));
    const byName = new Map(marked.map(row => [row.name, row]));

    for (const change of ruleChanges) {
        let row = byName.get(change.field);

        if (!row) {
            row = {
                name: change.field,
                oldValue: change.before,
                newValue: change.after,
                added: false,
                removed: false,
                oldEmpty: isEmptyValue(change.before),
                newEmpty: isEmptyValue(change.after),
                oldIconSrc: toSafeIconSrc(change.before),
                newIconSrc: toSafeIconSrc(change.after),
                ruleNames: []
            };
            byName.set(change.field, row);
            marked.push(row);
        }

        if (!row.ruleNames.includes(change.rule_name)) {
            row.ruleNames.push(change.rule_name);
        }
    }

    return marked;
}

/** Values that would otherwise render as blank text. */
export function isEmptyValue(value: unknown): boolean {
    return value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0);
}
