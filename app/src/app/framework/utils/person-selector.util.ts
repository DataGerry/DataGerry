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
    PERSON_KIND_ICONS,
    PERSON_KIND_LABELS,
    PersonDisplayEntry,
    PersonSelection
} from '../models/person-selector';
/* ------------------------------------------------------------------------------------------------------------------ */

const INACTIVE_REFUSAL = /^The person selector '(.+?)' may not newly select deactivated objects/;


/** A person without a display name is still identifiable by its type and id; a deactivated one is marked. */
export function personDisplayLabel(selection: PersonSelection): string {
    const label = selection.label?.trim() || `${selection.type_label} #${selection.object_id}`;

    return selection.active === false ? `${label} (inactive)` : label;
}


/** A bare id has no selection the reader may see, so it is shown by number and not linked. */
export function personDisplayEntry(person: PersonSelection | number): PersonDisplayEntry {
    if (typeof person === 'number') {
        return { object_id: person, label: `#${person}`, icon: null, kind_label: null, linked: false };
    }

    return {
        object_id: person.object_id,
        label: personDisplayLabel(person),
        icon: PERSON_KIND_ICONS[person.kind] ?? null,
        kind_label: PERSON_KIND_LABELS[person.kind] ?? null,
        linked: Number.isInteger(person.object_id)
    };
}


/** The field an INACTIVE refusal names, or null for any other message. */
export function inactiveSelectorField(message: unknown): string | null {
    return typeof message === 'string' ? (INACTIVE_REFUSAL.exec(message)?.[1] ?? null) : null;
}


/** The ids a stored person value holds, whatever its shape. */
export function personValueIds(value: unknown): number[] {
    const values = Array.isArray(value) ? value : [value];

    return values.filter((id): id is number => Number.isInteger(id));
}
