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
import { ComponentFixture, TestBed } from '@angular/core/testing';

import { RuleWizardRailStep, RuleWizardStep } from '../../models/rule-wizard.model';
import { RuleWizardRailComponent } from './rule-wizard-rail.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const STEPS: RuleWizardRailStep[] = [
    { step: RuleWizardStep.Group, label: 'Group', summary: 'Data center', state: 'done', reachable: true },
    { step: RuleWizardStep.Access, label: 'Access', summary: '', state: 'current', reachable: true },
    { step: RuleWizardStep.Objects, label: 'Objects', summary: 'Add a condition or pick every object.', state: 'error', reachable: true },
    { step: RuleWizardStep.Fields, label: 'Fields', summary: '', state: 'todo', reachable: false },
    { step: RuleWizardStep.Review, label: 'Review', summary: '', state: 'todo', reachable: false }
];


describe('RuleWizardRailComponent', () => {

    let fixture: ComponentFixture<RuleWizardRailComponent>;
    let element: HTMLElement;

    function stepButtons(): HTMLButtonElement[] {
        return Array.from(element.querySelectorAll<HTMLButtonElement>('.rail__step'));
    }

    beforeEach(() => {
        fixture = TestBed.createComponent(RuleWizardRailComponent);
        fixture.componentRef.setInput('steps', STEPS);
        fixture.detectChanges();
        element = fixture.nativeElement;
    });


    it('lists every step with its answer and marks the current one', () => {
        const buttons = stepButtons();

        expect(buttons.length).toBe(5);
        expect(buttons[0].textContent).toContain('Data center');
        expect(buttons[1].getAttribute('aria-current')).toBe('step');
        expect(buttons[2].classList).toContain('rail__step--error');
    });


    it('disables steps that cannot be reached yet', () => {
        const buttons = stepButtons();

        expect(buttons[3].disabled).toBeTrue();
        expect(buttons[4].disabled).toBeTrue();
        expect(buttons[0].disabled).toBeFalse();
    });


    it('emits a reachable step but not the current one', () => {
        const selected: RuleWizardStep[] = [];
        fixture.componentInstance.stepSelect.subscribe(step => selected.push(step));

        stepButtons()[0].click();
        stepButtons()[1].click();

        expect(selected).toEqual([RuleWizardStep.Group]);
    });


    it('shows the step count for narrow screens', () => {
        expect(element.querySelector('.rail-compact__text')?.textContent).toContain('Step 2 of 5');
    });
});
