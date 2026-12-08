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
import { FieldClass } from './field-class.model';
import { ScopeCatalogue, ScopeTypeFields } from './scope-condition.model';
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
    Details = 0,
    Group = 1,
    Access = 2,
    Objects = 3,
    Fields = 4,
    Review = 5
}

export const RULE_WIZARD_STEP_ORDER: readonly RuleWizardStep[] = [
    RuleWizardStep.Details,
    RuleWizardStep.Group,
    RuleWizardStep.Access,
    RuleWizardStep.Objects,
    RuleWizardStep.Fields,
    RuleWizardStep.Review
];

/** Option lists open above the dialog, so the step pane never clips them. */
export const RULE_WIZARD_DROPDOWN_HOST = '.dg-modal-window';

/** Frontend hints only; the backend judges every save. */
export interface RuleWizardPermissions {
    canSave: boolean;
    canCreateRole: boolean;
}

/** What the wizard loads once it opens. */
export interface RuleWizardLoadedOptions {
    catalogue: ScopeCatalogue;
    typeFields: ScopeTypeFields[];
    fieldClasses: FieldClass[];
    /** Members per group id; a group left out has an unknown count. */
    memberCounts: ReadonlyMap<number, number>;
}

/** What the step rail needs to judge each step. */
export interface RuleWizardRailContext {
    current: RuleWizardStep;
    furthest: RuleWizardStep;
    attempted: ReadonlySet<RuleWizardStep>;
    isValid: (step: RuleWizardStep) => boolean;
    summary: (step: RuleWizardStep) => string;
    problem: (step: RuleWizardStep) => string;
}

export interface RuleWizardStepText {
    label: string;
    title: string;
    lead: string;
}

export const RULE_WIZARD_STEP_TEXTS: Readonly<Record<RuleWizardStep, RuleWizardStepText>> = {
    [RuleWizardStep.Group]: {
        label: 'Group',
        title: 'Who gets access?',
        lead: 'Choose the user group. Its members get the rights you set in the next steps.'
    },
    [RuleWizardStep.Access]: {
        label: 'Access',
        title: 'What may they do?',
        lead: 'Choose what members may do, then the Types this rule covers.'
    },
    [RuleWizardStep.Objects]: {
        label: 'Objects',
        title: 'On which objects?',
        lead: 'Every object of the chosen Types, or only the objects that match your conditions.'
    },
    [RuleWizardStep.Fields]: {
        label: 'Fields',
        title: 'Which fields may they change?',
        lead: 'Regular fields belong to no field class. A field class protects sensitive fields such as prices.'
    },
    [RuleWizardStep.Details]: {
        label: 'Name and notes',
        title: 'What is this rule for?',
        lead: 'Everything here is optional. Notes help others see why the access exists.'
    },
    [RuleWizardStep.Review]: {
        label: 'Review',
        title: 'Check and save',
        lead: 'Nothing is saved yet. This is what the rule would do.'
    }
};

/** One option card of a two-way choice such as "Every object" or "Only matching objects". */
export interface RuleWizardChoice {
    value: boolean;
    label: string;
    hint: string;
}

export const RULE_WIZARD_TYPE_CHOICES: readonly RuleWizardChoice[] = [
    { value: false, label: 'Selected Types', hint: 'Only the Types you pick below.' },
    { value: true, label: 'Every Type', hint: 'All current Types and any Type created later.' }
];

export const RULE_WIZARD_OBJECT_CHOICES: readonly RuleWizardChoice[] = [
    { value: true, label: 'Every object', hint: 'All objects of the chosen Types.' },
    { value: false, label: 'Only matching objects', hint: 'Objects must match every condition you add.' }
];

export const RULE_WIZARD_OPERATION_ICONS: Readonly<Record<AccessOperation, string>> = {
    view: 'fas fa-eye',
    create: 'fas fa-plus',
    edit: 'fas fa-pen',
    delete: 'far fa-trash-alt'
};

/** A user group in the wizard's group list. */
export interface RuleWizardGroupOption {
    public_id: number;
    label: string;
    initials: string;
    /** The technical name, shown only when it differs from the label. */
    detail: string;
    /** Null while unknown, e.g. for a caller who may not view users. */
    members: number | null;
}

/** One line of the review summary, with the step that changes it. */
export interface RuleWizardReviewRow {
    label: string;
    value: string;
    step: RuleWizardStep;
}

export const RULE_WIZARD_FIELD_CHOICE_PROBLEM = 'Create and Edit need regular fields, a field class or both.';

export type RuleWizardStepState = 'current' | 'done' | 'error' | 'todo';

/** One entry of the step rail. */
export interface RuleWizardRailStep {
    step: RuleWizardStep;
    label: string;
    /** The answer so far, or why the step needs attention. */
    summary: string;
    state: RuleWizardStepState;
    reachable: boolean;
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

export type RuleWizardValue = ReturnType<RuleWizardForm['getRawValue']>;

export type RuleCheckStatus = 'idle' | 'checking' | 'done' | 'invalid' | 'failed';

export interface RuleCheckState {
    status: RuleCheckStatus;
    result: AccessRuleCheck | null;
    /** The judged rule, serialised; a save needs a check of the same rule. */
    requestKey: string;
    error: string;
}
