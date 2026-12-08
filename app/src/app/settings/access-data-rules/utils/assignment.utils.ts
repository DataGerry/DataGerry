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
import { Assignment, AssignmentPayload } from '../models/assignment.model';
/* ------------------------------------------------------------------------------------------------------------------ */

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

