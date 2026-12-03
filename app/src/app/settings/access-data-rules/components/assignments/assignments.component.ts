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
import { Observable, Subscription, finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { OPENS_TYPES_ACKNOWLEDGE_LABEL } from '../../models/access-delete.model';
import {
    ASSIGNMENT_DELEGATE_RIGHT,
    ASSIGNMENT_EDIT_RIGHT,
    SCOPE_ROLE_EDIT_RIGHT
} from '../../models/access-rights.model';
import {
    ASSIGNMENT_DELETE_CONFIRM_WORD,
    Assignment,
    AssignmentDialogOptions,
    AssignmentGroupOption
} from '../../models/assignment.model';
import { AccessDeleteConfirmService } from '../../services/access-delete-confirm.service';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { AssignmentDialogService } from '../../services/assignment-dialog.service';
import { AssignmentService } from '../../services/assignment.service';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { describeTypes, opensTypesMessage } from '../../utils/access-types.utils';
import { describeScope } from '../../utils/scope-condition.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'public_id', order: SortDirection.ASCENDING };
const OPTIONS_ERROR = 'The user groups and scope roles could not be loaded.';

@Component({
    selector: 'app-assignments',
    imports: [AsyncPipe, CoreModule, TableModule],
    templateUrl: './assignments.component.html',
    styleUrls: ['./assignments.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentsComponent implements OnInit {
    @ViewChild('groupTemplate', { static: true }) private groupTemplate: TemplateRef<unknown>;
    @ViewChild('roleTemplate', { static: true }) private roleTemplate: TemplateRef<unknown>;
    @ViewChild('scopeTemplate', { static: true }) private scopeTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly assignmentService = inject(AssignmentService);
    private readonly dialogService = inject(AssignmentDialogService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly deleteConfirmService = inject(AccessDeleteConfirmService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEditAll = this.hasRight(ASSIGNMENT_EDIT_RIGHT);
    /** A delegate writes only assignments whose role lies within their own access; the backend enforces it. */
    public readonly isDelegate = !this.canEditAll && this.hasRight(ASSIGNMENT_DELEGATE_RIGHT);
    public readonly canEdit = this.canEditAll || this.isDelegate;

    public readonly assignments = signal<Assignment[]>([]);
    public readonly totalAssignments = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public readonly groupOptions = signal<AssignmentGroupOption[]>([]);
    public readonly groupLabels = signal(new Map<number, string>());
    public readonly roleNames = signal(new Map<number, string>());
    /** Null when every role may be handed out. */
    public readonly reachableRoleIds = signal<ReadonlySet<number> | null>(this.isDelegate ? new Set() : null);
    public columns: Column[] = [];

    private dialogOptions$: Observable<AssignmentDialogOptions>;
    private typeLabels = new Map<number, string>();
    private groupFilter: number | null = null;
    private search = '';
    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadOptions();
        this.loadAssignments();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onGroupFilterChange(group: { public_id: number } | null): void {
        this.groupFilter = group?.public_id ?? null;
        this.page.set(1);
        this.loadAssignments();
    }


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


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadAssignments();
    }


    public onAdd(): void {
        this.withDialogOptions(options => this.openAssignment(null, options));
    }


    /** A new scope role may come with the saved rule, so the role names are loaded again. */
    public onOpenWizard(): void {
        this.withDialogOptions(options => {
            const permissions = {
                canSave: this.canEdit,
                canCreateRole: this.canEditAll && this.hasRight(SCOPE_ROLE_EDIT_RIGHT)
            };

            this.dialogService.openRuleWizard(options, permissions).then(saved => {
                if (saved) {
                    this.loadOptions();
                    this.loadAssignments();
                }
            });
        });
    }


    public onEdit(assignment: Assignment): void {
        this.withDialogOptions(options => this.openAssignment(assignment, options));
    }


    public onExplain(assignment: Assignment): void {
        this.dialogService.openExplain(assignment, this.describe(assignment), this.typeLabels);
    }


    public onDelete(assignment: Assignment): void {
        this.loaderService.show();

        this.assignmentService.getUsage(assignment.public_id).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: usage => {
                if (usage.locked_type_ids.length) {
                    this.showDeleteBlocked(assignment, usage.locked_type_ids);
                } else {
                    this.confirmDelete(assignment, usage.opened_type_ids);
                }
            },
            error: error => {
                this.toastService.error(error?.error?.message || 'The assignment could not be checked.');

                if (error?.status === 404) {
                    this.loadAssignments();
                }
            }
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public groupLabel(groupId: number): string {
        return this.groupLabels().get(groupId) ?? `Group ${groupId}`;
    }


    public roleName(roleId: number): string {
        return this.roleNames().get(roleId) ?? `Scope role ${roleId}`;
    }


    public scopeText(assignment: Assignment): string {
        return describeScope(assignment.scope);
    }


    public canWrite(assignment: Assignment): boolean {
        const reachable = this.reachableRoleIds();

        return this.canEdit && (reachable === null || reachable.has(assignment.role_id));
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.dialogOptions$ = this.dialogService.loadOptions(this.isDelegate);
        this.withDialogOptions(options => this.applyOptions(options));
    }


    /** Waits for the groups and roles, so a dialog never opens with empty selects. */
    private withDialogOptions(next: (options: AssignmentDialogOptions) => void): void {
        this.loaderService.show();

        this.dialogOptions$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next,
            error: error => this.toastService.error(error?.error?.message || OPTIONS_ERROR)
        });
    }


    private applyOptions({ groups, allScopeRoles, scopeRoles, typeOptions }: AssignmentDialogOptions): void {
        this.groupOptions.set(groups);
        this.groupLabels.set(new Map(groups.map(group => [group.public_id, group.label])));
        this.roleNames.set(new Map(allScopeRoles.map(role => [role.public_id, role.name])));
        this.reachableRoleIds.set(this.isDelegate ? new Set(scopeRoles.map(role => role.public_id)) : null);
        this.typeLabels = new Map(typeOptions.map(type => [type.public_id, type.label]));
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
            search: this.search,
            filter: this.groupFilter === null ? undefined : { group_id: this.groupFilter }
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


    private openAssignment(assignment: Assignment | null, options: AssignmentDialogOptions): void {
        this.dialogService.openAssignment(assignment, options, this.canEditAll).then(saved => {
            if (saved) {
                this.loadAssignments();
            }
        });
    }


    private showDeleteBlocked(assignment: Assignment, lockedTypeIds: number[]): void {
        const message = `Without "${this.describe(assignment)}" no user group could view these Types, `
            + 'not even the administrators. Give another group a role that views them first.';

        this.dialogService.openDeleteBlocked(message, lockedTypeIds.map(typeId => describeTypes([typeId], this.typeLabels)));
    }


    private confirmDelete(assignment: Assignment, openedTypeIds: number[]): void {
        const opensTypes = openedTypeIds.length > 0;

        this.deleteConfirmService.confirm({
            title: 'Delete assignment',
            itemType: 'assignment',
            itemName: this.describe(assignment),
            warningTitle: opensTypes ? 'Opens Types:' : undefined,
            warningMessage: opensTypes ? opensTypesMessage(openedTypeIds, this.typeLabels) : undefined,
            acknowledgeLabel: opensTypes ? OPENS_TYPES_ACKNOWLEDGE_LABEL : undefined,
            confirmText: ASSIGNMENT_DELETE_CONFIRM_WORD
        }).then(confirmation => {
            if (confirmation) {
                this.deleteAssignment(assignment, opensTypes, confirmation.confirm, confirmation.comment);
            }
        });
    }


    /** A delete confirmed as opening Types sends unrestrict; any other still gets the backend's own check. */
    private deleteAssignment(assignment: Assignment, unrestrict: boolean, confirm: string, comment: string): void {
        this.loaderService.show();

        const request$ = unrestrict
            ? this.assignmentService.deleteAssignment(assignment.public_id, confirm, true, comment)
            : this.safeguardService.withUnrestrictConfirm(
                confirmed => this.assignmentService.deleteAssignment(assignment.public_id, confirm, confirmed, comment),
                this.typeLabels
            );

        request$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: deleted => {
                if (!deleted) {
                    return;
                }

                this.toastService.success(`Assignment "${this.describe(assignment)}" was deleted.`);

                if (this.assignments().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadAssignments();
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The assignment could not be deleted.'))
        });
    }


    private hasRight(right: string): boolean {
        return this.permissionService.hasRight(right) || this.permissionService.hasExtendedRight(right);
    }


    private describe(assignment: Assignment): string {
        return `${this.groupLabel(assignment.group_id)} - ${this.roleName(assignment.role_id)}`;
    }


    private buildColumns(): Column[] {
        return [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'User group', name: 'group_id', data: 'group_id', sortable: false, template: this.groupTemplate },
            { display: 'Scope role', name: 'role_id', data: 'role_id', sortable: false, template: this.roleTemplate },
            { display: 'Objects', name: 'scope', data: 'scope', sortable: false, template: this.scopeTemplate },
            { display: 'Description', name: 'description', data: 'description', sortable: true },
            {
                display: 'Actions',
                name: 'actions',
                data: 'public_id',
                template: this.actionsTemplate,
                sortable: false,
                fixed: true,
                style: { width: this.canEdit ? '130px' : '90px', 'text-align': 'center' }
            }
        ];
    }
}
