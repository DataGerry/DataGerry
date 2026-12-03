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
import { Component, inject, EventEmitter, Input, OnDestroy, Output, ChangeDetectionStrategy } from '@angular/core';
import { NgbModal, NgbModalRef } from '@ng-bootstrap/ng-bootstrap';

import { ReplaySubject, takeUntil } from 'rxjs';


import { ObjectDeleteModalComponent } from '../../modals/object-delete-modal/object-delete-modal.component';
import { RenderResult } from '../../../models/cmdb-render';
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { LicenseFeature } from 'src/app/settings/license-management/models/license.model';
import { PremiumFeatureService } from 'src/app/settings/license-management/premium-feature/premium-feature.service';
import { CableDeleteGuardService } from '../../object-view/ports-overview/services/cable-delete-guard.service';
import { syncDeleteReason } from '../../../utils/synced-object.util';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-object-table-actions',
    templateUrl: './object-table-actions.component.html',
    styleUrls: ['./object-table-actions.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ObjectTableActionsComponent implements OnDestroy {

    // Component wide un-subscriber
    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    // Public id of the object
    @Input() public publicID: number;

    // Rendered object
    @Input() public result: RenderResult;

    @Input() public allowedOperations: AccessOperation[];

    // Emitter when element was deleted.
    @Output() public deleteEmitter: EventEmitter<number> = new EventEmitter<number>();

    private modalRef: NgbModalRef;

    public get deleteBlockedReason(): string | null {
        return syncDeleteReason(this.result);
    }

    /** Mirrors the menu items' own checks, so an empty menu is never offered. */
    public get hasMoreActions(): boolean {
        if (!this.result?.type_information?.active) {
            return false;
        }

        return this.permissionService.canAccess(
                ['base.framework.object.view', 'base.framework.object.add'], this.allowedOperations, ['create', 'view'])
            || this.permissionService.canAccess(['base.framework.object.delete'], this.allowedOperations, 'delete');
    }

/* ------------------------------------------------------------------------------------------------------------------ */
/*                                                     LIFE CYCLE                                                     */
/* ------------------------------------------------------------------------------------------------------------------ */

    private readonly modalService = inject(NgbModal);
    private readonly premiumFeatureService = inject(PremiumFeatureService);
    private readonly cableDeleteGuard = inject(CableDeleteGuardService);
    private readonly permissionService = inject(PermissionService);


    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();

        if (this.modalRef) {
            this.modalRef.close();
        }
    }

/* -------------------------------------------------- MODAL SECTION ------------------------------------------------- */

    public handleDelete(publicID: number){
        if (this.isPremiumLocked()) {
            this.premiumFeatureService.promptUpgrade(LicenseFeature.Ipam);
            return;
        }

        // A cable a connection still holds is refused before any delete dialog opens.
        this.cableDeleteGuard.ensureDeletable(this.result).pipe(takeUntil(this.subscriber))
        .subscribe((deletable: boolean) => {
            if (deletable) {
                this.deleteObject(publicID);
            }
        });
    }


    public deleteObject(publicID: number) {
        this.modalRef = this.modalService.open(ObjectDeleteModalComponent, {
            size: 'lg',
            windowClass: 'dg-modal-window',
            backdropClass: 'dg-modal-window-backdrop'
        });
        this.modalRef.componentInstance.publicID = this.result.object_information.object_id;

        this.modalRef.result.then((response: any) => {
            if(response > 0){
              this.deleteEmitter.emit(response);
            }
        });
    }


    /**
     * A special-type (IPAM) object is locked for delete when IPAM is not part of the edition.
     * View/edit/copy navigate and are blocked by the route guard, so they are not re-checked here.
     */
    private isPremiumLocked(): boolean {
        return !!this.result?.object_information?.special_type
            && !this.premiumFeatureService.isAvailable(LicenseFeature.Ipam);
    }
}
