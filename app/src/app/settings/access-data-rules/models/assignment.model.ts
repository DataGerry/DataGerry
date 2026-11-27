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
import { FormControl, FormGroup } from '@angular/forms';

import { ScopeRole, ScopeRoleTypeOption } from './scope-role.model';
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

/** A user group the assignment dialog and the group filter can offer. */
export interface AssignmentGroupOption {
    public_id: number;
    label: string;
}

export interface AssignmentDialogOptions {
    groups: AssignmentGroupOption[];
    scopeRoles: ScopeRole[];
    /** Types the caller may read. */
    typeOptions: ScopeRoleTypeOption[];
}

export type AssignmentForm = FormGroup<{
    group_id: FormControl<number | null>;
    role_id: FormControl<number | null>;
    description: FormControl<string>;
}>;

/** What an assignment write does to the Types of the roles involved. */
export interface TypeAccessChange {
    /** Types no assigned role named before; they become visible only through assignments. */
    restricted: number[];
    /** Types no assigned role names afterwards; every group may then do everything with them. */
    opened: number[];
}

/** The Types a set of assigned roles names. */
export interface NamedTypes {
    everyType: boolean;
    ids: Set<number>;
}

export interface AccessChangeReview {
    confirmed: boolean;
    /** The user agreed to open Types, so the write may send unrestrict. */
    opensTypes: boolean;
}
