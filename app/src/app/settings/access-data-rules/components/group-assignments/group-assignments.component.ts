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
    input,
    signal
} from '@angular/core';
import { takeUntilDestroyed, toObservable } from '@angular/core/rxjs-interop';
import { Subscription, finalize } from 'rxjs';

import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { Assignment } from '../../models/assignment.model';
import { AssignmentService } from '../../services/assignment.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import { describeScope } from '../../utils/scope-condition.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'public_id', order: SortDirection.ASCENDING };

/** Read-only list of the assignments granting to one user group; the host page holds the loading popup. */
@Component({
    selector: 'app-group-assignments',
    imports: [TableModule],
    templateUrl: './group-assignments.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class GroupAssignmentsComponent implements OnInit {
    @ViewChild('roleTemplate', { static: true }) private roleTemplate: TemplateRef<unknown>;
    @ViewChild('scopeTemplate', { static: true }) private scopeTemplate: TemplateRef<unknown>;

    public readonly groupId = input.required<number>();

    private readonly assignmentService = inject(AssignmentService);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly assignments = signal<Assignment[]>([]);
    public readonly totalAssignments = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public readonly roleNames = signal(new Map<number, string>());
    public columns: Column[] = [];

    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        toObservable(this.groupId).pipe(takeUntilDestroyed()).subscribe(() => {
            this.page.set(1);
            this.loadAssignments();
        });
    }


    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadRoleNames();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadAssignments();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadAssignments();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
        this.loadAssignments();
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public roleName(roleId: number): string {
        return this.roleNames().get(roleId) ?? `Scope role ${roleId}`;
    }


    public scopeText(assignment: Assignment): string {
        return describeScope(assignment.scope);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadRoleNames(): void {
        this.loaderService.show();

        this.scopeRoleService.getList({ limit: 0, sort: 'name' }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => this.roleNames.set(new Map(response.results.map(role => [role.public_id, role.name]))),
            error: error => this.toastService.error(error?.error?.message || 'The scope roles could not be loaded.')
        });
    }


    private loadAssignments(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.assignmentService.getList({
            page: this.page(),
            limit: this.limit(),
            sort: sort.name,
            order: sort.order,
            filter: { group_id: this.groupId() }
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => {
                this.assignments.set(response.results);
                this.totalAssignments.set(response.total);
            },
            error: error => {
                this.assignments.set([]);
                this.totalAssignments.set(0);
                this.toastService.error(error?.error?.message || 'The assignments could not be loaded.');
            }
        });
    }


    private buildColumns(): Column[] {
        return [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'Scope role', name: 'role_id', data: 'role_id', sortable: false, template: this.roleTemplate },
            { display: 'Objects', name: 'scope', data: 'scope', sortable: false, template: this.scopeTemplate },
            { display: 'Description', name: 'description', data: 'description', sortable: true }
        ];
    }
}
