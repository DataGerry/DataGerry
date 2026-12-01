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
import { NgbActiveModal, NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { Subscription, finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ScopeFilter, ScopeFilterDialogContext } from '../../models/scope-filter.model';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { ScopeFilterService } from '../../services/scope-filter.service';
import { describeScope } from '../../utils/scope-condition.utils';
import { ScopeFilterModalComponent } from '../scope-filter-modal/scope-filter-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'name', order: SortDirection.ASCENDING };

/** Lists the saved scope filters to load one into an assignment; editors also edit and delete them here. */
@Component({
    selector: 'app-scope-filter-picker-modal',
    imports: [CoreModule, TableModule],
    templateUrl: './scope-filter-picker-modal.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeFilterPickerModalComponent implements OnInit {
    @ViewChild('scopeTemplate', { static: true }) private scopeTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    public context: ScopeFilterDialogContext = { canEdit: false, fieldLabels: new Map(), currentScope: null };

    public readonly activeModal = inject(NgbActiveModal);
    private readonly scopeFilterService = inject(ScopeFilterService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly scopeFilters = signal<ScopeFilter[]>([]);
    public readonly totalScopeFilters = signal(0);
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
        this.loadScopeFilters();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadScopeFilters();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadScopeFilters();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
        this.loadScopeFilters();
    }


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadScopeFilters();
    }


    public onLoad(scopeFilter: ScopeFilter): void {
        this.activeModal.close(scopeFilter);
    }


    public onEdit(scopeFilter: ScopeFilter): void {
        const modalRef = this.modalService.open(
            ScopeFilterModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                size: 'lg',
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'scope-filter-modal-title'
            })
        );
        const instance: ScopeFilterModalComponent = modalRef.componentInstance;

        instance.scopeFilter = scopeFilter;
        instance.scope = this.context.currentScope;
        instance.fieldLabels = this.context.fieldLabels;

        modalRef.result.then(() => this.loadScopeFilters(), () => undefined);
    }


    public onDelete(scopeFilter: ScopeFilter): void {
        this.safeguardService.confirm(
            'Delete scope filter',
            `Do you want to delete the scope filter "${scopeFilter.name}"? Assignments made from it keep their conditions.`,
            'Delete',
            'danger'
        ).then(confirmed => {
            if (confirmed) {
                this.deleteScopeFilter(scopeFilter);
            }
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public describe(scopeFilter: ScopeFilter): string {
        return describeScope(scopeFilter.scope, this.context.fieldLabels);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadScopeFilters(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.scopeFilterService.getList({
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
                this.scopeFilters.set(response.results);
                this.totalScopeFilters.set(response.total);
            },
            error: error => {
                this.scopeFilters.set([]);
                this.totalScopeFilters.set(0);
                this.toastService.error(error?.error?.message || 'The scope filters could not be loaded.');
            }
        });
    }


    private deleteScopeFilter(scopeFilter: ScopeFilter): void {
        this.loaderService.show();

        this.scopeFilterService.deleteScopeFilter(scopeFilter.public_id).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: () => {
                this.toastService.success(`Scope filter "${scopeFilter.name}" was deleted.`);

                if (this.scopeFilters().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadScopeFilters();
            },
            error: error => {
                this.toastService.error(error?.error?.message || 'The scope filter could not be deleted.');

                if (error?.status === 404) {
                    this.loadScopeFilters();
                }
            }
        });
    }


    private buildColumns(): Column[] {
        return [
            { display: 'Name', name: 'name', data: 'name', sortable: true },
            { display: 'Description', name: 'description', data: 'description', sortable: false },
            { display: 'Conditions', name: 'scope', data: 'scope', sortable: false, template: this.scopeTemplate },
            {
                display: 'Actions',
                name: 'actions',
                data: 'public_id',
                template: this.actionsTemplate,
                sortable: false,
                fixed: true,
                style: { width: this.context.canEdit ? '150px' : '90px', 'text-align': 'center' }
            }
        ];
    }
}
