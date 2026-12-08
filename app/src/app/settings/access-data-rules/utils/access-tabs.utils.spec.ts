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

import { revealCurrentTab } from './access-tabs.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('revealCurrentTab', () => {

    let tabBar: HTMLElement;

    function addTabs(currentIndex: number): void {
        for (let index = 0; index < 5; index++) {
            const tab = document.createElement('a');
            tab.style.cssText = 'display: block; width: 150px; height: 20px; flex: 0 0 auto;';

            if (index === currentIndex) {
                tab.setAttribute('aria-current', 'page');
            }

            tabBar.appendChild(tab);
        }
    }

    beforeEach(() => {
        tabBar = document.createElement('nav');
        tabBar.style.cssText = 'display: flex; width: 300px; overflow-x: auto;';
        document.body.appendChild(tabBar);
    });

    afterEach(() => tabBar.remove());


    it('scrolls right to a tab past the end', () => {
        addTabs(3);
        revealCurrentTab(tabBar);

        expect(tabBar.scrollLeft).toBe(300);
    });


    it('scrolls left to a tab before the start', () => {
        addTabs(0);
        tabBar.scrollLeft = 400;
        revealCurrentTab(tabBar);

        expect(tabBar.scrollLeft).toBe(0);
    });


    it('leaves a visible tab alone', () => {
        addTabs(1);
        revealCurrentTab(tabBar);

        expect(tabBar.scrollLeft).toBe(0);
    });


    it('does nothing without a current tab', () => {
        addTabs(-1);
        tabBar.scrollLeft = 120;
        revealCurrentTab(tabBar);

        expect(tabBar.scrollLeft).toBe(120);
    });
});
