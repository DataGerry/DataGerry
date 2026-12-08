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
import { Injectable, inject } from '@angular/core';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';

import { ButtonTone } from 'src/app/core/components/base/button/app-button.types';
import { CoreConfirmationModalComponent } from 'src/app/core/components/dialog/confirmation/core-confirmation-modal.component';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class AccessSafeguardService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Asks in the core confirm dialog; resolves false on cancel or dismiss. */
    public confirm(
        title: string,
        message: string,
        confirmButtonText: string,
        confirmTone: ButtonTone = 'brand'
    ): Promise<boolean> {
        const modalRef = this.modalService.open(
            CoreConfirmationModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'confirmation-title'
            })
        );

        modalRef.componentInstance.title = title;
        modalRef.componentInstance.message = message;
        modalRef.componentInstance.confirmButtonText = confirmButtonText;
        modalRef.componentInstance.confirmTone = confirmTone;
        modalRef.componentInstance.maximizable = true;

        return modalRef.result.then(result => result === 'confirmed', () => false);
    }
}
