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

import { ScopeCondition } from './scope-condition.model';
import { ScopeRole, ScopeRoleTypeOption } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** An assignment has no name, so its delete is confirmed with this word. */
export const ASSIGNMENT_DELETE_CONFIRM_WORD = 'DELETE';

/** Every object of the role's Types. */
export const ALL_OBJECTS_SCOPE = '*';

/** Every object, or only the objects matching all conditions. */
export type AssignmentScope = typeof ALL_OBJECTS_SCOPE | ScopeCondition[];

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
    /** Technical group name. */
    name?: string;
}

export interface AssignmentDialogOptions {
    groups: AssignmentGroupOption[];
    allScopeRoles: ScopeRole[];
    /** The roles the caller may hand out; a delegate gets only those within their own access. */
    scopeRoles: ScopeRole[];
    /** Types the caller may read. */
    typeOptions: ScopeRoleTypeOption[];
}

export type AssignmentForm = FormGroup<{
    group_id: FormControl<number | null>;
    role_id: FormControl<number | null>;
    allObjects: FormControl<boolean>;
    description: FormControl<string>;
    comment: FormControl<string>;
}>;

export interface AssignmentScopeModeOption {
    label: string;
    allObjects: boolean;
}

export const ASSIGNMENT_SCOPE_MODE_OPTIONS: readonly AssignmentScopeModeOption[] = [
    { label: 'Every object', allObjects: true },
    { label: 'Only matching objects', allObjects: false }
];
