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
import { SCOPE_ROLE_NAME_MAX_LENGTH } from '../models/scope-role.model';
import { RULE_WIZARD_STEP_ORDER, RuleWizardStep } from '../models/rule-wizard.model';
import { buildRailSteps, initialsOf, matchesGroupSearch, suggestRoleName, toGroupOption } from './rule-wizard.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('toGroupOption', () => {
    it('shows the technical name only when it differs from the label', () => {
        expect(toGroupOption({ public_id: 1, label: 'Data center', name: 'datacenter' }))
            .toEqual({ public_id: 1, label: 'Data center', initials: 'DC', detail: 'datacenter', members: null });
        expect(toGroupOption({ public_id: 2, label: 'test', name: 'test' }).detail).toBe('');
    });
});

describe('buildRailSteps', () => {
    it('marks the current, finished and flagged steps and what is reachable', () => {
        const steps = buildRailSteps(RULE_WIZARD_STEP_ORDER, {
            current: RuleWizardStep.Access,
            furthest: RuleWizardStep.Access,
            attempted: new Set([RuleWizardStep.Group]),
            isValid: step => step !== RuleWizardStep.Group,
            summary: step => (step === RuleWizardStep.Details ? 'Ops role' : ''),
            problem: () => 'Select a user group.'
        });

        expect(steps.map(item => item.state)).toEqual(['done', 'error', 'current', 'todo', 'todo', 'todo']);
        expect(steps[0].summary).toBe('Ops role');
        expect(steps[1].summary).toBe('Select a user group.');
        expect(steps[3].reachable).toBeFalse();
        expect(steps[5].summary).toBe('');
    });
});

describe('matchesGroupSearch', () => {
    const group = { public_id: 4, label: 'User', initials: 'U', detail: 'teste', members: 2 };

    it('matches the label or the technical name, ignoring case', () => {
        expect(matchesGroupSearch('us', group)).toBeTrue();
        expect(matchesGroupSearch('TEST', group)).toBeTrue();
        expect(matchesGroupSearch('admin', group)).toBeFalse();
        expect(matchesGroupSearch(' ', group)).toBeTrue();
    });
});


describe('initialsOf', () => {
    it('takes the first letters of up to two words', () => {
        expect(initialsOf('Data center Fulda')).toBe('DC');
        expect(initialsOf('admin')).toBe('A');
        expect(initialsOf('network_team')).toBe('NT');
        expect(initialsOf('  ')).toBe('');
    });
});



describe('suggestRoleName', () => {
    it('names the group, the Types and the operations', () => {
        expect(suggestRoleName('Data center', ['Server', 'Rack'], ['View', 'Edit'])).toBe('Data center - Server, Rack view/edit');
    });

    it('counts the Types once there are more than two', () => {
        expect(suggestRoleName('Finance', ['Contract', 'License', 'Server'], ['Edit'])).toBe('Finance - 3 Types edit');
    });

    it('says all Types when the rule covers every Type', () => {
        expect(suggestRoleName('Helpdesk', 'all', ['View'])).toBe('Helpdesk - all Types view');
    });

    it('stays empty without a group', () => {
        expect(suggestRoleName('  ', ['Server'], ['View'])).toBe('');
    });

    it('falls back to the group alone when nothing else is chosen', () => {
        expect(suggestRoleName('Auditors', [], [])).toBe('Auditors');
    });

    it('keeps within the name length limit', () => {
        const name = suggestRoleName('G'.repeat(SCOPE_ROLE_NAME_MAX_LENGTH), ['Server'], ['View']);

        expect(name.length).toBe(SCOPE_ROLE_NAME_MAX_LENGTH);
    });
});
