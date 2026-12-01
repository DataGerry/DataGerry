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
import { AsyncPipe, DatePipe } from '@angular/common';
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
import { ExportKind } from 'src/app/core/models/export-download.model';
import { ExportDownloadService } from 'src/app/core/services/export-download.service';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import {
    ACCESS_HISTORY_KIND_OPTIONS,
    AccessHistoryEntry,
    AccessHistoryExportFormat,
    AccessHistoryFilter,
    AccessHistoryGroupOption,
    AccessHistoryKind
} from '../../models/access-history.model';
import { HISTORY_EXPORT_RIGHT } from '../../models/access-rights.model';
import { AccessHistoryService } from '../../services/access-history.service';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import {
    describeHistoryDocument,
    historyActionLabel,
    historyKindLabel,
    historySourceLabel
} from '../../utils/access-history.utils';
import { AccessHistoryEntryModalComponent } from '../access-history-entry-modal/access-history-entry-modal.component';
import {
    AccessHistorySettingsModalComponent
} from '../access-history-settings-modal/access-history-settings-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const MODAL_OPTIONS = { size: 'lg' as const, windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };
/** The backend answers newest first when no sort is sent. */
const NO_SORT: Sort = { name: 'time', order: SortDirection.NONE };
const MAX_CHANGED_KEYS_SHOWN = 4;

@Component({
    selector: 'app-access-history',
    imports: [AsyncPipe, DatePipe, CoreModule, TableModule],
    templateUrl: './access-history.component.html',
    styleUrls: ['./access-history.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessHistoryComponent implements OnInit {
    @ViewChild('timeTemplate', { static: true }) private timeTemplate: TemplateRef<unknown>;
    @ViewChild('commentTemplate', { static: true }) private commentTemplate: TemplateRef<unknown>;
    @ViewChild('documentTemplate', { static: true }) private documentTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly historyService = inject(AccessHistoryService);
    private readonly groupService = inject(GroupService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly exportDownloadService = inject(ExportDownloadService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canExport = this.permissionService.hasRight(HISTORY_EXPORT_RIGHT)
        || this.permissionService.hasExtendedRight(HISTORY_EXPORT_RIGHT);
    public readonly kindOptions = ACCESS_HISTORY_KIND_OPTIONS;

    public readonly entries = signal<AccessHistoryEntry[]>([]);
    public readonly totalEntries = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(NO_SORT);
    public readonly groupOptions = signal<AccessHistoryGroupOption[]>([]);
    public columns: Column[] = [];

    private groupLabels = new Map<number, string>();
    private readonly typeLabels = signal<ReadonlyMap<number, string>>(new Map());
    private groupFilter: number | null = null;
    private kindFilter: AccessHistoryKind | null = null;
    private search = '';
    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadGroups();
        this.loadTypes();
        this.loadEntries();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onGroupFilterChange(group: AccessHistoryGroupOption | null): void {
        this.groupFilter = group?.public_id ?? null;
        this.page.set(1);
        this.loadEntries();
    }


    public onKindFilterChange(option: { value: AccessHistoryKind } | null): void {
        this.kindFilter = option?.value ?? null;
        this.page.set(1);
        this.loadEntries();
    }


    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadEntries();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadEntries();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? NO_SORT : sort);
        this.loadEntries();
    }


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadEntries();
    }


    public onView(entry: AccessHistoryEntry): void {
        const modalRef = this.modalService.open(
            AccessHistoryEntryModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'access-history-entry-title' })
        );
        const instance: AccessHistoryEntryModalComponent = modalRef.componentInstance;

        instance.entry = entry;
        instance.groupLabels = this.groupLabels;
        instance.documentText = this.documentText(entry);

        modalRef.result.catch(() => undefined);
    }


    public onExport(format: AccessHistoryExportFormat): void {
        this.loaderService.show();

        this.historyService.exportHistory(format, this.currentFilter()).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => this.exportDownloadService.save(response, { kind: ExportKind.AccessHistory, extension: format }),
            error: () => this.toastService.error('The change history could not be exported.')
        });
    }


    public onRetention(): void {
        const modalRef = this.modalService.open(
            AccessHistorySettingsModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'access-history-settings-title' })
        );

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadEntries();
            }
        }, () => undefined);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public documentText(entry: AccessHistoryEntry): string {
        return describeHistoryDocument(entry, this.typeLabels());
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Only names the Types of field protection entries; without it they show by id. */
    private loadTypes(): void {
        this.loaderService.show();

        this.typeOptionsService.getTypeLabels().pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: labels => this.typeLabels.set(labels),
            error: () => this.typeLabels.set(new Map())
        });
    }


    private loadGroups(): void {
        this.loaderService.show();

        this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => {
                const groups = (response?.results ?? []).map(group => ({ public_id: group.public_id, label: group.label }));

                this.groupOptions.set(groups);
                this.groupLabels = new Map(groups.map(group => [group.public_id, group.label]));
            },
            error: error => this.toastService.error(error?.error?.message || 'The user groups could not be loaded.')
        });
    }


    private loadEntries(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.historyService.getList({
            ...this.currentFilter(),
            page: this.page(),
            limit: this.limit(),
            sort: sort.order === SortDirection.NONE ? undefined : sort.name,
            order: sort.order
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => {
                this.entries.set(response?.results ?? []);
                this.totalEntries.set(response?.total ?? 0);
            },
            error: error => {
                this.entries.set([]);
                this.totalEntries.set(0);
                this.toastService.error(error?.error?.message || 'The change history could not be loaded.');
            }
        });
    }


    private currentFilter(): AccessHistoryFilter {
        return { groupId: this.groupFilter, kind: this.kindFilter, search: this.search };
    }


    private buildColumns(): Column[] {
        return [
            {
                display: 'Time',
                name: 'time',
                data: 'time',
                sortable: true,
                template: this.timeTemplate,
                style: { width: '190px' }
            },
            { display: 'User', name: 'user_name', data: 'user_name', sortable: true },
            {
                display: 'Action',
                name: 'action',
                data: 'action',
                sortable: true,
                render: (action: string) => historyActionLabel(action)
            },
            {
                display: 'Kind',
                name: 'kind',
                data: 'kind',
                sortable: true,
                render: (kind: string) => historyKindLabel(kind)
            },
            { display: 'Document', name: 'document_id', data: 'document_id', sortable: false, template: this.documentTemplate },
            {
                display: 'Changed',
                name: 'changed',
                data: 'changed',
                sortable: false,
                render: (changed: string[]) => this.describeChanged(changed)
            },
            { display: 'Comment', name: 'comment', data: 'comment', sortable: false, template: this.commentTemplate },
            {
                display: 'Made by',
                name: 'source',
                data: 'source',
                sortable: true,
                render: (source: string) => historySourceLabel(source)
            },
            {
                display: 'Actions',
                name: 'actions',
                data: 'public_id',
                template: this.actionsTemplate,
                sortable: false,
                fixed: true,
                style: { width: '90px', 'text-align': 'center' }
            }
        ];
    }


    private describeChanged(changed: string[] | null | undefined): string {
        const keys = changed ?? [];
        const shown = keys.slice(0, MAX_CHANGED_KEYS_SHOWN).join(', ');
        const hidden = keys.length - MAX_CHANGED_KEYS_SHOWN;

        return hidden > 0 ? `${shown} +${hidden} more` : shown;
    }
}
