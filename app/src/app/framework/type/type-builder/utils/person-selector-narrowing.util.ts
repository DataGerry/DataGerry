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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { PERSON_KINDS, PersonKind } from '../../../models/person-selector';
import {
    PersonFieldUsageResponse,
    PersonSelectorDefinition,
    PersonSelectorNarrowing
} from '../../../models/person-field-usage';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The usage route names at most this many objects. */
const OBJECT_ID_LIMIT = 20;

const KIND_NAMES: Record<PersonKind, string> = {
    PERSON: 'persons',
    PERSON_GROUP: 'person groups'
};


export function isPersonSelector(field: unknown): field is PersonSelectorDefinition {
    return typeof field === 'object' && field !== null && (field as PersonSelectorDefinition).type === 'person';
}


/** Copies the person selectors of a Type, so later edits of its fields leave the copy untouched. */
export function snapshotPersonSelectors(fields: ReadonlyArray<unknown> | null | undefined): PersonSelectorDefinition[] {
    return structuredClone((fields ?? []).filter(isPersonSelector));
}


/** The person selectors both versions declare that the edited version narrows, matching the backend's rule. */
export function findPersonSelectorNarrowings(
    storedFields: ReadonlyArray<unknown>,
    editedFields: ReadonlyArray<unknown> | null | undefined
): PersonSelectorNarrowing[] {
    const stored = new Map(storedFields.filter(isPersonSelector).map(field => [field.name, field]));
    const narrowings: PersonSelectorNarrowing[] = [];

    for (const field of (editedFields ?? []).filter(isPersonSelector)) {
        const old = stored.get(field.name);

        if (!old) {
            continue;
        }

        const becomesSingle = isMultiple(old) && !isMultiple(field);
        const editedKinds = selectableKinds(field);
        const droppedKinds = selectableKinds(old).filter(kind => !editedKinds.includes(kind));

        if (becomesSingle || droppedKinds.length) {
            narrowings.push({ name: field.name, label: field.label || field.name, becomesSingle, droppedKinds });
        }
    }

    return narrowings;
}


/** Plain-words problems a narrowing would cause for the stored objects; empty when it is safe. */
export function describePersonSelectorConflicts(
    narrowing: PersonSelectorNarrowing,
    usage: PersonFieldUsageResponse | null
): string[] {
    const problems: string[] = [];
    const objectIds = usage?.objects_with_several ?? [];
    const hiddenCount = usage?.hidden_count ?? 0;
    const usedKinds = narrowing.droppedKinds.filter(kind => (usage?.kinds_used ?? []).includes(kind));

    if (narrowing.becomesSingle && (objectIds.length || hiddenCount > 0)) {
        problems.push(`"${narrowing.label}" would hold only one selection, but ${describeHolders(objectIds, hiddenCount)} `
            + 'several. Leave one in each, or keep several allowed.');
    }

    if (usedKinds.length) {
        const kinds = usedKinds.map(kind => KIND_NAMES[kind]).join(' and ');

        problems.push(`"${narrowing.label}" would no longer offer ${kinds}, but objects still have them selected. `
            + `Remove those selections first, or keep ${kinds} selectable.`);
    }

    return problems;
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

/** Visible objects by number; the ones the user may not see only as a count. */
function describeHolders(objectIds: number[], hiddenCount: number): string {
    const truncated = objectIds.length >= OBJECT_ID_LIMIT;
    const names: string[] = [];

    if (objectIds.length === 1) {
        names.push(`object ${objectIds[0]}`);
    } else if (objectIds.length) {
        names.push(`objects ${objectIds.join(', ')}${truncated ? ' and others' : ''}`);
    }

    if (hiddenCount > 0) {
        names.push(`${hiddenCount} ${hiddenCount === 1 ? 'object' : 'objects'} you cannot see`);
    }

    const verb = objectIds.length + hiddenCount === 1 ? 'holds' : 'hold';

    return `${names.join(truncated ? ', plus ' : ' and ')} ${verb}`;
}


function isMultiple(field: PersonSelectorDefinition): boolean {
    return field.multiple === true;
}


function selectableKinds(field: PersonSelectorDefinition): PersonKind[] {
    const raw = Array.isArray(field.selectable) ? field.selectable : [];

    return PERSON_KINDS.filter(kind => raw.includes(kind));
}
