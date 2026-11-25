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
/* ------------------------------------------------------------------------------------------------------------------ */

/** Every object of the role's Types; the only scope the backend accepts for now. */
export const ALL_OBJECTS_SCOPE = '*';

export type AssignmentScope = typeof ALL_OBJECTS_SCOPE;

export interface Assignment {
    public_id: number;
    group_id: number;
    role_id: number;
    scope: AssignmentScope;
    description: string;
}

export type AssignmentPayload = Omit<Assignment, 'public_id'>;

/** What deleting the assignment would do to the Types it reaches. */
export interface AssignmentUsage {
    locked_type_ids: number[];
    opened_type_ids: number[];
}
