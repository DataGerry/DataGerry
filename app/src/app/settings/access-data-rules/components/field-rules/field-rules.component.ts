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
import { Observable, Subscription, catchError, finalize, forkJoin, map, of, shareReplay } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { TableModule } from 'src/app/layout/table/table.module';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { FIELD_RULE_EDIT_RIGHT } from '../../models/access-rights.model';
import { FieldRule, FieldRuleGroupOption, FieldRuleTabOptions, FieldRuleTypeField } from '../../models/field-rule.model';
import { AllTypes } from '../../models/scope-role.model';
import { AccessDeleteConfirmService } from '../../services/access-delete-confirm.service';
import { FieldClassService } from '../../services/field-class.service';
import { FieldProtectionService } from '../../services/field-protection.service';
import { FieldRuleService } from '../../services/field-rule.service';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { choiceOptionsByField, describeSet, describeTrigger } from '../../utils/field-rule.utils';
import { isAllTypes } from '../../utils/scope-role.utils';
import { FieldRuleModalComponent } from '../field-rule-modal/field-rule-modal.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const DEFAULT_SORT: Sort = { name: 'public_id', order: SortDirection.ASCENDING };
const MODAL_OPTIONS = { size: 'xl' as const, windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

@Component({
    selector: 'app-field-rules',
    imports: [AsyncPipe, CoreModule, TableModule],
    templateUrl: './field-rules.component.html',
    styleUrls: ['./field-rules.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldRulesComponent implements OnInit {
    @ViewChild('typesTemplate', { static: true }) private typesTemplate: TemplateRef<unknown>;
    @ViewChild('triggerTemplate', { static: true }) private triggerTemplate: TemplateRef<unknown>;
    @ViewChild('setTemplate', { static: true }) private setTemplate: TemplateRef<unknown>;
    @ViewChild('activeTemplate', { static: true }) private activeTemplate: TemplateRef<unknown>;
    @ViewChild('actionsTemplate', { static: true }) private actionsTemplate: TemplateRef<unknown>;

    private readonly fieldRuleService = inject(FieldRuleService);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly fieldProtectionService = inject(FieldProtectionService);
    private readonly typeService = inject(TypeService);
    private readonly groupService = inject(GroupService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly permissionService = inject(PermissionService);
    private readonly deleteConfirmService = inject(AccessDeleteConfirmService);
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isLoading$ = this.loaderService.isLoading$;
    public readonly canEdit = this.permissionService.hasRight(FIELD_RULE_EDIT_RIGHT)
        || this.permissionService.hasExtendedRight(FIELD_RULE_EDIT_RIGHT);

    public readonly fieldRules = signal<FieldRule[]>([]);
    public readonly totalFieldRules = signal(0);
    public readonly loading = signal(false);
    public readonly page = signal(1);
    public readonly limit = signal(10);
    public readonly sort = signal<Sort>(DEFAULT_SORT);
    public readonly groupOptions = signal<FieldRuleGroupOption[]>([]);
    public readonly typeLabels = signal(new Map<number, string>());
    public readonly fieldLabels = signal(new Map<string, string>());
    public readonly classLabels = signal(new Map<string, string>());
    public columns: Column[] = [];

    private options$: Observable<FieldRuleTabOptions>;
    private groupFilter: number | null = null;
    private search = '';
    private listSubscription?: Subscription;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.columns = this.buildColumns();
        this.loadOptions();
        this.loadFieldRules();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onGroupFilterChange(group: { public_id: number } | null): void {
        this.groupFilter = group?.public_id ?? null;
        this.page.set(1);
        this.loadFieldRules();
    }


    public onPageChange(page: number): void {
        this.page.set(page);
        this.loadFieldRules();
    }


    public onPageSizeChange(limit: number): void {
        this.limit.set(limit);
        this.page.set(1);
        this.loadFieldRules();
    }


    public onSortChange(sort: Sort): void {
        this.sort.set(sort.order === SortDirection.NONE ? DEFAULT_SORT : sort);
        this.loadFieldRules();
    }


    public onSearchChange(search: string): void {
        this.search = search ?? '';
        this.page.set(1);
        this.loadFieldRules();
    }


    public onAdd(): void {
        this.openFieldRuleModal(null);
    }


    /** Opens the rule to edit, or read-only for a viewer. */
    public onOpen(fieldRule: FieldRule): void {
        this.openFieldRuleModal(fieldRule);
    }


    public onDelete(fieldRule: FieldRule): void {
        this.deleteConfirmService.confirm({
            title: 'Delete Field Rule',
            itemType: 'Field Rule',
            itemName: fieldRule.name
        }).then(confirmation => {
            if (confirmation) {
                this.deleteFieldRule(fieldRule, confirmation.comment);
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


    public describeWhen(fieldRule: FieldRule): string {
        return describeTrigger(fieldRule.when, this.fieldLabels(), this.classLabels());
    }


    public describeUnless(fieldRule: FieldRule): string {
        return describeTrigger(fieldRule.unless, this.fieldLabels(), this.classLabels());
    }


    public describeSet(fieldRule: FieldRule): string[] {
        return describeSet(fieldRule.set, this.fieldLabels());
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.options$ = forkJoin({
            types: this.typeService.getTypes({
                filter: undefined,
                projection: { public_id: 1, label: 1, fields: 1 },
                limit: 0,
                sort: 'label',
                order: 1,
                page: 1
            }),
            groups: this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }),
            fieldClasses: this.fieldClassService.getList({ limit: 0, sort: 'label' }),
            fieldRows: this.fieldProtectionService.getRows()
        }).pipe(
            map(({ types, groups, fieldClasses, fieldRows }) => ({
                typeOptions: (types?.results ?? []).map(type => ({ public_id: type.public_id, label: type.label })),
                groups: (groups?.results ?? []).map(group => ({ public_id: group.public_id, label: group.label })),
                fieldClasses: fieldClasses.results,
                fieldRows,
                fieldChoices: choiceOptionsByField(
                    (types?.results ?? []).flatMap(type => (type.fields ?? []) as FieldRuleTypeField[])
                )
            })),
            shareReplay({ bufferSize: 1, refCount: false })
        );

        this.loaderService.show();

        this.options$.pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: options => this.applyOptions(options),
            error: error => this.toastService.error(
                error?.error?.message || 'The Types, user groups and fields could not be loaded.'
            )
        });
    }


    private applyOptions({ typeOptions, groups, fieldClasses, fieldRows }: FieldRuleTabOptions): void {
        this.groupOptions.set(groups);
        this.typeLabels.set(new Map(typeOptions.map(type => [type.public_id, type.label])));
        this.classLabels.set(new Map(fieldClasses.map(fieldClass => [fieldClass.name, fieldClass.label])));
        this.fieldLabels.set(new Map(fieldRows.map(row => [row.name, row.label])));
    }


    private loadFieldRules(): void {
        this.listSubscription?.unsubscribe();
        this.loading.set(true);
        this.loaderService.show();

        const sort = this.sort();

        this.listSubscription = this.fieldRuleService.getList({
            page: this.page(),
            limit: this.limit(),
            sort: sort.name,
            order: sort.order,
            search: this.search,
            groupId: this.groupFilter
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.loading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: response => {
                this.fieldRules.set(response.results);
                this.totalFieldRules.set(response.total);
            },
            error: error => {
                this.fieldRules.set([]);
                this.totalFieldRules.set(0);
                this.toastService.error(error?.error?.message || 'The Field Rules could not be loaded.');
            }
        });
    }


    /** Waits for the Types and fields so the editor never opens with empty selects. */
    private openFieldRuleModal(fieldRule: FieldRule | null): void {
        this.loaderService.show();

        this.options$.pipe(
            catchError(error => {
                this.toastService.error(error?.error?.message || 'The Types, user groups and fields could not be loaded.');
                return of(null);
            }),
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe(options => {
            if (options) {
                this.showFieldRuleModal(fieldRule, options);
            }
        });
    }


    private showFieldRuleModal(fieldRule: FieldRule | null, options: FieldRuleTabOptions): void {
        const modalRef = this.modalService.open(
            FieldRuleModalComponent,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy: 'field-rule-modal-title' })
        );
        const instance: FieldRuleModalComponent = modalRef.componentInstance;

        instance.fieldRule = fieldRule;
        instance.readOnly = !this.canEdit;
        instance.typeOptions = options.typeOptions;
        instance.fieldClasses = options.fieldClasses;
        instance.fieldRows = options.fieldRows;
        instance.fieldChoices = options.fieldChoices;

        modalRef.result.then(result => {
            if (result === 'saved') {
                this.loadFieldRules();
            }
        }, () => undefined);
    }


    private deleteFieldRule(fieldRule: FieldRule, comment: string): void {
        this.loaderService.show();

        this.fieldRuleService.deleteFieldRule(fieldRule.public_id, comment).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: () => {
                this.toastService.success(`Field Rule "${fieldRule.name}" was deleted.`);

                if (this.fieldRules().length === 1 && this.page() > 1) {
                    this.page.update(page => page - 1);
                }

                this.loadFieldRules();
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The Field Rule could not be deleted.'))
        });
    }


    private buildColumns(): Column[] {
        const columns: Column[] = [
            { display: 'Public ID', name: 'public_id', data: 'public_id', sortable: true, style: { width: '120px' } },
            { display: 'Name', name: 'name', data: 'name', sortable: true },
            { display: 'Description', name: 'description', data: 'description', sortable: false },
            { display: 'Types', name: 'types', data: 'types', sortable: false, template: this.typesTemplate },
            { display: 'Trigger', name: 'when', data: 'when', sortable: false, template: this.triggerTemplate },
            { display: 'Sets', name: 'set', data: 'set', sortable: false, template: this.setTemplate },
            {
                display: 'Active',
                name: 'active',
                data: 'active',
                sortable: true,
                template: this.activeTemplate,
                style: { width: '100px' }
            }
        ];

        columns.push({
            display: 'Actions',
            name: 'actions',
            data: 'public_id',
            template: this.actionsTemplate,
            sortable: false,
            fixed: true,
            style: { width: this.canEdit ? '100px' : '80px', 'text-align': 'center' }
        });

        return columns;
    }
}
