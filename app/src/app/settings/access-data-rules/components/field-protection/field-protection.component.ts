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
    computed,
    inject,
    signal
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { Subscription, finalize, forkJoin } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { FIELD_PROTECTION_EDIT_RIGHT } from '../../models/access-rights.model';
import { AssignmentGroupOption } from '../../models/assignment.model';
import { FieldClass } from '../../models/field-class.model';
import { FieldProtectionRow, FieldProtectionTableRow } from '../../models/field-protection.model';
import { ScopeRoleTypeOption } from '../../models/scope-role.model';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import { FieldClassService } from '../../services/field-class.service';
import { FieldProtectionService } from '../../services/field-protection.service';
import {
    describeGroupAccess,
    describeSource,
    matchesSearch,
    sortRows,
    toTableRows
} from '../../utils/field-protection.utils';
import { FieldProtectionModalComponent } from '../field-protection-modal/field-protection-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'label', order: SortDirection.ASCENDING };
const MODAL_OPTIONS = { size: 'lg' as const, windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

/** The rows come unpaged, so search, sort and paging happen here. */
@Component({
    selector: 'app-field-protection',
    imports: [AsyncPipe, CoreModule, TableModule],
    templateUrl: './field-protection.component.html',
    styleUrls: ['./field-protection.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldProtectionComponent implements OnInit {
    @ViewChild('fieldTemplate', { static: true }) private fieldTemplate: TemplateRef<unknown>;
    @ViewChild('sourceTemplate', { static: true }) private sourceTemplate: TemplateRef<unknown>;
    @ViewChild('classTemplate', { static: true }) private classTemplate: TemplateRef<unknown>;
    @ViewChild('flagTemplate', { static: true }) private flagTemplate: TemplateRef<unknown>;
    @ViewChild('patternTemplate', { static: true }) private patternTemplate: TemplateRef<unknown>;
    @ViewChild('groupAccessTemplate', { static: true }) private groupAccessTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly fieldProtectionService = inject(FieldProtectionService);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly groupService = inject(GroupService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEdit = this.permissionService.hasRight(FIELD_PROTECTION_EDIT_RIGHT)
        || this.permissionService.hasExtendedRight(FIELD_PROTECTION_EDIT_RIGHT);

    public readonly typeOptions = signal<ScopeRoleTypeOption[]>([]);
    public readonly groupOptions = signal<AssignmentGroupOption[]>([]);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public columns: Column[] = [];

    private readonly rows = signal<FieldProtectionRow[]>([]);
    private readonly fieldClasses = signal<FieldClass[]>([]);
    private readonly search = signal('');
    private readonly typeLabels = computed(() => new Map(this.typeOptions().map(type => [type.public_id, type.label])));
    private readonly classLabels = computed(() =>
        new Map(this.fieldClasses().map(fieldClass => [fieldClass.name, fieldClass.label]))
    );

    public readonly filteredRows = computed(() => {
        const sort = this.sort();
        const rows = toTableRows(this.rows(), this.classLabels()).filter(row => matchesSearch(row, this.search()));

        return sortRows(rows, sort.name, sort.order === SortDirection.DESCENDING ? -1 : 1);
    });

    public readonly pageRows = computed(() => {
        const start = (this.page() - 1) * this.limit();

        return this.filteredRows().slice(start, start + this.limit());
    });

    private typeFilter: number | null = null;
    private groupFilter: number | null = null;
    private rowsSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns(false);
        this.loadOptions();
        this.loadRows();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onTypeFilterChange(type: { public_id: number } | null): void {
        this.typeFilter = type?.public_id ?? null;
        this.page.set(1);
        this.loadRows();
    }


    public onGroupFilterChange(group: { public_id: number } | null): void {
        this.groupFilter = group?.public_id ?? null;
        this.columns = this.buildColumns(this.groupFilter !== null);
        this.page.set(1);
        this.loadRows();
    }


    public onPageChange(page: number): void {
        this.page.set(page);
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
    }


    public onSearchChange(search: string): void {
        this.search.set(search ?? '');
        this.page.set(1);
    }


    public onEdit(row: FieldProtectionTableRow): void {
        const modalRef = this.modalService.open(
            FieldProtectionModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'field-protection-modal-title' })
        );
        const instance: FieldProtectionModalComponent = modalRef.componentInstance;

        instance.row = row;
        instance.fieldClasses = this.fieldClasses();
        instance.typeLabels = this.typeLabels();

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadRows();
            }
        }, () => undefined);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public sourceText(row: FieldProtectionTableRow): string {
        return describeSource(row);
    }


    public groupAccessText(row: FieldProtectionTableRow): string {
        return describeGroupAccess(row, this.typeLabels());
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.loaderService.show();

        forkJoin({
            types: this.typeOptionsService.getTypeOptions(),
            groups: this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }),
            fieldClasses: this.fieldClassService.getList({ limit: 0, sort: 'label' })
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ types, groups, fieldClasses }) => {
                this.typeOptions.set(types);
                this.groupOptions.set((groups?.results ?? []).map(group => ({ public_id: group.public_id, label: group.label })));
                this.fieldClasses.set(fieldClasses.results);
            },
            error: error => this.toastService.error(
                error?.error?.message || 'The Types, user groups and field classes could not be loaded.'
            )
        });
    }


    private loadRows(): void {
        this.rowsSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        this.rowsSubscription = this.fieldProtectionService.getRows({
            typeId: this.typeFilter,
            groupId: this.groupFilter
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: rows => this.rows.set(rows),
            error: error => {
                this.rows.set([]);
                this.toastService.error(error?.error?.message || 'The fields could not be loaded.');
            }
        });
    }


    private buildColumns(withGroupAccess: boolean): Column[] {
        const columns: Column[] = [
            { display: 'Field', name: 'label', data: 'label', sortable: true, template: this.fieldTemplate },
            { display: 'Kind', name: 'kind', data: 'kind', sortable: true },
            { display: 'Defined on', name: 'source_name', data: 'source_name', sortable: true, template: this.sourceTemplate },
            { display: 'Field class', name: 'classLabel', data: 'classLabel', sortable: true, template: this.classTemplate },
            {
                display: 'Audit relevant',
                name: 'audit_relevant',
                data: 'audit_relevant',
                sortable: true,
                template: this.flagTemplate
            },
            { display: 'Required', name: 'required', data: 'required', sortable: true, template: this.flagTemplate },
            { display: 'Pattern', name: 'regex', data: 'regex', sortable: false, template: this.patternTemplate }
        ];

        if (withGroupAccess) {
            columns.push({
                display: 'User group may',
                name: 'group',
                data: 'group',
                sortable: false,
                template: this.groupAccessTemplate
            });
        }

        if (this.canEdit) {
            columns.push({
                display: 'Actions',
                name: 'actions',
                data: 'key',
                template: this.actionsTemplate,
                sortable: false,
                fixed: true,
                style: { width: '90px', 'text-align': 'center' }
            });
        }

        return columns;
    }
}
