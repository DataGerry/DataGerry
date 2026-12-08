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
import { Component, inject, OnDestroy, OnInit, TemplateRef, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { TableRowLinkService } from '../services/table-row-link.service';
import { HttpResponse } from '@angular/common/http';
import { ActivatedRoute, Data, Router } from '@angular/router';

import { BehaviorSubject, ReplaySubject } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';

import { TypeService } from '../services/type.service';
import { SpecialTypeService } from '../services/special-type.service';
import { FileService } from '../../export/export.service';
import { PermissionService } from '../../modules/auth/services/permission.service';
import { convertResourceURL, UserSettingsService } from '../../management/user-settings/services/user-settings.service';
import { UserSettingsDBService } from '../../management/user-settings/services/user-settings-db.service';

import { APIGetMultiResponse } from '../../services/models/api-response';
import { CmdbType } from '../models/cmdb-type';
import { Column, Sort, SortDirection, TableState, TableStatePayload } from '../../layout/table/table.types';
import { CollectionParameters } from '../../services/models/api-parameter';
import { UserSetting } from '../../management/user-settings/models/user-setting';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ExportDownloadService } from 'src/app/core/services/export-download.service';
import { ExportKind } from 'src/app/core/models/export-download.model';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { User } from '../../management/models/user';
import { NOTHING_SHARED_MESSAGE } from 'src/app/core/models/user-group.model';
import { isAdministrator } from 'src/app/core/utils/administrator.util';
import { AuthService } from 'src/app/modules/auth/services/auth.service';
/* ------------------------------------------------------------------------------------------------------------------ */

type TypeListUserData = {
    author?: string;
    author_image?: string;
    last_editor?: string;
    last_editor_image?: string;
};

type TypeOverviewItem = {
    type_data: CmdbType;
    user_data?: TypeListUserData;
};

type TypeTableItem = CmdbType & {
    user_data?: TypeListUserData;
};

@Component({
    selector: 'cmdb-type',
    templateUrl: './type.component.html',
    styleUrls: ['./type.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class TypeComponent implements OnInit, OnDestroy {

    // HTML ID of the table. Used for user settings and table-states
    public readonly id: string = 'type-list-table';

    // Global un-subscriber for http calls to the rest backend.
    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    // Current category collection
    public types: Array<TypeTableItem> = [];
    public typesAPIResponse: APIGetMultiResponse<TypeOverviewItem>;
    public totalTypes: number = 0;

    // Type selection
    public selectedTypes: Array<TypeTableItem> = [];
    public selectedTypeIDs: Array<number> = [];

    // Table Template: active column
    @ViewChild('activeTemplate', { static: true }) activeTemplate: TemplateRef<any>;
    // Table Template: Type name column
    @ViewChild('typeNameTemplate', { static: true }) typeNameTemplate: TemplateRef<any>;
    // Table Template: Type actions column
    @ViewChild('actionsTemplate', { static: true }) actionsTemplate: TemplateRef<any>;
    // Table Template: Type date column
    @ViewChild('dateTemplate', { static: true }) dateTemplate: TemplateRef<any>;
    // Table Template: user column
    @ViewChild('userTemplate', { static: true }) userTemplate: TemplateRef<any>;
    // Table Template: special type column
    @ViewChild('specialTypeTemplate', { static: true }) specialTypeTemplate: TemplateRef<any>;

    // Table columns definition
    public columns: Array<Column>;

    // Table selection enabled
    public selectEnabled: boolean = false;

    // Begin with first page
    public readonly initPage: number = 1;
    public page: number = this.initPage;

    // Max number of types per site
    public readonly rowLinkService = inject(TableRowLinkService);
    private readonly authService = inject(AuthService);
    private readonly initLimit: number = 10;
    public limit: number = this.initLimit;

    // Filter query from the table search input
    public filter: string;

    // Default sort filter
    public sort: Sort = { name: 'public_id', order: SortDirection.DESCENDING } as Sort;

    // Loading indicator
    public loading: boolean = false;
    public isLoading$ = this.loaderService.isLoading$;

    // Special type token -> backend display label, used as the badge description
    public specialTypeLabels: Record<string, string> = {};

    public tableStateSubject: BehaviorSubject<TableState> = new BehaviorSubject<TableState>(undefined);
    public tableStates: Array<TableState> = [];


    /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor(
        private typeService: TypeService,
        private specialTypeService: SpecialTypeService,
        private fileService: FileService,
        private route: ActivatedRoute,
        private permissionService: PermissionService,
        private exportDownloadService: ExportDownloadService,
        private router: Router,
        private userSettingsService: UserSettingsService<UserSetting, TableStatePayload>,
        private indexDB: UserSettingsDBService<UserSetting, TableStatePayload>,
        private loaderService: LoaderService,
        private toastService: ToastService
    ) {

        this.route.data.pipe(takeUntil(this.subscriber)).subscribe((data: Data) => {
            if (data.userSetting) {
                const userSettingPayloads = (data.userSetting as UserSetting<TableStatePayload>).payloads
                    .find(payloads => payloads.id === this.id);
                this.tableStates = userSettingPayloads.tableStates;
                this.tableStateSubject.next(userSettingPayloads.currentState);
            } else {
                this.tableStates = [];
                this.tableStateSubject.next(undefined);
                const statePayload: TableStatePayload = new TableStatePayload(this.id, []);
                const resource: string = convertResourceURL(this.router.url.toString());
                const userSetting = this.userSettingsService.createUserSetting<TableStatePayload>(resource, [statePayload]);
                this.indexDB.addSetting(userSetting);
            }
        });
    }


    /** Without a search, an empty list means nothing is shared with a user outside the Administrator group. */
    public get emptyMessage(): string {
        return this.filter || isAdministrator(this.authService.currentUserValue?.group_ids)
            ? 'No types were found!'
            : NOTHING_SHARED_MESSAGE;
    }


    /**
     * Starts the component and init the table
     */
    public ngOnInit(): void {
        this.columns = [
            {
                display: 'Active',
                name: 'active',
                data: 'active',
                searchable: false,
                sortable: true,
                template: this.activeTemplate,
                cssClasses: ['table-col-status'],
                cellClasses: ['table-col-status']
            },
            {
                display: 'Public ID',
                name: 'public_id',
                data: 'public_id',
                searchable: false,
                sortable: true
            },
            {
                display: 'Type',
                name: 'name',
                data: 'label',
                searchable: true,
                sortable: true,
                template: this.typeNameTemplate,
            },
            {
                display: 'Special type',
                name: 'special_type',
                data: 'special_type',
                searchable: false,
                sortable: true,
                template: this.specialTypeTemplate,
                cssClasses: ['text-center']
            },
            {
                display: 'Author',
                name: 'author_id',
                data: 'author_id',
                searchable: false,
                sortable: true,
                template: this.userTemplate
            },
            {
                display: 'Creation Time',
                name: 'creation_time',
                data: 'creation_time',
                sortable: true,
                searchable: false,
                template: this.dateTemplate,
            },
            {
                display: 'Last editor',
                name: 'editor_id',
                data: 'editor_id',
                sortable: true,
                searchable: false,
                template: this.userTemplate
            },
            {
                display: 'Modification Time',
                name: 'last_edit_time',
                data: 'last_edit_time',
                sortable: true,
                searchable: false,
                template: this.dateTemplate,
            },
            {
                display: 'Actions',
                name: 'actions',
                searchable: false,
                sortable: false,
                fixed: true,
                template: this.actionsTemplate,
                cssClasses: ['text-center'],
                cellClasses: ['actions-buttons']
            },
        ] as Array<Column>;

        const exportRight = 'base.export.type.*';
        if (this.permissionService.hasRight(exportRight) || this.permissionService.hasExtendedRight(exportRight)) {
            this.selectEnabled = true;
        }

        this.initTable();
        this.loadSpecialTypeLabels();
        this.loadTypesFromAPI();
    }


    /**
     * Destroy subscriptions after closed.
     */
    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();
    }

    /* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public get tableState(): TableState {
        return this.tableStateSubject.getValue() as TableState;
    }


    /**
     * If a table state is available configures the
     * table according to the data specified in the table state
     */
    private initTable() {
        if (this.tableState) {
            this.sort = this.tableState.sort;
            this.page = this.tableState.page;
            this.limit = this.tableState.pageSize;
        }
    }


    /**
     * Loads the display label of every special type once, so the list can describe the badge it
     * renders without resolving a label per row.
     */
    private loadSpecialTypeLabels(): void {
        this.loaderService.show();

        this.specialTypeService.getAllSpecialTypes().pipe(
            takeUntil(this.subscriber),
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: (specialTypes: Record<string, string>) => {
                this.specialTypeLabels = specialTypes ?? {};
            },
            // The badge falls back to the bare token, so a failed lookup is not worth a toast
            error: () => this.specialTypeLabels = {}
        });
    }


    /**
     * Load/reload types from the api
     */
    private loadTypesFromAPI(): void {
        this.loading = true;
        this.loaderService.show()
        let query;

        if (this.filter) {
            query = [];
            const or = [];
            const searchableColumns = this.columns.filter(c => c.searchable);

            // Searchable Columns
            for (const column of searchableColumns) {
                const regex: any = {};
                regex[column.data] = {
                    $regex: String(this.filter),
                    $options: 'ims'
                };
                or.push(regex);
            }

            query.push({ $match: { $or: or } });
        }

        const params: CollectionParameters = {
            filter: query,
            limit: this.limit,
            sort: this.sort.name,
            order: this.sort.order,
            page: this.page
        };

        this.typeService.getTypesOverview(params).pipe(takeUntil(this.subscriber), finalize(() => this.loaderService.hide())).subscribe(
            {
                next: (apiResponse: APIGetMultiResponse<TypeOverviewItem>) => {
                    this.typesAPIResponse = apiResponse;
                    this.types = (apiResponse?.results || []).map((item: TypeOverviewItem) => {
                        return {
                            ...(item.type_data as CmdbType),
                            user_data: item.user_data
                        } as TypeTableItem;
                    });
                    this.totalTypes = apiResponse?.total;
                    this.loading = false;
                },
                error: (error) => {
                    this.loading = false;
                    this.toastService?.error(error?.error?.message)
                }
            }
        );
    }


    /**
     * On table sort change.
     * Reload all types.
     *
     * @param sort
     */
    public onSortChange(sort: Sort): void {
        this.sort = sort;
        this.loadTypesFromAPI();
    }


    onStateReset(): void {
        this.limit = this.initLimit;
        this.page = this.initPage;
        this.sort = { name: 'public_id', order: SortDirection.DESCENDING } as Sort;
    }


    /**
     * On table selection change.
     * Map selected items by the object id
     *
     * @param selectedItems
     */
    public onSelectedChange(selectedItems: Array<TypeTableItem>): void {
        this.selectedTypes = selectedItems;
        this.selectedTypeIDs = selectedItems.map(t => t.public_id);
    }


    /**
     * Display label of a special type. Reads own properties only, so a token echoed back by the
     * backend can never resolve to something inherited from Object.prototype.
     */
    public resolveSpecialTypeLabel(specialType: string): string {
        return Object.prototype.hasOwnProperty.call(this.specialTypeLabels, specialType)
            ? this.specialTypeLabels[specialType]
            : '';
    }


    public resolveTypeListUser(item: TypeTableItem, columnName: string): Partial<User> | null {
        if (!item?.user_data) {
            return null;
        }

        if (columnName === 'author_id' && item.user_data.author) {
            return {
                user_name: item.user_data.author,
                image: item.user_data.author_image
            };
        }

        if (columnName === 'editor_id' && item.user_data.last_editor) {
            return {
                user_name: item.user_data.last_editor,
                image: item.user_data.last_editor_image
            };
        }

        return null;
    }


    /**
     * On table page change.
     * Reload all types.
     *
     * @param page
     */
    public onPageChange(page: number) {
        this.page = page;
        this.loadTypesFromAPI();
    }

    /**
     * On table page size change.
     * Reload all types.
     *
     * @param limit
     */
    public onPageSizeChange(limit: number): void {
        this.limit = limit;
        this.page = this.initPage;
        this.loadTypesFromAPI();
    }


    /**
     * On table search change.
     * Reload all types.
     *
     * @param search
     */
    public onSearchChange(search: any): void {
        if (search) {
            this.filter = search;
        } else {
            this.filter = undefined;
        }

        this.page = this.initPage;
        this.loadTypesFromAPI();
    }


    /**
     * Select a state.
     *
     * @param state
     */
    public onStateSelect(state: TableState): void {
        this.tableStateSubject.next(state);
        this.page = this.tableState.page;
        this.limit = this.tableState.pageSize;
        this.sort = this.tableState.sort;

        for (const col of this.columns) {
            col.hidden = !this.tableState.visibleColumns.includes(col.name);
        }

        this.loadTypesFromAPI();
    }


    /**
     * Download the selected export file
     *
     * @param exportType Extension used only if the backend sent no filename.
     */
    public downLoadFile(response: HttpResponse<Blob>, exportType: string) {
        this.exportDownloadService.save(response, { kind: ExportKind.Types, extension: exportType });
    }


    /**
     * Call the export routes with the selected types
     */
    public exportingFiles() {
        // The whole catalogue has its own route
        const exportsEverything = this.selectedTypeIDs.length === 0 || this.selectedTypeIDs.length === this.totalTypes;

        const export$ = exportsEverything
            ? this.fileService.getTypeFile()
            : this.fileService.callExportTypeRoute('/export/type/' + this.selectedTypeIDs.toString());

        this.loaderService.show();

        export$.pipe(
            takeUntil(this.subscriber),
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: (res: HttpResponse<Blob>) => this.downLoadFile(res, 'json'),
            error: () => this.toastService.error('The types could not be exported. Please try again.')
        });
    }
}
