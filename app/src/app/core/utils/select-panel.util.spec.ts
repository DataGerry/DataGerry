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

import { dialogAwareNgSelectConfig, isInsideSelectPanel, isScrolledOutOfView } from './select-panel.util';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('isInsideSelectPanel', () => {
    let panel: HTMLElement;
    let option: HTMLElement;

    beforeEach(() => {
        panel = document.createElement('div');
        panel.className = 'ng-dropdown-panel';
        option = document.createElement('span');
        panel.appendChild(option);
        document.body.appendChild(panel);
    });

    afterEach(() => panel.remove());


    it('treats a press on an option as inside the list', () => {
        expect(isInsideSelectPanel(option)).toBeTrue();
    });


    it('treats a press anywhere else as outside', () => {
        expect(isInsideSelectPanel(document.body)).toBeFalse();
    });


    it('treats a missing target as outside', () => {
        expect(isInsideSelectPanel(null)).toBeFalse();
    });
});


describe('dialogAwareNgSelectConfig', () => {
    const openDialogs: HTMLElement[] = [];

    function openDialog(container: HTMLElement = document.body): HTMLElement {
        const dialog = document.createElement('ngb-modal-window');
        container.appendChild(dialog);
        openDialogs.push(dialog);
        return dialog;
    }

    afterEach(() => openDialogs.splice(0).forEach((dialog) => dialog.remove()));


    it('leaves the list in the page overlay when no dialog is open', () => {
        expect(dialogAwareNgSelectConfig(document).appendTo).toBeUndefined();
    });


    it('opens the list inside the topmost open dialog', () => {
        const config = dialogAwareNgSelectConfig(document);
        openDialog();
        const topDialog = openDialog();

        expect(document.querySelector(config.appendTo)).toBe(topDialog);
    });


    it('opens the list inside a dialog hosted by a fullscreen view', () => {
        const config = dialogAwareNgSelectConfig(document);
        const fullscreenView = document.createElement('div');
        document.body.appendChild(fullscreenView);
        const dialog = openDialog(fullscreenView);

        expect(document.querySelector(config.appendTo)).toBe(dialog);
        fullscreenView.remove();
    });


    it('keeps the other ng-select defaults', () => {
        expect(dialogAwareNgSelectConfig(document).notFoundText).toBe(new NgSelectConfig().notFoundText);
    });
});


describe('isScrolledOutOfView', () => {
    let container: HTMLElement;
    let element: HTMLElement;

    function placeElement(top: number, left = 0): void {
        element.style.top = `${ top }px`;
        element.style.left = `${ left }px`;
    }

    beforeEach(() => {
        container = document.createElement('div');
        container.style.cssText = 'position: fixed; top: 100px; left: 0; width: 200px; height: 100px';
        element = document.createElement('div');
        element.style.cssText = 'position: fixed; width: 50px; height: 20px';
        document.body.append(container, element);
    });

    afterEach(() => {
        container.remove();
        element.remove();
    });


    it('keeps a partly visible element in view', () => {
        placeElement(90);

        expect(isScrolledOutOfView(element, container)).toBeFalse();
    });


    it('treats an element above the visible area as out of view', () => {
        placeElement(80);

        expect(isScrolledOutOfView(element, container)).toBeTrue();
    });


    it('treats an element below the visible area as out of view', () => {
        placeElement(200);

        expect(isScrolledOutOfView(element, container)).toBeTrue();
    });


    it('treats an element beside the visible area as out of view', () => {
        placeElement(120, 200);

        expect(isScrolledOutOfView(element, container)).toBeTrue();
    });
});
