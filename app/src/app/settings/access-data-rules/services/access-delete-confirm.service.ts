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

import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { AccessDeleteModalComponent } from '../components/access-delete-modal/access-delete-modal.component';
import { AccessDeleteConfig, AccessDeleteConfirmation } from '../models/access-delete.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Injectable({ providedIn: 'root' })
export class AccessDeleteConfirmService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Resolves the typed confirmation and the comment, null on cancel. */
    public confirm(config: AccessDeleteConfig): Promise<AccessDeleteConfirmation | null> {
        const modalRef = this.modalService.open(
            AccessDeleteModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                size: 'lg',
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'access-delete-title'
            })
        );

        (modalRef.componentInstance as AccessDeleteModalComponent).config = config;

        return modalRef.result.then((confirmation: AccessDeleteConfirmation) => confirmation, () => null);
    }
}
