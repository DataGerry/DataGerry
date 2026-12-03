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
import {
    AssignmentExplanation,
    ExplainStep,
    OperationExplanation,
    UserExplanation
} from '../models/access-explain.model';
import { buildExplainPath, buildExplainSummary, buildFieldRows, joinWords } from './access-explain-path.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const GROUPS = new Map([[1, 'IT'], [2, 'Auditors']]);
const ROLES = new Map([[4, 'Read-only Viewer'], [5, 'Editor']]);


function operation(name: AccessOperation, allowed: boolean, step: ExplainStep = 'scope', assignmentIds: number[] = [],
    refusedFields: string[] = []): OperationExplanation {
    return { operation: name, allowed, right: 'r', assignment_ids: assignmentIds, refused_fields: refusedFields, step };
}


function assignment(id: number, groupId: number, roleId: number, grantsHere: AccessOperation[],
    extra: Partial<AssignmentExplanation> = {}): AssignmentExplanation {
    return {
        assignment_id: id, group_id: groupId, role_id: roleId, operations: grantsHere, unconditional: true,
        conditions: [], matched: true, grants_here: grantsHere, ...extra
    };
}


function explanation(operations: OperationExplanation[], assignments: AssignmentExplanation[] = []): UserExplanation {
    return {
        user: { public_id: 7, user_name: 'anna', active: true, group_ids: [1, 2] },
        object: { public_id: 41, type_id: 3, type_active: true },
        operations,
        assignments,
        fields: []
    };
}


describe('access-explain-path utils', () => {

    it('joins words the way a sentence does', () => {
        expect(joinWords([])).toBe('');
        expect(joinWords(['view'])).toBe('view');
        expect(joinWords(['view', 'edit'])).toBe('view and edit');
        expect(joinWords(['a', 'b', 'c'], 'or')).toBe('a, b or c');
    });


    it('says what the user may do, and which assignment reaches the object', () => {
        const summary = buildExplainSummary(explanation(
            [operation('view', true, 'scope', [8]), operation('create', false), operation('delete', false)],
            [assignment(8, 1, 4, ['view'])]
        ), 'Laptop #41', GROUPS);

        expect(summary.tone).toBe('partial');
        expect(summary.headline).toBe('anna may only view Laptop #41.');
        expect(summary.details).toEqual([
            'One assignment reaches this object through the user group IT.',
            'No assignment allows creating or deleting it.'
        ]);
    });


    it('reads every and no operation allowed', () => {
        const all = buildExplainSummary(explanation([operation('view', true), operation('edit', true)]), 'x #1', GROUPS);
        const none = buildExplainSummary(explanation([operation('view', false)]), 'x #1', GROUPS);

        expect(all.tone).toBe('allowed');
        expect(all.headline).toBe('anna may view and edit x #1.');
        expect(none.tone).toBe('denied');
        expect(none.headline).toBe('anna may not do anything with x #1.');
        expect(none.details[0]).toBe('No assignment reaches this object.');
    });


    it('gives one sentence per reason a denied operation has', () => {
        const summary = buildExplainSummary(explanation([
            operation('view', false, 'scope', [3]),
            operation('create', false, 'functional_right'),
            operation('delete', false, 'functional_right'),
            operation('edit', false, 'field_class', [], ['serial', 'price'])
        ]), 'x #1', GROUPS);

        expect(summary.details.slice(1)).toEqual([
            'The conditions of the assignments that would allow viewing do not match here.',
            'Creating and deleting are refused. The user groups lack the right for this action.',
            'Editing is refused. The user may not write serial and price.'
        ]);
    });


    it('names the user groups\' rights when no rule restricts the Type', () => {
        const summary = buildExplainSummary(explanation([operation('view', true, 'unrestricted')]), 'x #1', GROUPS);

        expect(summary.details).toEqual(['No access rule restricts this Type. The rights of the user groups decide.']);
    });


    it('lists the assignments that reach the object first and marks the groups holding them', () => {
        const path = buildExplainPath(explanation([operation('view', true)], [
            assignment(9, 2, 5, [], { unconditional: false, matched: false }),
            assignment(8, 1, 4, ['view'])
        ]), GROUPS, ROLES);

        expect(path.assignments.map(entry => [entry.assignment_id, entry.reaches, entry.appliesTo, entry.grants])).toEqual([
            [8, true, 'Every object', 'View'],
            [9, false, 'Its conditions do not match this object', 'Nothing here']
        ]);
        expect(path.groups).toEqual([
            { group_id: 1, name: 'IT', grants: true },
            { group_id: 2, name: 'Auditors', grants: false }
        ]);
    });


    it('labels fields from the Type and keeps the name of a field it does not list', () => {
        const rows = buildFieldRows([
            { name: 'serial', access: 'read', set_by: [{ rule_id: 1, rule_name: 'Stamp review' }] },
            { name: 'dg_location', access: 'system', set_by: [] }
        ], [{ name: 'serial', label: 'Serial number' }]);

        expect(rows).toEqual([
            { name: 'serial', label: 'Serial number', access: 'Read only', rules: 'Stamp review' },
            { name: 'dg_location', label: null, access: 'Set by the system', rules: '' }
        ]);
    });
});
