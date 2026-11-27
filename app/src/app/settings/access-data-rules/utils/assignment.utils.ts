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
import { Assignment, AssignmentPayload, NamedTypes, TypeAccessChange } from '../models/assignment.model';
import { ScopeRole } from '../models/scope-role.model';
import { isAllTypes } from './scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/**
 * The Types an assignment write restricts and opens, comparing which Types the assigned roles name before and after.
 * A role on every Type is resolved against the Types the caller can read.
 */
export function getTypeAccessChange(
    before: Assignment[],
    after: Assignment[],
    rolesById: ReadonlyMap<number, ScopeRole>,
    readableTypeIds: number[]
): TypeAccessChange {
    const namedBefore = getNamedTypes(before, rolesById);
    const namedAfter = getNamedTypes(after, rolesById);

    return {
        restricted: getTypesOnlyIn(namedAfter, namedBefore, readableTypeIds),
        opened: getTypesOnlyIn(namedBefore, namedAfter, readableTypeIds)
    };
}


/** Keys of the payload that differ from the stored assignment; PUT keeps every key it does not receive. */
export function getAssignmentChanges(stored: Assignment, payload: AssignmentPayload): Partial<AssignmentPayload> {
    const changes: Partial<AssignmentPayload> = {};

    if (payload.group_id !== stored.group_id) {
        changes.group_id = payload.group_id;
    }

    if (payload.role_id !== stored.role_id) {
        changes.role_id = payload.role_id;
    }

    if (payload.description !== stored.description) {
        changes.description = payload.description;
    }

    return changes;
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function getNamedTypes(assignments: Assignment[], rolesById: ReadonlyMap<number, ScopeRole>): NamedTypes {
    const ids = new Set<number>();
    let everyType = false;

    for (const assignment of assignments) {
        const role = rolesById.get(assignment.role_id);

        if (!role) {
            continue;
        }

        if (isAllTypes(role.types)) {
            everyType = true;
        } else {
            role.types.forEach(typeId => ids.add(typeId));
        }
    }

    return { everyType, ids };
}


function getTypesOnlyIn(named: NamedTypes, other: NamedTypes, readableTypeIds: number[]): number[] {
    if (other.everyType) {
        return [];
    }

    const candidates = named.everyType ? new Set([...readableTypeIds, ...named.ids]) : named.ids;

    return [...candidates].filter(typeId => !other.ids.has(typeId)).sort((left, right) => left - right);
}
