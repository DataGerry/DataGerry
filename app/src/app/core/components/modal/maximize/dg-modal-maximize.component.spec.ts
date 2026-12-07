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

import { CoreModule } from '../../../core.module';
import { DgModalMaximizeComponent } from './dg-modal-maximize.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('DgModalMaximizeComponent', () => {

    let fixture: ComponentFixture<DgModalMaximizeComponent>;
    let host: HTMLElement;

    function button(): HTMLButtonElement {
        return host.querySelector<HTMLButtonElement>('button');
    }

    beforeEach(() => {
        TestBed.configureTestingModule({ imports: [CoreModule] });
        fixture = TestBed.createComponent(DgModalMaximizeComponent);
        fixture.detectChanges();
        host = fixture.nativeElement;
    });


    it('starts restored with a Maximize button', () => {
        expect(host.classList).toContain('dg-modal-maximize');
        expect(host.classList).not.toContain('dg-modal-maximize--on');
        expect(button().getAttribute('aria-label')).toBe('Maximize');
        expect(button().querySelector('i').className).toContain('fa-expand');
    });


    it('maximizes on click and restores on the next click', () => {
        button().click();
        fixture.detectChanges();

        expect(host.classList).toContain('dg-modal-maximize--on');
        expect(button().getAttribute('aria-label')).toBe('Restore');
        expect(button().querySelector('i').className).toContain('fa-compress');

        button().click();
        fixture.detectChanges();

        expect(host.classList).not.toContain('dg-modal-maximize--on');
        expect(button().getAttribute('aria-label')).toBe('Maximize');
    });
});
