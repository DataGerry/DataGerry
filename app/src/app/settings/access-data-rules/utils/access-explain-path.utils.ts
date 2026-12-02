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
import { ACCESS_OPERATION_LABELS } from 'src/app/core/models/access-operation.model';
import { FIELD_ACCESS_LABELS } from 'src/app/core/models/field-access.model';
import {
    AssignmentExplanation,
    EXPLAIN_OPERATION_VERBS,
    EXPLAIN_STEP_TEXTS,
    ExplainFieldRow,
    ExplainPath,
    ExplainPathAssignment,
    ExplainSummary,
    ExplainTypeField,
    FieldExplanation,
    OperationExplanation,
    UserExplanation
} from '../models/access-explain.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** "a", "a and b", "a, b and c". */
export function joinWords(words: string[], conjunction: 'and' | 'or' = 'and'): string {
    if (words.length < 2) {
        return words[0] ?? '';
    }

    return `${words.slice(0, -1).join(', ')} ${conjunction} ${words[words.length - 1]}`;
}


export function buildExplainSummary(result: UserExplanation, objectLabel: string,
    groupNames: ReadonlyMap<number, string>): ExplainSummary {
    const user = result.user.user_name;
    const allowed = result.operations.filter(operation => operation.allowed);
    const denied = result.operations.filter(operation => !operation.allowed);
    const verbs = allowed.map(operation => EXPLAIN_OPERATION_VERBS[operation.operation].verb);

    let headline = `${user} may ${joinWords(verbs)} ${objectLabel}.`;

    if (!allowed.length) {
        headline = `${user} may not do anything with ${objectLabel}.`;
    } else if (denied.length) {
        headline = `${user} may only ${joinWords(verbs)} ${objectLabel}.`;
    }

    return {
        tone: !allowed.length ? 'denied' : denied.length ? 'partial' : 'allowed',
        headline,
        details: [reachSentence(result, groupNames), ...deniedSentences(denied)].filter(Boolean)
    };
}


export function buildExplainPath(result: UserExplanation, groupNames: ReadonlyMap<number, string>,
    roleNames: ReadonlyMap<number, string>): ExplainPath {
    const grantingGroups = new Set(reachingAssignments(result.assignments).map(assignment => assignment.group_id));

    const assignments: ExplainPathAssignment[] = result.assignments
        .map(assignment => ({
            assignment_id: assignment.assignment_id,
            role: roleNames.get(assignment.role_id) ?? `Scope role ${assignment.role_id}`,
            group: groupName(assignment.group_id, groupNames),
            appliesTo: appliesTo(assignment),
            grants: assignment.grants_here.map(operation => ACCESS_OPERATION_LABELS[operation]).join(', ')
                || 'Nothing here',
            reaches: assignment.grants_here.length > 0
        }))
        .sort((first, second) => Number(second.reaches) - Number(first.reaches));

    return {
        groups: result.user.group_ids.map(groupId => ({
            group_id: groupId,
            name: groupName(groupId, groupNames),
            grants: grantingGroups.has(groupId)
        })),
        assignments,
        results: result.operations.map(operation => ({
            operation: operation.operation,
            label: ACCESS_OPERATION_LABELS[operation.operation],
            allowed: operation.allowed
        }))
    };
}


/** A field the Type does not list keeps only its name. */
export function buildFieldRows(fields: FieldExplanation[], typeFields: ExplainTypeField[]): ExplainFieldRow[] {
    const labels = new Map(typeFields.filter(field => field.name).map(field => [field.name, field.label]));

    return fields.map(field => ({
        name: field.name,
        label: labels.get(field.name) || null,
        access: FIELD_ACCESS_LABELS[field.access] ?? field.access,
        rules: field.set_by.map(rule => rule.rule_name).join(', ')
    }));
}

/* ------------------------------------------------------------------------------------------------------------------ */

function reachingAssignments(assignments: AssignmentExplanation[]): AssignmentExplanation[] {
    return assignments.filter(assignment => assignment.grants_here.length > 0);
}


function groupName(groupId: number, groupNames: ReadonlyMap<number, string>): string {
    return groupNames.get(groupId) ?? `Group ${groupId}`;
}


function appliesTo(assignment: AssignmentExplanation): string {
    if (assignment.unconditional) {
        return 'Every object';
    }

    if (assignment.matched === null) {
        return 'Depends on the user';
    }

    return assignment.matched ? 'Its conditions match this object' : 'Its conditions do not match this object';
}


function reachSentence(result: UserExplanation, groupNames: ReadonlyMap<number, string>): string {
    if (result.operations.some(operation => operation.step === 'unrestricted')) {
        return `${EXPLAIN_STEP_TEXTS.unrestricted} The rights of the user groups decide.`;
    }

    const reaching = reachingAssignments(result.assignments);

    if (!reaching.length) {
        return 'No assignment reaches this object.';
    }

    const groups = [...new Set(reaching.map(assignment => groupName(assignment.group_id, groupNames)))];
    const assignments = reaching.length === 1 ? 'One assignment reaches' : `${reaching.length} assignments reach`;
    const groupWord = groups.length === 1 ? 'user group' : 'user groups';

    return `${assignments} this object through the ${groupWord} ${joinWords(groups)}.`;
}


/** Denied operations that share a reason share one sentence. */
function deniedSentences(denied: OperationExplanation[]): string[] {
    const reasons = new Map<string, OperationExplanation[]>();

    denied.forEach(operation => {
        const key = reasonKey(operation);
        reasons.set(key, [...(reasons.get(key) ?? []), operation]);
    });

    return [...reasons.entries()].map(([key, operations]) => deniedSentence(key, operations));
}


function reasonKey(operation: OperationExplanation): string {
    if (operation.step === 'scope') {
        return operation.assignment_ids.length ? 'scope:conditions' : 'scope:none';
    }

    if (operation.step === 'field_class' && operation.refused_fields.length) {
        return `field_class:${operation.refused_fields.join(',')}`;
    }

    return operation.step;
}


function deniedSentence(key: string, operations: OperationExplanation[]): string {
    const gerunds = operations.map(operation => EXPLAIN_OPERATION_VERBS[operation.operation].gerund);

    if (key === 'scope:none') {
        return `No assignment allows ${joinWords(gerunds, 'or')} it.`;
    }

    if (key === 'scope:conditions') {
        return `The conditions of the assignments that would allow ${joinWords(gerunds, 'or')} do not match here.`;
    }

    const lead = `${capitalize(joinWords(gerunds))} ${operations.length === 1 ? 'is' : 'are'} refused.`;

    if (key.startsWith('field_class:')) {
        return `${lead} The user may not write ${joinWords(operations[0].refused_fields)}.`;
    }

    return `${lead} ${EXPLAIN_STEP_TEXTS[operations[0].step] ?? ''}`.trim();
}


function capitalize(text: string): string {
    return text.charAt(0).toUpperCase() + text.slice(1);
}
