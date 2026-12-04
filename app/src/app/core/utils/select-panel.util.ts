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
import { NgSelectConfig } from '@ng-select/ng-select';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The topmost ng-bootstrap dialog, appended to the body or to the element shown fullscreen. */
const OPEN_DIALOG = 'ngb-modal-window:last-of-type';

/** Whether a press landed in an ng-select option list, which renders in an overlay outside its select. */
export function isInsideSelectPanel(target: EventTarget | null): boolean {
    return target instanceof Element && target.closest('.ng-dropdown-panel') !== null;
}

/** Whether a scrolling container has moved an element entirely out of its visible area. */
export function isScrolledOutOfView(element: Element, container: Element): boolean {
    const box = element.getBoundingClientRect();
    const view = container.getBoundingClientRect();

    return box.bottom <= view.top || box.top >= view.bottom || box.right <= view.left || box.left >= view.right;
}

/** ng-select defaults that open a list inside the open dialog, which hides everything else from screen readers. */
export function dialogAwareNgSelectConfig(document: Document): NgSelectConfig {
    const config = new NgSelectConfig();

    // ng-select reads `appendTo` each time a list opens; a select's own `appendTo` still wins.
    Object.defineProperty(config, 'appendTo', {
        get: () => (document.querySelector(OPEN_DIALOG) ? OPEN_DIALOG : undefined)
    });

    return config;
}
