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
import {Component, inject, Input, OnDestroy, ChangeDetectionStrategy} from '@angular/core';
import { Router } from '@angular/router';

import { finalize, ReplaySubject, takeUntil } from 'rxjs';

import { NgbModal, NgbModalRef } from '@ng-bootstrap/ng-bootstrap';

import { ObjectService } from '../../../services/object.service';
import { SidebarService } from 'src/app/layout/services/sidebar.service';
import { ToastService } from 'src/app/layout/toast/toast.service';

import { RenderResult } from '../../../models/cmdb-render';
import { AccessOperation } from 'src/app/core/models/access-operation.model';
import { LoaderService } from 'src/app/core/services/loader.service';
import { CableDeleteGuardService } from '../../object-view/ports-overview/services/cable-delete-guard.service';
import { syncDeleteReason } from '../../../utils/synced-object.util';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';
import {
    ObjectAccessExplainModalComponent
} from 'src/app/settings/access-data-rules/components/object-access-explain/object-access-explain-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-object-actions',
    templateUrl: './object-actions.component.html',
    styleUrls: ['./object-actions.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ObjectActionsComponent implements OnDestroy {

    @Input() renderResult: RenderResult;
    @Input() allowedOperations: AccessOperation[];

    public subscriber: ReplaySubject<void>;
    public isLoading$ = this.loaderService.isLoading$;

    private modalRef: NgbModalRef;

    private readonly cableDeleteGuard = inject(CableDeleteGuardService);
    private readonly ngbModal = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly permissionService = inject(PermissionService);

    /** Frontend visibility only; the explain route checks the right itself. */
    public readonly canExplainAccess = this.permissionService.hasRight(ACCESS_VIEW_RIGHT)
        || this.permissionService.hasExtendedRight(ACCESS_VIEW_RIGHT);

    public get deleteBlockedReason(): string | null {
        return syncDeleteReason(this.renderResult);
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(private objectService: ObjectService, 
                private sidebarService: SidebarService, 
                private toastService: ToastService, 
                private router: Router,
                private loaderService: LoaderService,
             ) {

        this.subscriber = new ReplaySubject<void>();
    }


    public ngOnDestroy(): void {
        if (this.modalRef) {
            this.modalRef.close();
        }

        this.subscriber?.unsubscribe();
    }

/* ------------------------------------------------- MODAL FUNCTIONS ------------------------------------------------ */

    public openAccessExplanation(): void {
        const objectId = this.renderResult?.object_information?.object_id;

        if (objectId == null) {
            return;
        }

        this.modalRef = this.ngbModal.open(
            ObjectAccessExplainModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                size: 'xl',
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'object-access-explain-title'
            })
        );
        (this.modalRef.componentInstance as ObjectAccessExplainModalComponent).objectId = objectId;
        this.modalRef.result.catch(() => undefined);
    }


    /**
     * Opens the delete confirmation for the given object
     * 
     * @param publicID public_id of object which should be deleted
     */
    public handleDelete(publicID: number){
        // A cable a connection still holds is refused before any delete dialog opens.
        this.cableDeleteGuard.ensureDeletable(this.renderResult).pipe(takeUntil(this.subscriber))
        .subscribe((deletable: boolean) => {
            if (deletable) {
                this.deleteObject(publicID);
            }
        });
    }


    /**
     * ModalView to delete object with given public_id
     * 
     * @param publicID public_id of object which should be deleted
     */
    public deleteObject(publicID: number) {
        this.modalRef = this.objectService.openModalComponent(
            'Delete Object',
            'Are you sure you want to delete this Object?',
            'Cancel',
            'Delete'
        );

        this.modalRef.result.then((result) => {
            if (result) {
                this.loaderService.show();
                this.objectService.deleteObject(publicID).pipe(takeUntil(this.subscriber), finalize(() => this.loaderService.hide()))
                .subscribe({
                    next: () => {
                        this.toastService.success(`Object ${ this.renderResult.object_information.object_id } was deleted succesfully!`);
                        this.router.navigate(['/framework/object/type/' + this.renderResult.type_information.type_id]);
                        this.sidebarService.updateTypeCounter(this.renderResult.type_information.type_id);
                    },
                    error: (error) => {
                        this.toastService.error(error?.error?.message);
                    }
                });
            }
        });
    }
}
