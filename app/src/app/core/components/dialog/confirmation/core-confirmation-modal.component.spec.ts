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
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from '../../../core.module';
import { CoreConfirmationModalComponent } from './core-confirmation-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('CoreConfirmationModalComponent', () => {

    let fixture: ComponentFixture<CoreConfirmationModalComponent>;
    let element: HTMLElement;

    beforeEach(() => {
        TestBed.configureTestingModule({
            imports: [CoreModule],
            providers: [{ provide: NgbActiveModal, useValue: jasmine.createSpyObj('NgbActiveModal', ['close', 'dismiss']) }]
        });
        fixture = TestBed.createComponent(CoreConfirmationModalComponent);
        fixture.componentInstance.title = 'Confirm';
        fixture.componentInstance.message = 'Continue?';
        element = fixture.nativeElement;
    });


    it('has no Maximize toggle by default', () => {
        fixture.detectChanges();

        expect(element.querySelector('dg-modal-maximize')).toBeNull();
    });


    it('puts the Maximize toggle in the header when maximizable', () => {
        fixture.componentInstance.maximizable = true;
        fixture.detectChanges();

        expect(element.querySelector('.dg-modal__actions dg-modal-maximize')).not.toBeNull();
        expect(element.querySelector('.dg-modal__body dg-modal-maximize')).toBeNull();
    });
});
