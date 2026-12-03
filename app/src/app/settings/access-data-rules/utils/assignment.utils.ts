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
import { ALL_OBJECTS_SCOPE, Assignment, AssignmentPayload, AssignmentScope } from '../models/assignment.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const TYPES_LOCKED_HINT = 'readable by no user group';

/** Keys of the payload that differ from the stored assignment; PUT keeps every key it does not receive. */
export function getAssignmentChanges(stored: Assignment, payload: AssignmentPayload): Partial<AssignmentPayload> {
    const changes: Partial<AssignmentPayload> = {};

    if (payload.group_id !== stored.group_id) {
        changes.group_id = payload.group_id;
    }

    if (payload.role_id !== stored.role_id) {
        changes.role_id = payload.role_id;
    }

    if (JSON.stringify(payload.scope) !== JSON.stringify(stored.scope)) {
        changes.scope = payload.scope;
    }

    if (payload.description !== stored.description) {
        changes.description = payload.description;
    }

    return changes;
}


/** The lock guard refuses a first conditional assignment on an open Type unless some group views all its objects. */
export function lockGuardHint(message: string, scope: AssignmentScope): string {
    return scope !== ALL_OBJECTS_SCOPE && message.includes(TYPES_LOCKED_HINT)
        ? 'Only matching objects would leave the other objects of these Types visible to nobody. '
            + 'First give a user group this role with "Every object", then add the conditional assignment.'
        : '';
}
