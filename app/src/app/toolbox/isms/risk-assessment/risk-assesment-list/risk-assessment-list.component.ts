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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    Input,
    OnChanges,
    OnInit,
    SimpleChanges,
    TemplateRef,
    ViewChild,
    inject
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { finalize } from 'rxjs/operators';
import { NgbActiveModal, NgbModal } from '@ng-bootstrap/ng-bootstrap';

import { LoaderService } from 'src/app/core/services/loader.service';
import { FilterBuilderService } from 'src/app/core/services/filter-builder.service';
import { getTextColorBasedOnBackground } from 'src/app/core/utils/color-utils';
import { CoreDeleteConfirmationModalComponent } from 'src/app/core/components/dialog/delete-dialog/core-delete-confirmation-modal.component';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { Column, Sort, SortDirection } from 'src/app/layout/table/table.types';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';

import { RiskAssessmentService } from '../../services/risk-assessment.service';
import { IsmsValidationService } from '../../services/isms-validation.service';
import { RiskAssessment } from '../../models/risk-assessment.model';
import {
    RiskAssessmentListContext,
    RiskAssessmentListLookups,
    RiskAssessmentListScope,
    RiskAssessmentPageAction
} from '../../models/risk-assessment-list.model';
import {
    ISMS_CONFIGURE_RIGHTS,
    RISK_ASSESSMENT_DUPLICATE_RIGHTS,
    RISK_ASSESSMENT_PAGE_RIGHTS,
    RISK_ASSESSMENT_RIGHTS
} from '../../utils/isms-rights.utils';
import {
    buildRiskAssessmentColumns,
    combineFilters,
    riskAssessmentAddNavigation,
    riskAssessmentListContext,
    riskAssessmentPageCommands,
    riskAssessmentScopeFilter,
    riskColour,
    riskScore,
    toSearchFilter
} from '../../utils/risk-assessment-list.utils';
import { RiskAssessmentListLookupService } from './risk-assessment-list-lookup.service';
import { DuplicateRiskAssessmentModalComponent } from './duplicate-risk-assessment-modal/duplicate-risk-assessment.modal';

const DIALOG_OPTIONS = { size: 'lg', windowClass: 'dg-modal-window', backdropClass: 'dg-modal-window-backdrop' };

@Component({
    selector: 'app-risk-assessment-list',
    templateUrl: './risk-assessment-list.component.html',
    styleUrls: ['./risk-assessment-list.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class RiskAssessmentListComponent implements OnInit, OnChanges {
    private readonly route = inject(ActivatedRoute);
    private readonly router = inject(Router);
    private readonly destroyRef = inject(DestroyRef);
    private readonly riskAssessmentService = inject(RiskAssessmentService);
    private readonly lookupService = inject(RiskAssessmentListLookupService);
    private readonly filterBuilder = inject(FilterBuilderService);
    private readonly ismsValidationService = inject(IsmsValidationService);
    private readonly permissionService = inject(PermissionService);
    private readonly loader = inject(LoaderService);
    private readonly toast = inject(ToastService);
    private readonly modal = inject(NgbModal);
    public readonly activeModal = inject(NgbActiveModal);

    @Input() riskId?: number;
    @Input() objectId?: number;
    @Input() groupId?: number;
    @Input() assessmentIds: number[] = null;
    @Input() fromReport = false;
    @Input() riskSummaryLine: string = '';
    @Input() objectGroupName: string = '';

    public readonly viewRights = [RISK_ASSESSMENT_RIGHTS.view, ...RISK_ASSESSMENT_PAGE_RIGHTS];
    public readonly addRights = [RISK_ASSESSMENT_RIGHTS.add, ...RISK_ASSESSMENT_PAGE_RIGHTS];
    public readonly editRights = [RISK_ASSESSMENT_RIGHTS.edit, ...RISK_ASSESSMENT_PAGE_RIGHTS];
    public readonly duplicateRights = [...RISK_ASSESSMENT_DUPLICATE_RIGHTS];
    public readonly deleteRights = [RISK_ASSESSMENT_RIGHTS.delete];
    public readonly canConfigureIsms = this.permissionService.canAccessAny(ISMS_CONFIGURE_RIGHTS);

    @ViewChild('actionTpl', { static: true }) actionTpl!: TemplateRef<unknown>;
    @ViewChild('riskTpl', { static: true }) riskTpl!: TemplateRef<unknown>;
    @ViewChild('beforeTpl', { static: true }) beforeTpl!: TemplateRef<unknown>;
    @ViewChild('afterTpl', { static: true }) afterTpl!: TemplateRef<unknown>;
    @ViewChild('implTpl', { static: true }) implTpl!: TemplateRef<unknown>;
    @ViewChild('respTpl', { static: true }) respTpl!: TemplateRef<unknown>;
    @ViewChild('addButtonTemplate', { static: true }) addButtonTemplate: TemplateRef<unknown>;

    public rows: RiskAssessment[] = [];
    public total = 0;
    public page = 1;
    public limit = 10;
    public sort: Sort = { name: 'public_id', order: SortDirection.ASCENDING };
    public loading = false;
    public readonly isLoading$ = this.loader.isLoading$;
    public filter = '';
    public configurationIsValid = false;

    public columns: Column[] = [];
    public initialVisibleColumns: string[] = [];

    private lookups: RiskAssessmentListLookups = {
        implementationStates: new Map(),
        riskMatrix: [],
        riskClasses: new Map()
    };

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.ismsValidationService.checkConfigSilently().subscribe({
            next: isValid => {
                this.configurationIsValid = isValid;
                if (!isValid) {
                    return;
                }

                this.readScopeFromRoute();
                this.columns = buildRiskAssessmentColumns({
                    risk: this.riskTpl,
                    before: this.beforeTpl,
                    after: this.afterTpl,
                    implementation: this.implTpl,
                    responsible: this.respTpl,
                    actions: this.actionTpl
                });
                this.initialVisibleColumns = this.columns.filter(column => !column.hidden).map(column => column.name);
                this.loadLookups();
            },
            error: err => this.toast.error(err?.error?.message)
        });
    }


    public ngOnChanges(changes: SimpleChanges): void {
        if (changes['riskId'] || changes['objectId'] || changes['groupId']) {
            this.page = 1;
            this.loadRows();
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onPageChange(page: number): void {
        this.page = page;
        this.loadRows();
    }


    public onPageSizeChange(limit: number): void {
        this.limit = limit;
        this.page = 1;
        this.loadRows();
    }


    public onSortChange(sort: Sort): void {
        this.sort = sort;
        this.loadRows();
    }


    public onSearchChange(search: string): void {
        this.filter = search.trim();
        this.page = 1;
        this.loadRows();
    }


    public onView(row: RiskAssessment): void {
        this.openAssessmentPage('view', row);
    }


    public onEdit(row: RiskAssessment): void {
        this.openAssessmentPage('edit', row);
    }


    public onDuplicate(row: RiskAssessment): void {
        const ref = this.modal.open(DuplicateRiskAssessmentModalComponent, DIALOG_OPTIONS);
        ref.componentInstance.ctx = this.context;
        ref.componentInstance.item = row;
        ref.componentInstance.objectSummaryLine = row.naming?.object_id_name ?? '';
        ref.componentInstance.objectGroupName = this.objectGroupName ?? '';
        ref.componentInstance.riskSummaryLine = this.riskSummaryLine ?? '';

        ref.result.then(() => this.loadRows()).catch(() => undefined);
    }


    public onDelete(row: RiskAssessment): void {
        const ref = this.modal.open(CoreDeleteConfirmationModalComponent, DIALOG_OPTIONS);
        ref.componentInstance.title = 'Delete Risk-Assessment';
        ref.componentInstance.item = row;
        ref.componentInstance.itemType = 'Risk-Assessment';
        ref.componentInstance.itemName = `#${row.public_id}`;

        ref.result.then(result => {
            if (result !== 'confirmed') {
                return;
            }

            this.loader.show();
            this.riskAssessmentService.deleteRiskAssessment(row.public_id)
                .pipe(finalize(() => this.loader.hide()))
                .subscribe({
                    next: () => {
                        this.toast.success('Deleted');
                        this.loadRows();
                    },
                    error: err => this.toast.error(err?.error?.message)
                });
        }).catch(() => undefined);
    }


    public onAddAssessment(): void {
        const { commands, state } = riskAssessmentAddNavigation(this.scope, this.riskSummaryLine, this.objectGroupName);
        this.router.navigate(commands, { state });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public riskName(row: RiskAssessment): string {
        return row.naming?.risk_id_name || '–';
    }


    public implState(id: number): string {
        return this.lookups.implementationStates.get(id) ?? '';
    }


    public responsible(row: RiskAssessment): string {
        return row.naming?.responsible_persons_id_names || '–';
    }


    public riskBeforeColour(row: RiskAssessment): string {
        return riskColour(this.lookups, row.risk_calculation_before);
    }


    public riskAfterColour(row: RiskAssessment): string {
        return riskColour(this.lookups, row.risk_calculation_after);
    }


    public riskBeforeValue(row: RiskAssessment): number {
        return riskScore(row.risk_calculation_before);
    }


    public riskAfterValue(row: RiskAssessment): number {
        return riskScore(row.risk_calculation_after);
    }


    /** A group's assessments are only changed from the group itself, not from its member objects. */
    public isEditable(item: RiskAssessment): boolean {
        if (this.groupId || this.riskId) {
            return true;
        }

        return item?.object_id_ref_type !== 'OBJECT_GROUP' && this.objectId !== undefined;
    }


    public showInheritedBadge(item: RiskAssessment): boolean {
        return item?.object_id_ref_type === 'OBJECT_GROUP' && !this.groupId && this.objectId !== undefined;
    }


    public getTextColor(color: string): string {
        return getTextColorBasedOnBackground(color);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private get scope(): RiskAssessmentListScope {
        return {
            riskId: this.riskId,
            objectId: this.objectId,
            groupId: this.groupId,
            assessmentIds: this.assessmentIds
        };
    }


    private get context(): RiskAssessmentListContext {
        return riskAssessmentListContext(this.scope);
    }


    private readScopeFromRoute(): void {
        const params = this.route.snapshot.paramMap;
        this.riskId ??= params.get('riskId') ? Number(params.get('riskId')) : undefined;
        this.objectId ??= params.get('objectId') ? Number(params.get('objectId')) : undefined;
        this.groupId ??= params.get('groupId') ? Number(params.get('groupId')) : undefined;
    }


    private loadLookups(): void {
        this.loader.show();
        this.loading = true;

        this.lookupService.loadLookups()
            .pipe(
                finalize(() => {
                    this.loader.hide();
                    this.loading = false;
                }),
                takeUntilDestroyed(this.destroyRef)
            )
            .subscribe(lookups => {
                this.lookups = lookups;
                this.loadRows();
            });
    }


    private loadRows(): void {
        this.loader.show();
        this.loading = true;

        const searchFilter = this.filter.length
            ? toSearchFilter(this.filterBuilder.buildFilter(this.filter, [
                { name: 'naming.risk_id_name' },
                { name: 'naming.object_id_name' },
                { name: 'naming.responsible_persons_id_names' },
                { name: 'public_id' }
            ]))
            : {};

        this.riskAssessmentService.getRiskAssessments({
            filter: combineFilters(riskAssessmentScopeFilter(this.scope), searchFilter),
            page: this.page,
            limit: this.limit,
            sort: this.sort.name,
            order: this.sort.order
        })
            .pipe(finalize(() => {
                this.loader.hide();
                this.loading = false;
            }))
            .subscribe({
                next: res => {
                    this.rows = res.results;
                    this.total = res.total;
                },
                error: err => this.toast.error(err?.error?.message)
            });
    }


    private openAssessmentPage(action: RiskAssessmentPageAction, row: RiskAssessment): void {
        const fromReport = this.context === 'REPORT';

        this.activeModal.dismiss();
        this.router.navigate(
            riskAssessmentPageCommands(this.context, this.scope, action, row.public_id),
            { state: fromReport ? { riskAssessment: row, fromReport } : { riskAssessment: row } }
        );
    }
}
