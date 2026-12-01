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
import { HttpErrorResponse } from '@angular/common/http';
import { Observable, catchError, finalize, forkJoin, map, of, switchMap } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import {
    MigrationLabels,
    MigrationReport,
    MigrationRightsRow,
    MigrationTypeRow
} from '../../models/migration-report.model';
import { AccessReportService } from '../../services/access-report.service';
import { describeTypes } from '../../utils/access-types.utils';
import { buildMigrationRows, buildRightsRows, migrationTypeIds } from '../../utils/migration-report.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Read-only report of the one-time translation of the type ACLs into scope roles and assignments. */
@Component({
    selector: 'app-migration-report',
    imports: [AsyncPipe, DatePipe, CoreModule, TableModule],
    templateUrl: './migration-report.component.html',
    styleUrls: ['./migration-report.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class MigrationReportComponent implements OnInit {
    @ViewChild('listTemplate', { static: true }) private listTemplate: TemplateRef<unknown>;

    private readonly accessReportService = inject(AccessReportService);
    private readonly typeService = inject(TypeService);
    private readonly groupService = inject(GroupService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;

    public readonly report = signal<MigrationReport | null>(null);
    public readonly rows = signal<MigrationTypeRow[]>([]);
    public readonly rightsRows = signal<MigrationRightsRow[]>([]);
    public readonly inactiveTypes = signal('');
    public readonly nothingMigrated = signal(false);
    public readonly loading = signal(false);
    public columns: Column[] = [];

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadReport();
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadReport(): void {
        this.loading.set(true);
        this.loaderService.show();

        this.accessReportService.getMigrationReport().pipe(
            switchMap(report => this.loadLabels(report).pipe(map(labels => ({ report, labels })))),
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ report, labels }) => {
                this.report.set(report);
                this.rows.set(buildMigrationRows(report, labels));
                this.rightsRows.set(buildRightsRows(report, labels));
                this.inactiveTypes.set(describeTypes(report.inactive_type_ids ?? [], labels.types));
            },
            error: (error: unknown) => {
                if (error instanceof HttpErrorResponse && error.status === 404) {
                    this.nothingMigrated.set(true);
                    return;
                }

                this.toastService.error(
                    (error as HttpErrorResponse)?.error?.message || 'The migration report could not be loaded.'
                );
            }
        });
    }


    /** Labels are a convenience; without them the report still shows the ids. */
    private loadLabels(report: MigrationReport): Observable<MigrationLabels> {
        const typeIds = migrationTypeIds(report);
        const types$ = typeIds.length
            ? this.typeService.getTypes({
                filter: { public_id: { $in: typeIds } },
                projection: { public_id: 1, label: 1 },
                limit: 0,
                sort: 'public_id',
                order: 1,
                page: 1
            }).pipe(
                map(response => new Map((response?.results ?? []).map(type => [type.public_id, type.label]))),
                catchError(() => of(new Map<number, string>()))
            )
            : of(new Map<number, string>());
        const groups$ = this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'public_id', order: 1, page: 1 })
            .pipe(
                map(response => new Map((response?.results ?? []).map(group => [group.public_id, group.label]))),
                catchError(() => of(new Map<number, string>()))
            );

        return forkJoin({ types: types$, groups: groups$ });
    }


    private buildColumns(): Column[] {
        return [
            { display: 'Type', name: 'typeLabel', data: 'typeLabel', sortable: false },
            { display: 'Old ACL', name: 'oldAcl', data: 'oldAcl', sortable: false, template: this.listTemplate },
            { display: 'Scope roles made', name: 'roles', data: 'roles', sortable: false, template: this.listTemplate },
            {
                display: 'Assignments made',
                name: 'assignments',
                data: 'assignments',
                sortable: false,
                template: this.listTemplate
            },
            {
                display: 'Dropped groups',
                name: 'droppedGroups',
                data: 'droppedGroups',
                sortable: false,
                template: this.listTemplate
            }
        ];
    }
}
