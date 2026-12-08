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
import { Observable, Subscription, catchError, finalize, forkJoin, of, tap } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { FIELD_CLASS_EDIT_RIGHT, FIELD_PROTECTION_EDIT_RIGHT } from '../../models/access-rights.model';
import { FieldClass, FieldClassFieldRef, FieldClassUsage } from '../../models/field-class.model';
import { FIELD_SOURCE_LABELS } from '../../models/field-protection.model';
import { AccessDeleteConfirmService } from '../../services/access-delete-confirm.service';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import { FieldClassService } from '../../services/field-class.service';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { rolesBlockingClassDelete } from '../../utils/scope-role.utils';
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
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly deleteConfirmService = inject(AccessDeleteConfirmService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEdit = this.hasRight(FIELD_CLASS_EDIT_RIGHT);
    /** Picking fields in the create also needs the Field Protection right; the backend enforces it. */
    private readonly canPickFields = this.hasRight(FIELD_PROTECTION_EDIT_RIGHT);

    public readonly fieldClasses = signal<FieldClass[]>([]);
    public readonly totalFieldClasses = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public columns: Column[] = [];

    private search = '';
    private typeLabels: ReadonlyMap<number, string> | null = null;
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

        forkJoin({
            usage: this.fieldClassService.getUsage(fieldClass.public_id),
            typeLabels: this.loadTypeLabels()
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ usage, typeLabels }) => {
                const blocking = rolesBlockingClassDelete(fieldClass.name, usage.scope_roles);

                if (blocking.length) {
                    this.showDeleteBlocked(fieldClass, blocking.map(scopeRole => scopeRole.name));
                } else {
                    this.confirmDelete(fieldClass, usage, typeLabels);
                }
            },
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
        const instance: FieldClassModalComponent = modalRef.componentInstance;

        instance.fieldClass = fieldClass;
        instance.canPickFields = this.canPickFields;

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadFieldClasses();
            }
        }, () => undefined);
    }


    private showDeleteBlocked(fieldClass: FieldClass, roleNames: string[]): void {
        const modalRef = this.modalService.open(
            DeleteBlockedModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'delete-blocked-title' })
        );
        const instance: DeleteBlockedModalComponent = modalRef.componentInstance;

        instance.eyebrow = 'Field class';
        instance.title = 'Field class cannot be deleted';
        instance.message = `These scope roles may create or edit, and "${fieldClass.name}" is the only field choice they have. `
            + 'Give each of them regular fields or another field class first.';
        instance.items = roleNames;

        modalRef.result.catch(() => undefined);
    }


    /** The backend takes the class out of every role granting it and off every field carrying it. */
    private confirmDelete(
        fieldClass: FieldClass,
        usage: FieldClassUsage,
        typeLabels: ReadonlyMap<number, string>
    ): void {
        const where = (field: FieldClassFieldRef) => field.source === 'type' && typeLabels.has(field.source_id)
            ? `Type ${typeLabels.get(field.source_id)}`
            : `${FIELD_SOURCE_LABELS[field.source] ?? field.source} ${field.source_id}`;
        const fields = usage.fields ?? [];
        const consequences = [
            ...usage.scope_roles.map(scopeRole => `Scope role "${scopeRole.name}" no longer grants it`),
            ...fields.map(field => `Field "${field.name}" on ${where(field)} becomes a regular field`)
        ];

        this.deleteConfirmService.confirm({
            title: 'Delete field class',
            itemType: 'field class',
            itemName: fieldClass.name,
            warningTitle: fields.length ? 'Fields lose their protection:' : undefined,
            warningMessage: fields.length
                ? 'Every scope role allowed to "Write all regular fields" can then edit the fields of this class.'
                : undefined,
            consequencesTitle: 'Deleting it also changes',
            consequences,
            confirmText: fieldClass.name
        }).then(confirmation => {
            if (confirmation) {
                this.deleteFieldClass(fieldClass, confirmation.confirm, confirmation.comment);
            }
        });
    }


    /** Names the Types in the delete dialog; kept once loaded, by id when the load fails. */
    private loadTypeLabels(): Observable<ReadonlyMap<number, string>> {
        if (this.typeLabels) {
            return of(this.typeLabels);
        }

        return this.typeOptionsService.getTypeLabels().pipe(
            tap(labels => this.typeLabels = labels),
            catchError(() => of(new Map<number, string>()))
        );
    }


    private deleteFieldClass(fieldClass: FieldClass, confirm: string, comment: string): void {
        this.loaderService.show();

        this.fieldClassService.deleteFieldClass(fieldClass.public_id, confirm, comment).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: () => {
                this.toastService.success(`Field class "${fieldClass.name}" was deleted.`);

                if (this.fieldClasses().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadFieldClasses();
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The field class could not be deleted.'))
        });
    }


    private hasRight(right: string): boolean {
        return this.permissionService.hasRight(right) || this.permissionService.hasExtendedRight(right);
    }


    private buildColumns(): Column[] {
        const columns: Column[] = [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'Name', name: 'name', data: 'name', sortable: true },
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
