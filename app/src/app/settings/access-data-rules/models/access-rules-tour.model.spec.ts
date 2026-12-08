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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/

import { ACCESS_DATA_RULES_TABS } from './access-data-rules-tab.model';
import { ACCESS_RULES_TOUR } from './access-rules-tour.model';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('ACCESS_RULES_TOUR', () => {

    const steps = ACCESS_RULES_TOUR.steps;
    const tabPaths = ACCESS_DATA_RULES_TABS.map(tab => tab.path);


    it('opens with an intro and closes with an outro', () => {
        expect(steps[0].kind).toBe('intro');
        expect(steps[steps.length - 1].kind).toBe('outro');
    });


    it('gives every step its own id', () => {
        expect(new Set(steps.map(step => step.id)).size).toBe(steps.length);
    });


    it('puts every spotlight step into a chapter of the tour', () => {
        const chapters = ACCESS_RULES_TOUR.chapters.map(chapter => chapter.title);

        steps.filter(step => step.kind === 'spotlight')
            .forEach(step => expect(chapters).withContext(step.id).toContain(step.chapter));
    });


    it('fills every chapter', () => {
        ACCESS_RULES_TOUR.chapters.forEach(chapter =>
            expect(steps.some(step => step.chapter === chapter.title)).withContext(chapter.title).toBeTrue()
        );
    });


    it('routes and points only to Access & Data Rules pages that exist', () => {
        steps.forEach(step => {
            const routePath = step.route?.split('/').pop();
            const tabTarget = /access-tab-([a-z-]+)/.exec(step.target ?? '')?.[1];

            if (routePath) {
                expect(tabPaths).withContext(step.id).toContain(routePath);
            }

            if (tabTarget) {
                expect(tabPaths).withContext(step.id).toContain(tabTarget);
                expect(step.route?.endsWith('/' + tabTarget)).withContext(step.id).toBeTrue();
            }
        });

        steps.flatMap(step => step.actions ?? [])
            .forEach(action => expect(tabPaths).withContext(action.title).toContain(action.route?.split('/').pop()));
    });


    it('shows every example with at least one field', () => {
        steps.filter(step => step.example)
            .forEach(step => expect(step.example?.rows.length).withContext(step.id).toBeGreaterThan(0));
    });
});
