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
import { ALL_OBJECTS_SCOPE } from '../models/assignment.model';
import { FieldClass } from '../models/field-class.model';
import { RuleWizardValue } from '../models/rule-wizard.model';
import { ALL_TYPES } from '../models/scope-role.model';
import {
    buildRuleRequest,
    createRuleWizardForm,
    describeAccess,
    describeFields,
    describeMembers,
    ruleCheckKey
} from './rule-wizard-form.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const LABELS = new Map([[3, 'Server'], [4, 'Rack']]);

function value(overrides: Partial<RuleWizardValue> = {}): RuleWizardValue {
    return { ...createRuleWizardForm().getRawValue(), ...overrides };
}


describe('rule wizard form utils', () => {
    it('describes the access once operations and Types are chosen', () => {
        expect(describeAccess(value({ operations: ['view'] }), LABELS)).toBe('');
        expect(describeAccess(value({ operations: ['view', 'edit'], types: [3, 4] }), LABELS)).toBe('View, Edit on Server, Rack');
        expect(describeAccess(value({ operations: ['view'], allTypes: true }), LABELS)).toBe('View on every Type');
    });

    it('describes the writable fields', () => {
        const classes = [{ name: 'prices', label: 'Prices' }] as FieldClass[];

        expect(describeFields(true, ['prices'], classes)).toBe('All regular fields, Prices');
        expect(describeFields(false, [], classes)).toBe('No fields; the group may only read them');
    });

    it('describes the member count, and nothing while it is unknown', () => {
        expect(describeMembers(null)).toBe('');
        expect(describeMembers(0)).toContain('No members yet');
        expect(describeMembers(1)).toBe('1 member gets these rights.');
        expect(describeMembers(12)).toBe('12 members get these rights.');
    });

    it('builds the request only with a group and a scope', () => {
        expect(buildRuleRequest(value(), ALL_OBJECTS_SCOPE)).toBeNull();
        expect(buildRuleRequest(value({ group_id: 2 }), null)).toBeNull();

        const request = buildRuleRequest(
            value({ group_id: 2, role_name: ' Ops ', allTypes: true, operations: ['view'], comment: ' why ' }),
            ALL_OBJECTS_SCOPE
        );

        expect(request?.role.name).toBe('Ops');
        expect(request?.role.types).toBe(ALL_TYPES);
        expect(request?.comment).toBe('why');
    });

    it('keeps the description and comment out of the check key', () => {
        const base = value({ group_id: 2, role_name: 'Ops', operations: ['view'], allTypes: true });
        const first = buildRuleRequest(base, ALL_OBJECTS_SCOPE);
        const second = buildRuleRequest({ ...base, description: 'other', comment: 'note' }, ALL_OBJECTS_SCOPE);

        expect(ruleCheckKey(first!)).toBe(ruleCheckKey(second!));
    });
});
