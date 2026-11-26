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
import { AsyncPipe } from '@angular/common';
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    OnInit,
    TemplateRef,
    ViewChild,
    inject,
    signal
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { Subscription, finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { DeleteModalService } from 'src/app/core/services/delete-modal.service';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { FIELD_CLASS_EDIT_RIGHT } from '../../models/access-rights.model';
import { FieldClass } from '../../models/field-class.model';
import { ScopeRole } from '../../models/scope-role.model';
import { AccessCountsService } from '../../services/access-counts.service';
import { FieldClassService } from '../../services/field-class.service';
import { DeleteBlockedModalComponent } from '../delete-blocked-modal/delete-blocked-modal.component';
import { FieldClassModalComponent } from '../field-class-modal/field-class-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'public_id', order: SortDirection.ASCENDING };
const MODAL_OPTIONS = { size: 'lg' as const, windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

@Component({
    selector: 'app-field-classes',
    imports: [AsyncPipe, CoreModule, TableModule],
    templateUrl: './field-classes.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldClassesComponent implements OnInit {
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly fieldClassService = inject(FieldClassService);
    private readonly loaderService = inject(LoaderService);
    private readonly accessCountsService = inject(AccessCountsService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly deleteModalService = inject(DeleteModalService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEdit = this.permissionService.hasRight(FIELD_CLASS_EDIT_RIGHT)
        || this.permissionService.hasExtendedRight(FIELD_CLASS_EDIT_RIGHT);

    public readonly fieldClasses = signal<FieldClass[]>([]);
    public readonly totalFieldClasses = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public columns: Column[] = [];

    private search = '';
    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadFieldClasses();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadFieldClasses();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadFieldClasses();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
        this.loadFieldClasses();
    }


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadFieldClasses();
    }


    public onAdd(): void {
        this.openFieldClassModal(null);
    }


    public onEdit(fieldClass: FieldClass): void {
        this.openFieldClassModal(fieldClass);
    }


    public onDelete(fieldClass: FieldClass): void {
        this.loaderService.show();

        this.fieldClassService.getUsage(fieldClass.public_id).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: usage => usage.scope_roles.length
                ? this.showDeleteBlocked(fieldClass, usage.scope_roles)
                : this.confirmDelete(fieldClass),
            error: error => {
                this.toastService.error(error?.error?.message || 'The field class could not be checked.');

                if (error?.status === 404) {
                    this.loadFieldClasses();
                }
            }
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadFieldClasses(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.fieldClassService.getList({
            page: this.page(),
            limit: this.limit(),
            sort: sort.name,
            order: sort.order,
            search: this.search
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => {
                this.fieldClasses.set(response.results);
                this.totalFieldClasses.set(response.total);
            },
            error: error => {
                this.fieldClasses.set([]);
                this.totalFieldClasses.set(0);
                this.toastService.error(error?.error?.message || 'The field classes could not be loaded.');
            }
        });
    }


    private openFieldClassModal(fieldClass: FieldClass | null): void {
        const modalRef = this.modalService.open(
            FieldClassModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'field-class-modal-title' })
        );
        modalRef.componentInstance.fieldClass = fieldClass;

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadFieldClasses();
                this.accessCountsService.refresh();
            }
        }, () => undefined);
    }


    private showDeleteBlocked(fieldClass: FieldClass, scopeRoles: ScopeRole[]): void {
        const modalRef = this.modalService.open(
            DeleteBlockedModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'delete-blocked-title' })
        );
        const instance: DeleteBlockedModalComponent = modalRef.componentInstance;

        instance.eyebrow = 'Field class';
        instance.title = 'Field class in use';
        instance.message = `"${fieldClass.label}" cannot be deleted while these scope roles grant it. Take it out of them first.`;
        instance.items = scopeRoles.map(scopeRole => scopeRole.name);

        modalRef.result.catch(() => undefined);
    }


    private confirmDelete(fieldClass: FieldClass): void {
        this.deleteModalService.confirmDelete({
            title: 'Delete field class',
            itemType: 'field class',
            itemName: fieldClass.label,
            onConfirm: () => this.deleteFieldClass(fieldClass)
        });
    }


    private deleteFieldClass(fieldClass: FieldClass): void {
        this.loaderService.show();

        this.fieldClassService.deleteFieldClass(fieldClass.public_id).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: () => {
                this.toastService.success(`Field class "${fieldClass.label}" was deleted.`);

                if (this.fieldClasses().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadFieldClasses();
                this.accessCountsService.refresh();
            },
            error: error => this.toastService.error(error?.error?.message || 'The field class could not be deleted.')
        });
    }


    private buildColumns(): Column[] {
        const columns: Column[] = [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'Name', name: 'name', data: 'name', sortable: true },
            { display: 'Label', name: 'label', data: 'label', sortable: true },
            { display: 'Description', name: 'description', data: 'description', sortable: false }
        ];

        if (this.canEdit) {
            columns.push({
                display: 'Actions',
                name: 'actions',
                data: 'public_id',
                template: this.actionsTemplate,
                sortable: false,
                fixed: true,
                style: { width: '100px', 'text-align': 'center' }
            });
        }

        return columns;
    }
}
