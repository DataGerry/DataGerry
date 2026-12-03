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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { FormControl, FormGroup } from '@angular/forms';

import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { Assignment, AssignmentGroupOption, AssignmentScope } from './assignment.model';
import { AssignmentSimulation } from './assignment-simulation.model';
import { ScopeRole, ScopeRolePayload, ScopeRoleTypeOption } from './scope-role.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Body of POST /access/rules/check and POST /access/rules. */
export interface AccessRuleRequest {
    group_id: number;
    role: ScopeRolePayload;
    scope: AssignmentScope;
    description: string;
    comment?: string;
}

export interface AccessRuleCheck {
    /** A stored role grants exactly the same; the save uses it instead of creating one. */
    role_reused: boolean;
    reused_role_id: number | null;
    /** A new role has role_id 0 here. */
    simulation: AssignmentSimulation;
}

export interface AccessRuleSaveResult {
    role_id: number;
    role_reused: boolean;
    assignment_id: number;
    result: {
        role: ScopeRole;
        assignment: Assignment;
    };
}

export interface RuleWizardOptions {
    groups: AssignmentGroupOption[];
    /** Every stored role, to name a reused one. */
    scopeRoles: ScopeRole[];
    /** Types the caller may read. */
    typeOptions: ScopeRoleTypeOption[];
}

export enum RuleWizardStep {
    Group = 0,
    What = 1,
    Where = 2,
    Fields = 3,
    Check = 4,
    Summary = 5
}

export type RuleWizardForm = FormGroup<{
    group_id: FormControl<number | null>;
    role_name: FormControl<string>;
    role_description: FormControl<string>;
    allTypes: FormControl<boolean>;
    types: FormControl<number[]>;
    operations: FormControl<AccessOperation[]>;
    allObjects: FormControl<boolean>;
    write_regular_fields: FormControl<boolean>;
    field_classes: FormControl<string[]>;
    description: FormControl<string>;
    comment: FormControl<string>;
}>;

export type RuleCheckStatus = 'idle' | 'checking' | 'done' | 'invalid' | 'failed';

export interface RuleCheckState {
    status: RuleCheckStatus;
    result: AccessRuleCheck | null;
    /** The judged rule, serialised; a save needs a check of the same rule. */
    requestKey: string;
    error: string;
}
