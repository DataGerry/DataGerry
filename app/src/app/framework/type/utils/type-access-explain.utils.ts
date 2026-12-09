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
import { ACCESS_OPERATIONS, ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { ADMIN_GROUP_ID } from 'src/app/core/models/user-group.model';
import { Group } from 'src/app/management/models/group';
import { Right } from 'src/app/management/models/right';
import {
    EXPLAIN_STEP_TEXTS,
    EXPLAIN_VERDICT_LABELS,
    ExplainDetail,
    ExplainOperationRow,
    ExplainTone
} from 'src/app/settings/access-data-rules/models/access-explain.model';
import { ALL_OBJECTS_SCOPE } from 'src/app/settings/access-data-rules/models/assignment.model';
import { TypeAssignment } from 'src/app/settings/access-data-rules/models/type-access.model';
import { initialsOf } from 'src/app/settings/access-data-rules/utils/access-explain.utils';
import { TYPE_OBJECT_RIGHTS, TypeGroupAccess, TypeGroupExplanation } from '../models/type-access-status.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const VERDICTS: Readonly<Record<ExplainTone, string>> = {
    allowed: EXPLAIN_VERDICT_LABELS.allowed,
    denied: EXPLAIN_VERDICT_LABELS.denied,
    depends: 'Some objects'
};

/** Every user group with the assignments it holds on the Type. */
export function buildTypeGroups(groups: Group[], assignments: TypeAssignment[]): TypeGroupAccess[] {
    return groups.map(group => ({
        group_id: group.public_id,
        name: group.label || group.name,
        rights: rightNames(group.rights),
        assignments: assignments.filter(assignment => assignment.group_id === group.public_id)
    }));
}


/** Judged in the order the backend checks: object right, inactive Type, Administrator group, assignments. */
export function explainTypeGroup(group: TypeGroupAccess, typeActive: boolean): TypeGroupExplanation {
    const detail = toDetail(ACCESS_OPERATIONS.map(operation => judgeGroup(group, operation, typeActive)));

    return {
        group,
        detail,
        item: {
            group_id: group.group_id,
            name: group.name,
            initials: initialsOf(group.name),
            allowed: rowLabels(detail.rows, 'allowed'),
            depends: rowLabels(detail.rows, 'depends')
        }
    };
}


export function explainCurrentUser(allowedOperations: readonly AccessOperation[]): ExplainDetail {
    return toDetail(ACCESS_OPERATIONS.map(operation => allowedOperations.includes(operation)
        ? operationRow(operation, 'allowed', 'Your user groups allow it.')
        : operationRow(operation, 'denied', 'Your user groups do not allow it.')));
}


/** True for the right itself or a wildcard above it, such as `base.framework.*`. */
export function holdsRight(rights: readonly string[], right: string): boolean {
    if (rights.includes(right)) {
        return true;
    }

    const parts = right.split('.');

    return parts.slice(0, -1).some((_, index) => rights.includes(`${parts.slice(0, index + 1).join('.')}.*`));
}

/* ------------------------------------------------------------------------------------------------------------------ */

function judgeGroup(group: TypeGroupAccess, operation: AccessOperation, typeActive: boolean): ExplainOperationRow {
    if (!holdsRight(group.rights, TYPE_OBJECT_RIGHTS[operation])) {
        return operationRow(operation, 'denied', 'The user group lacks the right for this action.');
    }

    if (operation !== 'view' && !typeActive) {
        return operationRow(operation, 'denied', EXPLAIN_STEP_TEXTS.type_inactive);
    }

    if (group.group_id === ADMIN_GROUP_ID) {
        return operationRow(operation, 'allowed', EXPLAIN_STEP_TEXTS.administrator);
    }

    const granting = group.assignments.filter(assignment => assignment.role?.operations?.includes(operation));
    const everyObject = granting.filter(assignment => assignment.scope === ALL_OBJECTS_SCOPE);

    if (everyObject.length) {
        return operationRow(operation, 'allowed', 'Granted by', everyObject);
    }

    if (granting.length) {
        return operationRow(operation, 'depends', 'Only for the objects matching', granting);
    }

    return operationRow(operation, 'denied', `No assignment grants ${ACCESS_OPERATION_LABELS[operation]} here.`);
}


function operationRow(operation: AccessOperation, tone: ExplainTone, reason: string,
    assignments: TypeAssignment[] = []): ExplainOperationRow {
    return {
        operation,
        label: ACCESS_OPERATION_LABELS[operation],
        tone,
        verdict: VERDICTS[tone],
        reason,
        assignments: assignments.map(assignment => ({
            assignment_id: assignment.public_id,
            label: assignment.role?.name ?? `Scope role ${assignment.role_id}`
        })),
        refusedFields: []
    };
}


function toDetail(rows: ExplainOperationRow[]): ExplainDetail {
    const allowed = rows.filter(row => row.tone === 'allowed').length;
    const depends = rows.filter(row => row.tone === 'depends').length;
    const dependsText = depends ? `, ${depends} for some objects` : '';

    return { rows, summary: `${allowed} of ${rows.length} actions allowed${dependsText}` };
}


function rowLabels(rows: ExplainOperationRow[], tone: ExplainTone): string[] {
    return rows.filter(row => row.tone === tone).map(row => row.label);
}


/** The group list may carry rights as objects or as names. */
function rightNames(rights: Array<Right | string> | undefined): string[] {
    return (rights ?? [])
        .map(right => typeof right === 'string' ? right : right?.name)
        .filter((name): name is string => !!name);
}
