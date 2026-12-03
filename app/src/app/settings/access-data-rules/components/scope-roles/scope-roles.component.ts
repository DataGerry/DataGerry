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
import { Observable, Subscription, catchError, finalize, forkJoin, map, of, shareReplay, tap } from 'rxjs';

import { ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { CoreModule } from 'src/app/core/core.module';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { SCOPE_ROLE_EDIT_RIGHT } from '../../models/access-rights.model';
import { OPENS_TYPES_ACKNOWLEDGE_LABEL } from '../../models/access-delete.model';
import { Assignment } from '../../models/assignment.model';
import { AllTypes, ScopeRole, ScopeRoleDialogOptions, ScopeRoleUsage } from '../../models/scope-role.model';
import { AccessDeleteConfirmService } from '../../services/access-delete-confirm.service';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { FieldClassService } from '../../services/field-class.service';
import { RuleWizardLauncherService } from '../../services/rule-wizard-launcher.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { describeTypes, opensTypesMessage } from '../../utils/access-types.utils';
import { isAllTypes } from '../../utils/scope-role.utils';
import { DeleteBlockedModalComponent } from '../delete-blocked-modal/delete-blocked-modal.component';
import { ScopeRoleModalComponent } from '../scope-role-modal/scope-role-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'public_id', order: SortDirection.ASCENDING };
const MODAL_OPTIONS = { size: 'lg' as const, windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

@Component({
    selector: 'app-scope-roles',
    imports: [AsyncPipe, CoreModule, TableModule],
    templateUrl: './scope-roles.component.html',
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeRolesComponent implements OnInit {
    @ViewChild('typesTemplate', { static: true }) private typesTemplate: TemplateRef<unknown>;
    @ViewChild('operationsTemplate', { static: true }) private operationsTemplate: TemplateRef<unknown>;
    @ViewChild('fieldClassesTemplate', { static: true }) private fieldClassesTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly typeService = inject(TypeService);
    private readonly groupService = inject(GroupService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly deleteConfirmService = inject(AccessDeleteConfirmService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly modalService = inject(NgbModal);
    private readonly wizardLauncher = inject(RuleWizardLauncherService);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEdit = this.permissionService.hasRight(SCOPE_ROLE_EDIT_RIGHT)
        || this.permissionService.hasExtendedRight(SCOPE_ROLE_EDIT_RIGHT);

    public readonly scopeRoles = signal<ScopeRole[]>([]);
    public readonly totalScopeRoles = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public readonly typeLabels = signal(new Map<number, string>());
    public readonly fieldClassLabels = signal(new Map<string, string>());
    public columns: Column[] = [];

    private dialogOptions$: Observable<ScopeRoleDialogOptions>;
    private search = '';
    private groupLabels: ReadonlyMap<number, string> | null = null;
    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadOptions();
        this.loadScopeRoles();

        this.wizardLauncher.saved$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.loadScopeRoles());
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadScopeRoles();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadScopeRoles();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
        this.loadScopeRoles();
    }


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadScopeRoles();
    }


    public onAdd(): void {
        this.openScopeRoleModal(null);
    }


    public onEdit(scopeRole: ScopeRole): void {
        this.openScopeRoleModal(scopeRole);
    }


    public onDelete(scopeRole: ScopeRole): void {
        this.loaderService.show();

        forkJoin({
            usage: this.scopeRoleService.getUsage(scopeRole.public_id),
            groupLabels: this.loadGroupLabels()
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ usage, groupLabels }) => {
                if (usage.locked_type_ids.length) {
                    this.showDeleteBlocked(scopeRole, usage.locked_type_ids);
                } else {
                    this.confirmDelete(scopeRole, usage, groupLabels);
                }
            },
            error: error => {
                this.toastService.error(error?.error?.message || 'The scope role could not be checked.');

                if (error?.status === 404) {
                    this.loadScopeRoles();
                }
            }
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public isAllTypes(types: number[] | AllTypes): boolean {
        return isAllTypes(types);
    }


    public describeTypes(typeIds: number[]): string {
        const labels = this.typeLabels();

        return typeIds.map(typeId => labels.get(typeId) ?? `Type ${typeId}`).join(', ');
    }


    public describeOperations(operations: AccessOperation[]): string {
        return operations.map(operation => ACCESS_OPERATION_LABELS[operation]).join(', ');
    }


    public describeFieldClasses(names: string[]): string {
        const labels = this.fieldClassLabels();

        return names.map(name => labels.get(name) ?? name).join(', ');
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.dialogOptions$ = forkJoin({
            types: this.typeService.getTypes({
                filter: undefined,
                projection: { public_id: 1, label: 1 },
                limit: 0,
                sort: 'label',
                order: 1,
                page: 1
            }),
            fieldClasses: this.fieldClassService.getList({ limit: 0, sort: 'label' })
        }).pipe(
            map(({ types, fieldClasses }) => ({
                typeOptions: (types?.results ?? []).map(type => ({ public_id: type.public_id, label: type.label })),
                fieldClasses: fieldClasses.results
            })),
            shareReplay({ bufferSize: 1, refCount: false })
        );

        this.loaderService.show();

        this.dialogOptions$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ typeOptions, fieldClasses }) => {
                this.typeLabels.set(new Map(typeOptions.map(option => [option.public_id, option.label])));
                this.fieldClassLabels.set(new Map(fieldClasses.map(fieldClass => [fieldClass.name, fieldClass.label])));
            },
            error: error => this.toastService.error(error?.error?.message || 'The Types and field classes could not be loaded.')
        });
    }


    private loadScopeRoles(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.scopeRoleService.getList({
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
                this.scopeRoles.set(response.results);
                this.totalScopeRoles.set(response.total);
            },
            error: error => {
                this.scopeRoles.set([]);
                this.totalScopeRoles.set(0);
                this.toastService.error(error?.error?.message || 'The scope roles could not be loaded.');
            }
        });
    }


    /** Waits for the Types and field classes so the dialog never opens with empty selects. */
    private openScopeRoleModal(scopeRole: ScopeRole | null): void {
        this.loaderService.show();

        this.dialogOptions$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: options => this.showScopeRoleModal(scopeRole, options),
            error: error => this.toastService.error(error?.error?.message || 'The Types and field classes could not be loaded.')
        });
    }


    private showScopeRoleModal(scopeRole: ScopeRole | null, options: ScopeRoleDialogOptions): void {
        const modalRef = this.modalService.open(
            ScopeRoleModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, size: 'xl', ariaLabelledBy: 'scope-role-modal-title' })
        );
        const instance: ScopeRoleModalComponent = modalRef.componentInstance;

        instance.scopeRole = scopeRole;
        instance.typeOptions = options.typeOptions;
        instance.fieldClasses = options.fieldClasses;

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadScopeRoles();
            }
        }, () => undefined);
    }


    private showDeleteBlocked(scopeRole: ScopeRole, lockedTypeIds: number[]): void {
        const modalRef = this.modalService.open(
            DeleteBlockedModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'delete-blocked-title' })
        );
        const instance: DeleteBlockedModalComponent = modalRef.componentInstance;

        instance.eyebrow = 'Scope role';
        instance.title = 'Scope role cannot be deleted';
        instance.message = `Without the assignments of "${scopeRole.name}" no user group could view these Types, `
            + 'not even the administrators. Give another group a role that views them first.';
        instance.items = lockedTypeIds.map(typeId => describeTypes([typeId], this.typeLabels()));

        modalRef.result.catch(() => undefined);
    }


    /** Names the user groups in the delete dialog; kept once loaded, by id when the load fails. */
    private loadGroupLabels(): Observable<ReadonlyMap<number, string>> {
        if (this.groupLabels) {
            return of(this.groupLabels);
        }

        return this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }).pipe(
            map(response => new Map((response?.results ?? []).map(group => [group.public_id, group.label]))),
            tap(labels => this.groupLabels = labels),
            catchError(() => of(new Map<number, string>()))
        );
    }


    /** The backend deletes the assignments granting the role along with it. */
    private confirmDelete(
        scopeRole: ScopeRole,
        usage: ScopeRoleUsage,
        groupLabels: ReadonlyMap<number, string>
    ): void {
        const opensTypes = usage.opened_type_ids.length > 0;
        const describeAssignment = (assignment: Assignment) => {
            const group = groupLabels.get(assignment.group_id) ?? `Group ${assignment.group_id}`;
            const name = `${group} - ${scopeRole.name}`;

            return assignment.description ? `${name}: ${assignment.description}` : name;
        };

        this.deleteConfirmService.confirm({
            title: 'Delete scope role',
            itemType: 'scope role',
            itemName: scopeRole.name,
            warningTitle: opensTypes ? 'Opens Types:' : undefined,
            warningMessage: opensTypes ? opensTypesMessage(usage.opened_type_ids, this.typeLabels()) : undefined,
            acknowledgeLabel: opensTypes ? OPENS_TYPES_ACKNOWLEDGE_LABEL : undefined,
            consequencesTitle: 'These assignments are deleted with it',
            consequences: usage.assignments.map(describeAssignment),
            confirmText: scopeRole.name
        }).then(confirmation => {
            if (confirmation) {
                this.deleteScopeRole(scopeRole, opensTypes, confirmation.confirm, confirmation.comment);
            }
        });
    }


    /** A delete confirmed as opening Types sends unrestrict; any other still gets the backend's own check. */
    private deleteScopeRole(scopeRole: ScopeRole, unrestrict: boolean, confirm: string, comment: string): void {
        this.loaderService.show();

        const request$ = unrestrict
            ? this.scopeRoleService.deleteScopeRole(scopeRole.public_id, confirm, true, comment)
            : this.safeguardService.withUnrestrictConfirm(
                confirmed => this.scopeRoleService.deleteScopeRole(scopeRole.public_id, confirm, confirmed, comment),
                this.typeLabels()
            );

        request$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: deleted => {
                if (!deleted) {
                    return;
                }

                this.toastService.success(`Scope role "${scopeRole.name}" was deleted.`);

                if (this.scopeRoles().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadScopeRoles();
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The scope role could not be deleted.'))
        });
    }


    private buildColumns(): Column[] {
        const columns: Column[] = [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'Name', name: 'name', data: 'name', sortable: true },
            { display: 'Types', name: 'types', data: 'types', sortable: false, template: this.typesTemplate },
            {
                display: 'Operations',
                name: 'operations',
                data: 'operations',
                sortable: false,
                template: this.operationsTemplate
            },
            {
                display: 'Regular fields',
                name: 'write_regular_fields',
                data: 'write_regular_fields',
                sortable: true,
                render: (writeRegularFields: boolean) => writeRegularFields ? 'Yes' : 'No'
            },
            {
                display: 'Field classes',
                name: 'field_classes',
                data: 'field_classes',
                sortable: false,
                template: this.fieldClassesTemplate
            }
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
