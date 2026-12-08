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

import { OnboardingTourFlowComponent } from './onboarding-tour-flow.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('OnboardingTourFlowComponent', () => {

    function render(): HTMLElement {
        const fixture = TestBed.createComponent(OnboardingTourFlowComponent);
        fixture.componentRef.setInput('label', 'How a team gets access');
        fixture.componentRef.setInput('nodes', [
            { icon: 'fas fa-users', caption: 'Team', label: 'Service desk' },
            { icon: 'fas fa-id-badge', caption: 'Job', label: 'View and edit servers' },
            { icon: 'fas fa-server', caption: 'Where', label: 'Servers in Berlin' }
        ]);
        fixture.detectChanges();

        return fixture.nativeElement;
    }


    it('reads as a labelled list in order', () => {
        const list = render().querySelector('ol');
        const items = Array.from(list?.querySelectorAll('li') ?? []).map(item => [
            item.querySelector('.flow__caption')?.textContent?.trim(),
            item.querySelector('.flow__label')?.textContent?.trim()
        ]);

        expect(list?.getAttribute('aria-label')).toBe('How a team gets access');
        expect(items).toEqual([
            ['Team', 'Service desk'],
            ['Job', 'View and edit servers'],
            ['Where', 'Servers in Berlin']
        ]);
    });


    it('draws an arrow before every box but the first', () => {
        const items = render().querySelectorAll('li');

        expect(items[0].querySelector('.flow__arrow')).toBeNull();
        expect(items[1].querySelector('.flow__arrow')?.getAttribute('aria-hidden')).toBe('true');
        expect(items[2].querySelector('.flow__arrow')).not.toBeNull();
    });
});
