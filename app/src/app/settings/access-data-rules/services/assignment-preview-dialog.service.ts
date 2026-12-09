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
import { AssignmentExplainModalComponent } from '../components/assignment-explain-modal/assignment-explain-modal.component';
import { AssignmentSimulationRequest } from '../models/assignment-simulation.model';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Opens the preview of an unsaved assignment from the assignment dialog. */
@Injectable({ providedIn: 'root' })
export class AssignmentPreviewDialogService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public open(
        request: AssignmentSimulationRequest,
        title: string,
        typeLabels: ReadonlyMap<number, string>,
        groupChanged = false
    ): void {
        const modalRef = this.modalService.open(
            AssignmentExplainModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                size: 'lg',
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'assignment-explain-title'
            })
        );
        const instance: AssignmentExplainModalComponent = modalRef.componentInstance;

        instance.request = request;
        instance.title = title;
        instance.subtitle = 'The objects this assignment would give the group, counted within what you may see yourself.';
        instance.typeLabels = typeLabels;
        instance.groupChanged = groupChanged;

        modalRef.result.catch(() => undefined);
    }
}
