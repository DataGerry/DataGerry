import { Group } from 'src/app/management/models/group';
import { TypeAssignment } from 'src/app/settings/access-data-rules/models/type-access.model';
import { TypeGroupAccess } from '../models/type-access-status.model';
import { buildTypeGroups, explainCurrentUser, explainTypeGroup, holdsRight } from './type-access-explain.utils';

describe('type access explain utils', () => {
    const OBJECT_RIGHTS = ['base.framework.object.*'];

    function assignment(publicId: number, groupId: number, operations: TypeAssignment['role']['operations'],
        scope: TypeAssignment['scope'] = '*'): TypeAssignment {
        return {
            public_id: publicId, group_id: groupId, role_id: 30 + publicId, scope, description: '',
            role: {
                public_id: 30 + publicId, name: `Role ${publicId}`, description: '', types: [1],
                operations, write_regular_fields: true, field_classes: []
            }
        };
    }

    function group(overrides: Partial<TypeGroupAccess> = {}): TypeGroupAccess {
        return { group_id: 2, name: 'Operations', rights: OBJECT_RIGHTS, assignments: [], ...overrides };
    }

    const verdicts = (entry: ReturnType<typeof explainTypeGroup>): string[] => entry.detail.rows.map(row => row.verdict);

    describe('holdsRight', () => {
        it('accepts the right itself or a wildcard above it', () => {
            expect(holdsRight(['base.framework.object.view'], 'base.framework.object.view')).toBeTrue();
            expect(holdsRight(['base.framework.*'], 'base.framework.object.view')).toBeTrue();
            expect(holdsRight(['base.*'], 'base.framework.object.view')).toBeTrue();
        });

        it('refuses a sibling or a narrower right', () => {
            expect(holdsRight(['base.framework.object.edit'], 'base.framework.object.view')).toBeFalse();
            expect(holdsRight(['base.framework.object.view.*'], 'base.framework.object.view')).toBeFalse();
        });
    });

    describe('buildTypeGroups', () => {
        it('gives each group its own assignments and right names', () => {
            const groups = [
                { public_id: 2, name: 'ops', label: 'Operations', rights: [{ name: 'base.framework.object.view' }] },
                { public_id: 3, name: 'audit', label: '', rights: ['base.*'] }
            ] as unknown as Group[];

            const result = buildTypeGroups(groups, [assignment(4, 2, ['view']), assignment(5, 9, ['edit'])]);

            expect(result.map(entry => entry.name)).toEqual(['Operations', 'audit']);
            expect(result[0].rights).toEqual(['base.framework.object.view']);
            expect(result[0].assignments.map(entry => entry.public_id)).toEqual([4]);
            expect(result[1].assignments).toEqual([]);
        });
    });

    describe('explainTypeGroup', () => {
        it('allows an action an assignment grants on every object', () => {
            const entry = explainTypeGroup(group({ assignments: [assignment(4, 2, ['view', 'edit'])] }), true);

            expect(verdicts(entry)).toEqual(['Allowed', 'Denied', 'Allowed', 'Denied']);
            expect(entry.detail.rows[0].assignments).toEqual([{ assignment_id: 4, label: 'Role 4' }]);
            expect(entry.detail.rows[1].reason).toBe('No assignment grants Create here.');
            expect(entry.item.allowed).toEqual(['View', 'Edit']);
            expect(entry.detail.summary).toBe('2 of 4 actions allowed');
        });

        it('limits an action granted only on matching objects to some objects', () => {
            const conditional = assignment(4, 2, ['view'], [{ field: 'status', operator: 'eq', value: 'live' }] as never);
            const entry = explainTypeGroup(group({ assignments: [conditional] }), true);

            expect(entry.detail.rows[0].tone).toBe('depends');
            expect(entry.detail.rows[0].verdict).toBe('Some objects');
            expect(entry.item.depends).toEqual(['View']);
            expect(entry.detail.summary).toBe('0 of 4 actions allowed, 1 for some objects');
        });

        it('denies an action whose object right the group lacks, even with an assignment', () => {
            const entry = explainTypeGroup(group({
                rights: ['base.framework.object.view'],
                assignments: [assignment(4, 2, ['view', 'edit'])]
            }), true);

            expect(verdicts(entry)).toEqual(['Allowed', 'Denied', 'Denied', 'Denied']);
            expect(entry.detail.rows[2].reason).toBe('The user group lacks the right for this action.');
        });

        it('allows the Administrator group everything without an assignment', () => {
            const entry = explainTypeGroup(group({ group_id: 1, name: 'Administrator', rights: ['base.*'] }), true);

            expect(verdicts(entry)).toEqual(['Allowed', 'Allowed', 'Allowed', 'Allowed']);
        });

        it('only allows viewing on an inactive Type', () => {
            const entry = explainTypeGroup(group({ group_id: 1, name: 'Administrator', rights: ['base.*'] }), false);

            expect(verdicts(entry)).toEqual(['Allowed', 'Denied', 'Denied', 'Denied']);
        });
    });

    describe('explainCurrentUser', () => {
        it('marks each action the user may take', () => {
            const detail = explainCurrentUser(['view', 'delete']);

            expect(detail.rows.map(row => row.verdict)).toEqual(['Allowed', 'Denied', 'Denied', 'Allowed']);
            expect(detail.summary).toBe('2 of 4 actions allowed');
        });
    });
});
