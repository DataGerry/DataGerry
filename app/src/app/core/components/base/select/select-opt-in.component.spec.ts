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
import { NO_ERRORS_SCHEMA } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';

import { SelectComponent } from './select.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('SelectComponent opt-in extras', () => {

    let component: SelectComponent;

    beforeEach(async () => {
        await TestBed.configureTestingModule({
            declarations: [SelectComponent],
            imports: [FormsModule],
            schemas: [NO_ERRORS_SCHEMA]
        }).compileComponents();

        component = TestBed.createComponent(SelectComponent).componentInstance;
    });


    it('are off by default, so existing selects stay unchanged', () => {
        expect(component.optionTemplate).toBeNull();
        expect(component.searchFn).toBeNull();
        expect(component.closeOnScroll).toBeFalse();
    });


    it('adds no scroll listener unless closeOnScroll is set', () => {
        const addSpy = spyOn(document, 'addEventListener').and.callThrough();

        component.ngOnInit();

        expect(addSpy).not.toHaveBeenCalledWith('scroll', jasmine.any(Function), jasmine.anything());
    });


    it('listens for scrolling with closeOnScroll and stops when destroyed', () => {
        const addSpy = spyOn(document, 'addEventListener').and.callThrough();
        const removeSpy = spyOn(document, 'removeEventListener').and.callThrough();
        component.closeOnScroll = true;

        component.ngOnInit();
        component.ngOnDestroy();

        const listener = addSpy.calls.mostRecent().args[1];
        expect(addSpy).toHaveBeenCalledWith('scroll', listener, jasmine.objectContaining({ capture: true }));
        expect(removeSpy).toHaveBeenCalledWith('scroll', listener, jasmine.objectContaining({ capture: true }));
    });
});
