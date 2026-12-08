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
import { ALL_OBJECTS_SCOPE, AssignmentScope } from '../models/assignment.model';
import {
    SCOPE_NOW_TOKEN,
    SCOPE_OBJECT_KEY_LABELS,
    SCOPE_OPERATOR_LABELS,
    ScopeCondition,
    ScopeConditionValue,
    USER_TOKEN_LABELS
} from '../models/scope-condition.model';
import { isMeToken, isRecord } from './scope-value.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** A plain-text summary of a scope for lists and confirmations. */
export function describeScope(scope: AssignmentScope, fieldLabels: ReadonlyMap<string, string> = new Map()): string {
    if (scope === ALL_OBJECTS_SCOPE) {
        return 'Every object';
    }

    return scope.map(condition => describeCondition(condition, fieldLabels)).join('; ');
}

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

function describeCondition(condition: ScopeCondition, fieldLabels: ReadonlyMap<string, string>): string {
    if ('within' in condition) {
        return `within location #${condition.within}`;
    }

    if ('in_network' in condition) {
        return `in network ${condition.in_network}`;
    }

    if ('related_to' in condition) {
        return condition.relation
            ? `related to object #${condition.related_to} by relation #${condition.relation}`
            : `related to object #${condition.related_to}`;
    }

    const label = fieldLabels.get(condition.field) ?? SCOPE_OBJECT_KEY_LABELS[condition.field] ?? condition.field;
    const operator = SCOPE_OPERATOR_LABELS[condition.op] ?? condition.op;

    return condition.value === undefined
        ? `${label} ${operator}`
        : `${label} ${operator} ${describeValue(condition.value)}`;
}


function describeValue(value: ScopeConditionValue): string {
    if (Array.isArray(value)) {
        return value.map(item => describeValue(item)).join(', ');
    }

    if (isMeToken(value)) {
        return 'me';
    }

    if (isRecord(value)) {
        if (typeof value['user'] === 'string') {
            return USER_TOKEN_LABELS[value['user']]?.toLowerCase() ?? value['user'];
        }

        return `${Object.values(value)[0]} days ago`;
    }

    return value === SCOPE_NOW_TOKEN ? 'now' : String(value);
}
