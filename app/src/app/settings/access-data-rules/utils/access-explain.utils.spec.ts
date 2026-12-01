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
import { AssignmentExplanation, ExplainStep, ExplainVerdict, OperationExplanation } from '../models/access-explain.model';
import { buildExplainDetail, buildGroupItems, initialsOf } from './access-explain.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const ROLE_NAMES = new Map([[2, 'Full Access']]);

const FULL_ACCESS: AssignmentExplanation = {
    assignment_id: 5,
    group_id: 1,
    role_id: 2,
    operations: ['view', 'edit'],
    unconditional: true,
    conditions: [],
    matched: true,
    grants_here: ['view', 'edit']
};


function operation(name: AccessOperation, allowed: boolean, assignmentIds: number[] = [],
    step: ExplainStep = 'scope', verdict?: ExplainVerdict): OperationExplanation {
    return {
        operation: name,
        allowed,
        right: `base.framework.object.${name}`,
        assignment_ids: assignmentIds,
        refused_fields: [],
        step,
        verdict
    };
}


describe('access-explain.utils', () => {
    it('takes the initials of each name part, or the first two letters of a single word', () => {
        expect(initialsOf('service-desk')).toBe('SD');
        expect(initialsOf('admin')).toBe('AD');
        expect(initialsOf('')).toBe('');
    });

    it('lists the operations a group may take and those that depend on the user', () => {
        const [item] = buildGroupItems([{
            group_id: 1,
            name: 'network-team',
            assignments: [],
            operations: [
                operation('view', true),
                operation('edit', false, [], 'scope', 'depends_on_member'),
                operation('delete', false)
            ]
        }]);

        expect(item.initials).toBe('NT');
        expect(item.allowed).toEqual(['View']);
        expect(item.depends).toEqual(['Edit']);
    });

    it('names the granting assignments by their scope role, falling back to the assignment id', () => {
        const detail = buildExplainDetail([operation('view', true, [5, 9])], [FULL_ACCESS], ROLE_NAMES);

        expect(detail.rows[0].reason).toBe('Granted by');
        expect(detail.rows[0].assignments).toEqual([
            { assignment_id: 5, label: 'Full Access' },
            { assignment_id: 9, label: 'Assignment 9' }
        ]);
    });

    it('explains a denied operation by unmet conditions or by no assignment at all', () => {
        const detail = buildExplainDetail(
            [operation('edit', false, [5]), operation('create', false)], [FULL_ACCESS], ROLE_NAMES);

        expect(detail.rows[0].reason).toBe('Conditions not met in');
        expect(detail.rows[1].reason).toBe('No assignment grants Create here.');
        expect(detail.rows[1].assignments).toEqual([]);
    });

    it('uses the step text and names no assignment when the scope did not decide', () => {
        const [row] = buildExplainDetail([operation('delete', false, [5], 'functional_right')], [FULL_ACCESS], ROLE_NAMES).rows;

        expect(row.reason).toBe('The user groups lack the right for this action.');
        expect(row.assignments).toEqual([]);
        expect(row.verdict).toBe('Denied');
    });

    it('sums up allowed operations and those decided per user', () => {
        const detail = buildExplainDetail([
            operation('view', true, [5]),
            operation('edit', false, [5], 'scope', 'depends_on_member'),
            operation('delete', false)
        ], [FULL_ACCESS], ROLE_NAMES);

        expect(detail.summary).toBe('1 of 3 actions allowed, 1 decided per user');
        expect(detail.rows[1].reason).toBe('Decided per user by');
    });
});
