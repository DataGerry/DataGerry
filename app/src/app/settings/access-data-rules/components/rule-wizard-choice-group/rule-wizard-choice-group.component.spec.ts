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
import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';

import { RULE_WIZARD_OBJECT_CHOICES } from '../../models/rule-wizard.model';
import { RuleWizardChoiceGroupComponent } from './rule-wizard-choice-group.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('RuleWizardChoiceGroupComponent', () => {

    let fixture: ComponentFixture<RuleWizardChoiceGroupComponent>;
    let element: HTMLElement;

    function radios(): HTMLInputElement[] {
        return Array.from(element.querySelectorAll<HTMLInputElement>('input[type="radio"]'));
    }

    beforeEach(fakeAsync(() => {
        fixture = TestBed.createComponent(RuleWizardChoiceGroupComponent);
        fixture.componentRef.setInput('name', 'objects');
        fixture.componentRef.setInput('ariaLabel', 'Objects');
        fixture.componentRef.setInput('choices', RULE_WIZARD_OBJECT_CHOICES);
        fixture.componentRef.setInput('value', true);
        fixture.detectChanges();
        tick();
        fixture.detectChanges();
        element = fixture.nativeElement;
    }));


    it('shows one card per choice with its hint and marks the chosen one', () => {
        const cards = element.querySelectorAll('.choice');

        expect(cards.length).toBe(2);
        expect(cards[0].classList).toContain('choice--selected');
        expect(cards[1].textContent).toContain('Objects must match every condition you add.');
        expect(radios()[0].checked).toBeTrue();
    });


    it('emits the picked value but not the current one again', () => {
        const emitted: boolean[] = [];
        fixture.componentInstance.valueChange.subscribe(value => emitted.push(value));

        radios()[1].click();
        radios()[0].click();

        expect(emitted).toEqual([false]);
    });
});
