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
import { ChangeDetectionStrategy, Component, OnDestroy, computed, inject, input } from '@angular/core';
import { NgbModal, NgbModalRef } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import { ACCESS_OPERATIONS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ACCESS_VIEW_RIGHT, GROUP_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';
import { TypeAccessSummary } from '../../models/type-access-status.model';
import { TypeAccessExplainModalComponent } from '../type-access-explain-modal/type-access-explain-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-type-access-status',
    imports: [CoreModule],
    templateUrl: './type-access-status.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class TypeAccessStatusComponent implements OnDestroy {
    private readonly ngbModal = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly permissionService = inject(PermissionService);

    /** What the current user may do with the objects of the Type. */
    public readonly allowedOperations = input.required<AccessOperation[]>();
    public readonly typeId = input.required<number>();
    public readonly typeLabel = input('');
    public readonly typeActive = input(true);

    public readonly summary = computed(() => this.summarize(new Set(this.allowedOperations())));

    /** Frontend visibility only; the routes check the rights themselves. */
    private readonly canViewAccess = this.permissionService.canAccess([ACCESS_VIEW_RIGHT]);
    private readonly canExplainGroups = this.permissionService.canAccess([ACCESS_VIEW_RIGHT, GROUP_VIEW_RIGHT]);

    private modalRef?: NgbModalRef;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnDestroy(): void {
        this.modalRef?.close();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onOpenExplanation(): void {
        this.modalRef = this.ngbModal.open(
            TypeAccessExplainModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                size: 'xl',
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'type-access-explain-title'
            })
        );
        (this.modalRef.componentInstance as TypeAccessExplainModalComponent).options = {
            typeId: this.typeId(),
            typeLabel: this.typeLabel(),
            typeActive: this.typeActive(),
            allowedOperations: this.allowedOperations(),
            showGroups: this.canExplainGroups,
            canManageAssignments: this.canViewAccess
        };
        this.modalRef.result.catch(() => undefined);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private summarize(allowed: Set<AccessOperation>): TypeAccessSummary {
        if (ACCESS_OPERATIONS.every(operation => allowed.has(operation))) {
            return { label: 'Full access', tone: 'success', icon: 'fas fa-check-circle' };
        }

        if (allowed.size === 0) {
            return { label: 'No access', tone: 'neutral', icon: 'fas fa-ban' };
        }

        if (allowed.size === 1 && allowed.has('view')) {
            return { label: 'View only', tone: 'warning', icon: 'fas fa-eye' };
        }

        return { label: 'Partial access', tone: 'warning', icon: 'fas fa-adjust' };
    }
}
