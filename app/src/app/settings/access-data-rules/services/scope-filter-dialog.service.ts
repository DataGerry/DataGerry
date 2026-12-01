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
import { ScopeFilterModalComponent } from '../components/scope-filter-modal/scope-filter-modal.component';
import {
    ScopeFilterPickerModalComponent
} from '../components/scope-filter-picker-modal/scope-filter-picker-modal.component';
import { ScopeCondition } from '../models/scope-condition.model';
import { ScopeFilter, ScopeFilterDialogContext } from '../models/scope-filter.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const MODAL_OPTIONS = { windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

/** Opens the scope filter dialogs of the assignment dialog. */
@Injectable({ providedIn: 'root' })
export class ScopeFilterDialogService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** Resolves the filter to load, null on cancel. */
    public pick(context: ScopeFilterDialogContext): Promise<ScopeFilter | null> {
        const modalRef = this.modalService.open(
            ScopeFilterPickerModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                ...MODAL_OPTIONS,
                size: 'xl',
                ariaLabelledBy: 'scope-filter-picker-title'
            })
        );

        (modalRef.componentInstance as ScopeFilterPickerModalComponent).context = context;

        return modalRef.result.then((scopeFilter: ScopeFilter) => scopeFilter, () => null);
    }


    /** Resolves the created filter, null on cancel. */
    public saveAs(scope: ScopeCondition[], fieldLabels: ReadonlyMap<string, string>): Promise<ScopeFilter | null> {
        const modalRef = this.modalService.open(
            ScopeFilterModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                ...MODAL_OPTIONS,
                size: 'lg',
                ariaLabelledBy: 'scope-filter-modal-title'
            })
        );
        const instance: ScopeFilterModalComponent = modalRef.componentInstance;

        instance.scope = scope;
        instance.fieldLabels = fieldLabels;

        return modalRef.result.then((scopeFilter: ScopeFilter) => scopeFilter, () => null);
    }
}
