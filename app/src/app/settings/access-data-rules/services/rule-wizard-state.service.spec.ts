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
import { TestBed } from '@angular/core/testing';

import { RuleWizardStep } from '../models/rule-wizard.model';
import { RuleWizardStateService } from './rule-wizard-state.service';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('RuleWizardStateService', () => {

    let state: RuleWizardStateService;

    beforeEach(() => {
        TestBed.configureTestingModule({ providers: [RuleWizardStateService] });
        state = TestBed.inject(RuleWizardStateService);
        state.init(
            {
                groups: [{ public_id: 2, label: 'Data center', name: 'datacenter' }],
                scopeRoles: [],
                typeOptions: [{ public_id: 3, label: 'Server' }]
            },
            { canSave: true, canCreateRole: true }
        );
    });


    it('suggests a role name from the answers until the user types one', () => {
        const { group_id, types, operations, role_name } = state.form.controls;

        group_id.setValue(2);
        types.setValue([3]);
        operations.setValue(['view']);
        expect(role_name.value).toBe('Data center - Server view');

        role_name.setValue('My role');
        role_name.markAsDirty();
        operations.setValue(['view', 'edit']);
        expect(role_name.value).toBe('My role');
    });

    it('allows an empty name on the first step and fills it in for the review', () => {
        state.form.controls.group_id.setValue(2);
        state.form.controls.allTypes.setValue(true);
        state.form.controls.role_name.setValue('');
        state.form.controls.role_name.markAsDirty();

        expect(state.isStepValid(RuleWizardStep.Details)).toBeTrue();

        state.goTo(RuleWizardStep.Review);

        expect(state.form.controls.role_name.value).toBe('Data center - all Types');
        expect(state.stepIndex()).toBe(RuleWizardStep.Review);
    });

    it('keeps later steps unreachable until the earlier ones are valid', () => {
        const access = state.railSteps().find(item => item.step === RuleWizardStep.Access);

        expect(access?.reachable).toBeFalse();

        state.form.controls.group_id.setValue(2);

        expect(state.railSteps().find(item => item.step === RuleWizardStep.Access)?.reachable).toBeTrue();
    });

    it('flags a step left incomplete with its problem', () => {
        state.markStepTouched(RuleWizardStep.Group);
        state.goTo(RuleWizardStep.Details);

        const group = state.railSteps().find(item => item.step === RuleWizardStep.Group);

        expect(group?.state).toBe('error');
        expect(group?.summary).toBe('Select a user group.');
        expect(state.firstInvalidStep()).toBe(RuleWizardStep.Group);
    });

    it('keeps the operations in their fixed order', () => {
        state.setOperation('edit', true);
        state.setOperation('view', true);

        expect(state.form.controls.operations.value).toEqual(['view', 'edit']);
        expect(state.operationsText()).toBe('View, Edit');
    });

    it('asks for conditions when only matching objects are chosen', () => {
        state.setAllObjects(false);

        expect(state.isStepValid(RuleWizardStep.Objects)).toBeFalse();

        state.markStepTouched(RuleWizardStep.Objects);

        expect(state.scopeError()).toBe('Add a condition or pick every object.');

        state.setAllObjects(true);

        expect(state.scopeError()).toBe('');
    });
});
