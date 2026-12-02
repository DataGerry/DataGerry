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
import {
    AssignmentExplanation,
    EXPLAIN_STEP_TEXTS,
    EXPLAIN_VERDICT_LABELS,
    ExplainAssignmentRef,
    ExplainDetail,
    ExplainGroupItem,
    ExplainOperationRow,
    ExplainTone,
    GroupExplanation,
    OperationExplanation
} from '../models/access-explain.model';
/* ------------------------------------------------------------------------------------------------------------------ */

export function initialsOf(name: string): string {
    const parts = name.split(/[\s._-]+/).filter(Boolean);
    const initials = parts.length > 1 ? parts[0][0] + parts[1][0] : (parts[0] ?? '').slice(0, 2);

    return initials.toUpperCase();
}


export function buildGroupItems(groups: GroupExplanation[]): ExplainGroupItem[] {
    return groups.map(group => ({
        group_id: group.group_id,
        name: group.name,
        initials: initialsOf(group.name),
        allowed: operationLabels(group.operations, 'allowed'),
        depends: operationLabels(group.operations, 'depends')
    }));
}


/** Role names label the assignments an operation names; unknown ones fall back to their ids. */
export function buildExplainDetail(operations: OperationExplanation[], assignments: AssignmentExplanation[],
    roleNames: ReadonlyMap<number, string>): ExplainDetail {
    const rows = operations.map(operation => buildOperationRow(operation, assignments, roleNames));
    const allowed = rows.filter(row => row.tone === 'allowed').length;
    const depends = rows.filter(row => row.tone === 'depends').length;
    const dependsText = depends ? `, ${depends} decided per user` : '';

    return { rows, summary: `${allowed} of ${rows.length} actions allowed${dependsText}` };
}


export function operationTone(operation: OperationExplanation): ExplainTone {
    if (operation.verdict === 'depends_on_member') {
        return 'depends';
    }

    return operation.allowed ? 'allowed' : 'denied';
}

/* ------------------------------------------------------------------------------------------------------------------ */

function operationLabels(operations: OperationExplanation[], tone: ExplainTone): string[] {
    return operations
        .filter(operation => operationTone(operation) === tone)
        .map(operation => ACCESS_OPERATION_LABELS[operation.operation]);
}


function buildOperationRow(operation: OperationExplanation, assignments: AssignmentExplanation[],
    roleNames: ReadonlyMap<number, string>): ExplainOperationRow {
    const tone = operationTone(operation);
    const label = ACCESS_OPERATION_LABELS[operation.operation];
    const verdict = operation.verdict ?? (operation.allowed ? 'allowed' : 'denied');
    const refs = operation.step === 'scope'
        ? operation.assignment_ids.map(id => assignmentRef(id, assignments, roleNames))
        : [];

    return {
        operation: operation.operation,
        label,
        tone,
        verdict: EXPLAIN_VERDICT_LABELS[verdict],
        reason: operationReason(operation, tone, label, refs.length > 0),
        assignments: refs,
        refusedFields: operation.refused_fields
    };
}


/** On a scope decision the ids are the assignments granting the operation on the Type, matched or not. */
function operationReason(operation: OperationExplanation, tone: ExplainTone, label: string, hasRefs: boolean): string {
    if (operation.step !== 'scope') {
        return EXPLAIN_STEP_TEXTS[operation.step] ?? '';
    }

    if (!hasRefs) {
        return tone === 'denied' ? `No assignment grants ${label} here.` : EXPLAIN_STEP_TEXTS.scope;
    }

    switch (tone) {
        case 'allowed':
            return 'Granted by';
        case 'depends':
            return 'Decided per user by';
        default:
            return 'Conditions not met in';
    }
}


function assignmentRef(assignmentId: number, assignments: AssignmentExplanation[],
    roleNames: ReadonlyMap<number, string>): ExplainAssignmentRef {
    const assignment = assignments.find(entry => entry.assignment_id === assignmentId);
    const label = assignment
        ? roleNames.get(assignment.role_id) ?? `Scope role ${assignment.role_id}`
        : `Assignment ${assignmentId}`;

    return { assignment_id: assignmentId, label };
}
