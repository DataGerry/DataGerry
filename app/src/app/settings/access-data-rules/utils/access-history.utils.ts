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
import { AbstractControl, ValidationErrors } from '@angular/forms';

import {
    ACCESS_HISTORY_ACTION_LABELS,
    ACCESS_HISTORY_KIND_LABELS,
    ACCESS_HISTORY_SOURCE_LABELS,
    AccessHistoryDiffRow,
    AccessHistoryEntry,
    EMPTY_HISTORY_VALUE,
    MAX_RETENTION_DAYS
} from '../models/access-history.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Strings as they are, null and missing as "empty", anything else as compact JSON. */
export function formatHistoryValue(value: unknown): string {
    if (value === null || value === undefined) {
        return EMPTY_HISTORY_VALUE;
    }

    return typeof value === 'string' ? value : JSON.stringify(value);
}


/** One row per changed key, in the order the entry lists them. */
export function buildHistoryDiff(entry: AccessHistoryEntry): AccessHistoryDiffRow[] {
    return (entry.changed ?? []).map(key => ({
        key,
        before: formatHistoryValue(entry.before?.[key]),
        after: formatHistoryValue(entry.after?.[key])
    }));
}


export function historyActionLabel(action: string): string {
    return ACCESS_HISTORY_ACTION_LABELS[action as keyof typeof ACCESS_HISTORY_ACTION_LABELS] ?? action;
}


export function historyKindLabel(kind: string): string {
    return ACCESS_HISTORY_KIND_LABELS[kind as keyof typeof ACCESS_HISTORY_KIND_LABELS] ?? kind;
}


export function historySourceLabel(source: string): string {
    return ACCESS_HISTORY_SOURCE_LABELS[source as keyof typeof ACCESS_HISTORY_SOURCE_LABELS] ?? source;
}


/** A readable name of the changed document: its name and id, or a field and where it is defined. */
export function describeHistoryDocument(entry: AccessHistoryEntry, typeLabels: ReadonlyMap<number, string>): string {
    if (entry.kind === 'history_settings') {
        return 'Retention';
    }

    if (entry.kind === 'field_protection') {
        const [source, sourceId, ...field] = String(entry.document_id).split(':');
        const id = Number(sourceId);
        const where = source === 'type'
            ? typeLabels.get(id) ?? `Type ${sourceId}`
            : `Section template ${sourceId}`;

        return field.length ? `${field.join(':')} on ${where}` : String(entry.document_id);
    }

    const document = entry.after ?? entry.before;
    const name = document?.['name'] ?? document?.['label'];

    return typeof name === 'string' && name ? `${name} (#${entry.document_id})` : `#${entry.document_id}`;
}


/** A whole number of days within the backend's range; empty is left to `required`. */
export function retentionDaysValidator(control: AbstractControl<string>): ValidationErrors | null {
    const value = control.value?.trim();

    if (!value) {
        return null;
    }

    const days = Number(value);

    return /^\d+$/.test(value) && days >= 1 && days <= MAX_RETENTION_DAYS ? null : { retentionDays: true };
}
