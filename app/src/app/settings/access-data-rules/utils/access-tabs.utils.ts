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

/** Scrolls a sideways-scrolling tab bar so its current tab is fully shown; the page itself does not move. */
export function revealCurrentTab(tabBar: HTMLElement): void {
    const tab = tabBar.querySelector<HTMLElement>('[aria-current="page"]');

    if (!tab) {
        return;
    }

    const barRect = tabBar.getBoundingClientRect();
    const tabRect = tab.getBoundingClientRect();

    if (tabRect.left < barRect.left) {
        tabBar.scrollLeft -= barRect.left - tabRect.left;
    } else if (tabRect.right > barRect.right) {
        tabBar.scrollLeft += tabRect.right - barRect.right;
    }
}
