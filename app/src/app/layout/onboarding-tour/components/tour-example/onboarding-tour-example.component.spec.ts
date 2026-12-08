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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

import { TestBed } from '@angular/core/testing';

import { TourExample } from '../../models/onboarding-tour.model';
import { OnboardingTourExampleComponent } from './onboarding-tour-example.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('OnboardingTourExampleComponent', () => {

    const example: TourExample = {
        title: 'Scope Roles › New scope role',
        icon: 'fas fa-id-badge',
        rows: [
            { label: 'Name', value: 'Server editor' },
            { label: 'Types', hint: 'Which things', value: 'Server', tone: 'highlight' },
            { label: 'View', value: 'Not allowed', icon: 'fas fa-xmark', tone: 'denied' }
        ]
    };

    function render(): HTMLElement {
        const fixture = TestBed.createComponent(OnboardingTourExampleComponent);
        fixture.componentRef.setInput('example', example);
        fixture.detectChanges();

        return fixture.nativeElement;
    }


    it('names the figure after the dialog it shows', () => {
        const figure = render().querySelector('figure');

        expect(figure?.getAttribute('aria-label')).toBe('Example: Scope Roles › New scope role');
        expect(figure?.querySelector('figcaption')?.getAttribute('aria-hidden')).toBe('true');
    });


    it('lists each field with its hint and value', () => {
        const element = render();
        const terms = Array.from(element.querySelectorAll('dt')).map(term => [
            term.querySelector('.example__label')?.textContent?.trim(),
            term.querySelector('.example__hint')?.textContent?.trim()
        ]);
        const values = Array.from(element.querySelectorAll('dd')).map(value => value.textContent?.trim());

        expect(terms).toEqual([['Name', undefined], ['Types', 'Which things'], ['View', undefined]]);
        expect(values).toEqual(['Server editor', 'Server', 'Not allowed']);
    });


    it('keeps the base style beside the tone', () => {
        const values = render().querySelectorAll('dd');

        expect(values[0].className).toBe('example__value');
        expect(values[1].classList).toContain('example__value--highlight');
        expect(values[2].classList).toContain('example__value');
        expect(values[2].classList).toContain('example__value--denied');
        expect(values[2].querySelector('i')?.getAttribute('aria-hidden')).toBe('true');
    });
});
