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

import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { Assignment, AssignmentUsage } from './assignment.model';
import { FieldClass } from './field-class.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Covers every Type, including Types created later. */
export const ALL_TYPES = '*';

export type AllTypes = typeof ALL_TYPES;

export const SCOPE_ROLE_NAME_MAX_LENGTH = 255;

export interface ScopeRole {
    public_id: number;
    name: string;
    description: string;
    types: number[] | AllTypes;
    operations: AccessOperation[];
    /** Whether the role may write fields that carry no field class. */
    write_regular_fields: boolean;
    /** Field class names. */
    field_classes: string[];
}

export type ScopeRolePayload = Omit<ScopeRole, 'public_id'>;

/** The assignments deleted with the role, and what losing them does to the Types they reach. */
export interface ScopeRoleUsage extends AssignmentUsage {
    assignments: Assignment[];
}

/** A Type the role dialog can offer. */
export interface ScopeRoleTypeOption {
    public_id: number;
    label: string;
}

export interface ScopeRoleTypeCoverageOption {
    label: string;
    allTypes: boolean;
}

export const SCOPE_ROLE_TYPE_COVERAGE_OPTIONS: readonly ScopeRoleTypeCoverageOption[] = [
    { label: 'Selected Types', allTypes: false },
    { label: 'Every Type', allTypes: true }
];

export const SCOPE_ROLE_OPERATION_HINTS: Readonly<Record<AccessOperation, string>> = {
    view: 'Open and list the objects.',
    create: 'Add new objects.',
    edit: 'Change existing objects.',
    delete: 'Remove objects.'
};

export interface ScopeRoleDialogOptions {
    typeOptions: ScopeRoleTypeOption[];
    fieldClasses: FieldClass[];
}

export type ScopeRoleForm = FormGroup<{
    name: FormControl<string>;
    description: FormControl<string>;
    allTypes: FormControl<boolean>;
    types: FormControl<number[]>;
    operations: FormControl<AccessOperation[]>;
    write_regular_fields: FormControl<boolean>;
    field_classes: FormControl<string[]>;
    comment: FormControl<string>;
}>;
