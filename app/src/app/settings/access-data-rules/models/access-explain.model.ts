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
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { FieldAccess } from 'src/app/core/models/field-access.model';
import { ScopeCondition } from './scope-condition.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The check that decided an operation, in the order they are made. */
export type ExplainStep =
    | 'user_inactive'
    | 'functional_right'
    | 'type_inactive'
    | 'unrestricted'
    | 'scope'
    | 'field_class';

export const EXPLAIN_STEP_TEXTS: Readonly<Record<ExplainStep, string>> = {
    user_inactive: 'The user account is inactive.',
    functional_right: 'The user groups lack the right for this action.',
    type_inactive: 'The Type is inactive, so its objects cannot be changed.',
    unrestricted: 'No access rule restricts this Type.',
    scope: 'Decided by the assignments.',
    field_class: 'Decided by field classes the user may not write.'
};

/** Per user group: `depends_on_member` when a condition naming the member could decide. */
export type ExplainVerdict = 'allowed' | 'denied' | 'depends_on_member';

export const EXPLAIN_VERDICT_LABELS: Readonly<Record<ExplainVerdict, string>> = {
    allowed: 'Allowed',
    denied: 'Denied',
    depends_on_member: 'Depends on the user'
};

export interface OperationExplanation {
    operation: AccessOperation;
    allowed: boolean;
    /** The object right the operation needs. */
    right: string;
    assignment_ids: number[];
    refused_fields: string[];
    step: ExplainStep;
    /** Only in the per group explanation. */
    verdict?: ExplainVerdict;
}

export interface ConditionExplanation {
    condition: ScopeCondition;
    /** Null when only a user's explanation can answer it. */
    met: boolean | null;
}

export interface AssignmentExplanation {
    assignment_id: number;
    group_id: number;
    role_id: number;
    operations: AccessOperation[];
    unconditional: boolean;
    conditions: ConditionExplanation[];
    matched: boolean | null;
    grants_here: AccessOperation[];
}

export interface FieldRuleRef {
    rule_id: number;
    rule_name: string;
}

export interface FieldExplanation {
    name: string;
    access: FieldAccess;
    set_by: FieldRuleRef[];
}

export interface ExplainedObject {
    public_id: number;
    type_id: number;
    type_active: boolean;
}

export interface UserExplanation {
    user: {
        public_id: number;
        user_name: string;
        active: boolean;
        group_ids: number[];
    };
    object: ExplainedObject;
    operations: OperationExplanation[];
    assignments: AssignmentExplanation[];
    fields: FieldExplanation[];
}

export interface GroupExplanation {
    group_id: number;
    name: string;
    operations: OperationExplanation[];
    assignments: AssignmentExplanation[];
}

export interface ObjectExplanation {
    object: ExplainedObject;
    /** Whether any assignment restricts the Type. */
    restricted: boolean;
    groups: GroupExplanation[];
}

export interface ExplainUserOption {
    public_id: number;
    label: string;
}

/** How an operation or a condition reads in the explanation, for its badge. */
export type ExplainTone = 'allowed' | 'denied' | 'depends';

/** A user group in the group list, with the operations it may take. */
export interface ExplainGroupItem {
    group_id: number;
    name: string;
    initials: string;
    allowed: string[];
    depends: string[];
}

/** An assignment named in an operation's reason. */
export interface ExplainAssignmentRef {
    assignment_id: number;
    label: string;
}

/** One operation as a row of the actions table. */
export interface ExplainOperationRow {
    operation: AccessOperation;
    label: string;
    tone: ExplainTone;
    verdict: string;
    /** Leads the assignment tags, or is the whole reason when there are none. */
    reason: string;
    assignments: ExplainAssignmentRef[];
    refusedFields: string[];
}

/** The operations of a group or a user, ready for the detail pane. */
export interface ExplainDetail {
    rows: ExplainOperationRow[];
    summary: string;
}

/** How an operation reads inside a sentence. */
export const EXPLAIN_OPERATION_VERBS: Readonly<Record<AccessOperation, { verb: string; gerund: string }>> = {
    view: { verb: 'view', gerund: 'viewing' },
    create: { verb: 'create', gerund: 'creating' },
    edit: { verb: 'edit', gerund: 'editing' },
    delete: { verb: 'delete', gerund: 'deleting' }
};

/** Whether the user may take every, some or none of the operations. */
export type ExplainSummaryTone = 'allowed' | 'partial' | 'denied';

export const EXPLAIN_SUMMARY_ICONS: Readonly<Record<ExplainSummaryTone, string>> = {
    allowed: 'fas fa-circle-check',
    partial: 'fas fa-circle-half-stroke',
    denied: 'fas fa-ban'
};

/** The plain-language answer above the access path. */
export interface ExplainSummary {
    tone: ExplainSummaryTone;
    headline: string;
    details: string[];
}

export interface ExplainPathGroup {
    group_id: number;
    name: string;
    /** Holds an assignment that grants something on this object. */
    grants: boolean;
}

export interface ExplainPathAssignment {
    assignment_id: number;
    role: string;
    group: string;
    appliesTo: string;
    grants: string;
    /** Grants something on this object. */
    reaches: boolean;
}

export interface ExplainPathResult {
    operation: AccessOperation;
    label: string;
    allowed: boolean;
}

/** User, user groups, assignments and result: how one user's access was worked out. */
export interface ExplainPath {
    groups: ExplainPathGroup[];
    assignments: ExplainPathAssignment[];
    results: ExplainPathResult[];
}

/** The part of a Type field the explanation reads to label a field. */
export interface ExplainTypeField {
    name?: string;
    label?: string;
}

export interface ExplainFieldRow {
    name: string;
    /** The field's label from its Type, or null when the Type does not name it. */
    label: string | null;
    access: string;
    rules: string;
}
