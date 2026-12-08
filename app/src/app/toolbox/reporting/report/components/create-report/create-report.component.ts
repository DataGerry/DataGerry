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
import { Component, inject, OnInit, OnDestroy, ChangeDetectionStrategy } from '@angular/core';
import { FormBuilder, FormGroup, Validators } from '@angular/forms';
import { TypeService } from 'src/app/framework/services/type.service';
import { Observable, ReplaySubject, forkJoin, from, of, throwError } from 'rxjs';
import { catchError, finalize, map, takeUntil, tap } from 'rxjs/operators';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { CoreConfirmationModalComponent } from 'src/app/core/components/dialog/confirmation/core-confirmation-modal.component';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ActivatedRoute, Router } from '@angular/router';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ReportCategoryService } from '../../../services/report-category.service';
import { ReportService } from '../../../services/report.service';
import { CopyService } from 'src/app/core/services/copy.service';
import { describeConditionParts, ReportSentencePart, sentenceText } from '../filter-builder/report-filter-labels';
import { isIconField } from 'src/app/core/utils/icon-value.util';

@Component({
    selector: 'app-create-report',
    templateUrl: './create-report.component.html',
    styleUrls: ['./create-report.component.scss'],
    standalone: false,
    changeDetection: ChangeDetectionStrategy.Eager,
    host: {
        '(window:beforeunload)': 'onBeforeUnload($event)'
    }
})
export class CreateReportComponent implements OnInit, OnDestroy {
    private readonly fb = inject(FormBuilder);
    private readonly categoryService = inject(ReportCategoryService);
    private readonly typeService = inject(TypeService);
    private readonly reportService = inject(ReportService);
    private readonly toast = inject(ToastService);
    private readonly router = inject(Router);
    private readonly route = inject(ActivatedRoute);
    private readonly loaderService = inject(LoaderService);
    private readonly copyService = inject(CopyService);
    private readonly modalService = inject(NgbModal);

    public createReportForm: FormGroup;
    public categories = [];
    public types = [];
    public fields = [];
    /** Reference fields can't be selected as columns but can still be filtered on. */
    public filterFields = [];
    public typeLoading = false;
    private unsubscribe$ = new ReplaySubject<void>(1);
    public conditions: any = {};
    public filterBuilderValidation: boolean = true;
    public isEditMode = false;
    public reportId: number;
    public filterBuilderReady = false;
    /** The type the fields and filter currently belong to. */
    private activeTypeId: number | null = null;
    private savedTypeId: number | null = null;
    /** Conditions as last loaded or saved; the query builder emits on load, so changes are compared, not counted. */
    private savedConditions = '';

    public mdsModeOptions = [
        { label: 'One row per value', value: 'ROWS' },
        { label: 'One column per value', value: 'COLUMNS' }
    ];

    public isLoading$ = this.loaderService.isLoading$;

    /** Right required to persist the report in the current mode */
    public get saveRight(): string {
        return this.isEditMode ? 'base.framework.report.edit' : 'base.framework.report.add';
    }


    /** Read-only overview shown beside the form. */
    public get summary(): Array<{ label: string; value: string }> {
        const { category, type, fields, mds_mode } = this.createReportForm?.value ?? {};

        return [
            { label: 'Category', value: this.categories.find((item) => item.public_id === category)?.name || '—' },
            { label: 'Object type', value: this.types.find((item) => item.public_id === type)?.label || '—' },
            { label: 'Fields', value: String(fields?.length ?? 0) },
            { label: 'Filter rules', value: String(this.countRules(this.conditions)) },
            { label: 'Multi-value', value: this.mdsModeOptions.find((item) => item.value === mds_mode)?.label || '—' }
        ];
    }

    /** The filter read as a highlighted sentence. */
    public get plainWordsParts(): ReportSentencePart[] {
        const typeLabel = this.types.find((item) => item.public_id === this.createReportForm?.value?.type)?.label;

        return describeConditionParts(this.conditions, this.filterFields, typeLabel);
    }

    public get hasUnsavedChanges(): boolean {
        return !!this.createReportForm?.dirty || this.serializeConditions(this.conditions) !== this.savedConditions;
    }

    /** Why the save button is disabled, shown next to it. */
    public get saveBlockedReason(): string {
        if (this.createReportForm?.invalid) {
            return 'Fill in the required fields';
        }

        return this.filterBuilderValidation ? '' : 'Every filter rule needs a value and no rule set may be empty';
    }


    /* --------------------------------------------------- LIFECYCLE METHODS -------------------------------------------------- */

    ngOnInit(): void {
        // The route decides the mode, so the save gate is correct before the first render
        const routeReportId = this.route.snapshot.paramMap.get('id');

        if (routeReportId) {
            this.isEditMode = true;
            this.reportId = +routeReportId;
        }

        this.createReportForm = this.fb.group({
            name: ['', [Validators.required, Validators.minLength(3)]],
            category: [null, Validators.required],
            type: [null, Validators.required],
            fields: [[], Validators.required],
            mds_mode: ['ROWS', Validators.required]
        });

        // Load types and categories first
        forkJoin([
            this.loadTypes(),
            this.loadCategories()
        ]).subscribe(() => {
            // Types and categories are loaded, so an existing report can now be patched into the form
            if (this.isEditMode) {
                this.loadReportData(this.reportId);
            }

            // Subscribe to type change and load corresponding fields
            this.createReportForm.get('type').valueChanges
                .pipe(takeUntil(this.unsubscribe$))
                .subscribe((typeId) => this.onTypeChange(typeId));
        });
    }

    ngOnDestroy(): void {
        this.unsubscribe$?.next();
        this.unsubscribe$?.complete();
    }

    /* --------------------------------------------------- LOADING FROM API -------------------------------------------------- */

    /**
     * Loads the categories and updates the categories list.
     * Returns an observable for further actions if needed.
     * @returns An observable of the API response.
     */
    private loadCategories(): Observable<any> {
        const params = { limit: 0, page: 1, sort: 'public_id', order: 1 };
        return this.categoryService.getAllCategories(params).pipe(
            tap((response) => {
                this.categories = response.results;
            }),
            catchError((error) => {
                this.toast.error(error?.error?.message);
                return throwError(() => error);
            })
        );
    }

    /**
     * Loads the types with default parameters and updates the component state.
     * Sets the loading state and returns an observable for further actions.
     * @returns An observable of the API response.
     */
    private loadTypes(): Observable<any> {
        this.loaderService.show();
        this.typeLoading = true;
        const params = { limit: 0, page: 1, sort: 'public_id', order: 1 };
        return this.typeService.getTypes(params).pipe(
            finalize(() => this.loaderService.hide()),
            tap((response) => {
                this.types = response.results;
                this.typeLoading = false;
            }),
            catchError((error) => {
                this.typeLoading = false;
                this.toast.error(error?.error?.message);
                return throwError(() => error);
            })
        );
    }

    /**
     * Loads the fields for the specified type ID and updates the filter builder readiness.
     * Sets the fields array and filterBuilderReady flag based on the selected type.
     * @param typeId - The ID of the type to load fields for.
     */
    private loadFieldsForType(typeId: number): void {
        const selectedType = this.types.find((type) => type.public_id === typeId);
        if (selectedType && selectedType.fields && selectedType.fields.length > 0) {
            const nonRefSectionFieldNames = new Set(
                (selectedType?.render_meta?.sections || [])
                    .filter((section) => section?.type !== 'ref-section')
                    .flatMap((section) => section?.fields || [])
            );

            const refSectionFieldNames = new Set(
                (selectedType?.render_meta?.sections || [])
                    .filter((section) => section?.type === 'ref-section')
                    .filter((section) => !!section?.name)
                    .map((section) => `${section.name}-field`)
            );

            this.filterFields = selectedType.fields.filter((field) =>
                // If render_meta sections are available, only include fields that belong to non-ref sections.
                (nonRefSectionFieldNames.size === 0 || nonRefSectionFieldNames.has(field?.name)) &&
                field?.type !== 'ref-section-field' &&
                !isIconField(field) &&
                !refSectionFieldNames.has(field?.name)
            );
            this.fields = this.filterFields.filter((field) => field?.type !== 'ref');
            this.filterBuilderReady = true;
        } else {
            this.fields = [];
            this.filterFields = [];
            this.filterBuilderReady = false;
        }
    }

    /**
     * Loads report data for editing.
     * @param id - The ID of the report to load.
     */
    private loadReportData(id: number): void {
        this.loaderService.show();
        this.reportService.getReportById(id).pipe(takeUntil(this.unsubscribe$), finalize(() => this.loaderService.hide()))
        .subscribe({
            next: (report) => {
                this.activeTypeId = report.type_id;
                this.savedTypeId = report.type_id;
                this.createReportForm.patchValue({
                    name: report.name,
                    category: report.report_category_id,
                    type: report.type_id,
                    fields: report.selected_fields,
                    mds_mode: report.mds_mode || 'ROWS'
                });

                // Load fields for the selected type
                this.loadFieldsForType(report.type_id);

                // Remove hidden/ineligible fields (e.g. ref-section selections) from preselected edit values
                const allowedFieldNames = new Set(this.fields.map((field) => field.name));
                this.createReportForm.patchValue({
                    fields: (report.selected_fields || []).filter((name) => allowedFieldNames.has(name))
                });

                // Set conditions and make filter builder ready
                this.conditions = report.conditions;
                this.savedConditions = this.serializeConditions(report.conditions);
                this.filterBuilderReady = true; // Ensure FilterBuilderComponent renders with conditions
            },
            error: (error) => {
                this.toast.error(error?.error?.message);
            }}            
        );
    }

    /* --------------------------------------------------- ACTION METHODS -------------------------------------------------- */

    /**
     * Updates the conditions based on changes from the filter builder component.
     * @param conditions - The new conditions to set.
     */
    onConditionsChange(conditions: any): void {
        // Receive conditions from FilterBuilderComponent
        this.conditions = conditions;
    }


    onBeforeUnload(event: BeforeUnloadEvent): void {
        if (this.hasUnsavedChanges) {
            event.preventDefault();
        }
    }


    selectMdsMode(mode: string): void {
        const control = this.createReportForm.get('mds_mode');

        if (control.value !== mode) {
            control.setValue(mode);
            control.markAsDirty();
        }
    }


    /**
     * Asks before leaving the page with unsaved changes. Used by the route's deactivate guard.
     */
    confirmLeave(): Observable<boolean> | boolean {
        if (!this.hasUnsavedChanges) {
            return true;
        }

        return this.confirm('Leave without saving?', 'Your changes to this report have not been saved.', 'Leave');
    }

    /**
     * Updates the validation status from the filter builder.
     * @param validation - The validation result to set.
     */
    onFilterBuilderValidation(validation: any): void {
        this.filterBuilderValidation = validation;
    }

    /**
     * Handles form submission, creating or updating a report based on the form data and current mode.
     */
    onSubmit(): void {
        if (this.createReportForm.valid || !this.filterBuilderValidation) {
            this.loaderService.show();
            const formValues = this.createReportForm.value;
            const reportData = {
                public_id: this.reportId,
                report_category_id: formValues.category,
                name: formValues.name,
                type_id: formValues.type,
                selected_fields: formValues.fields,
                conditions: this.conditions,
                report_query: {}, // Empty as required by backend
                predefined: false,
                mds_mode: formValues.mds_mode
            };

            if (this.isEditMode) {
                this.reportService.updateReport(this.reportId, reportData).pipe(finalize(() => this.loaderService.hide())).subscribe({
                    next: () => {
                        this.toast.success('Report updated successfully');
                        this.markAsSaved();
                        this.router.navigate(['/reports/overview']);
                    },
                    error: (error) => {
                        this.toast.error(error?.error?.message);
                    }
                });

            } else {
                delete reportData.public_id;
                this.reportService.createReport(reportData).pipe(finalize(() => this.loaderService.hide())).subscribe({
                    next: (response) => {
                        this.toast.success('Report created successfully');
                        this.markAsSaved();
                        this.router.navigate(['/reports/overview']);
                    },
                    error: (error) => {
                        this.toast.error(error?.error?.message);
                    }
                });
            }
        }
    }

    public copyPlainWords(): void {
        this.copyService.copyWithFeedback(sentenceText(this.plainWordsParts), 'report description');
    }

    goBack(): void {
        this.router.navigate(['/reports/overview'])
    }

    /* --------------------------------------------------- HELPER METHODS -------------------------------------------------- */

    /**
     * Applies a newly picked type. Asks first when the chosen fields or filter rules would be lost,
     * and restores the previous type when the user cancels.
     */
    private onTypeChange(typeId: number): void {
        if (typeId === this.activeTypeId) {
            return;
        }

        const hasWorkToLose = (this.createReportForm.get('fields').value?.length ?? 0) > 0 || this.countRules(this.conditions) > 0;

        if (!hasWorkToLose) {
            this.applyType(typeId);
            return;
        }

        this.confirm(
            'Change type?',
            'The selected fields and filter rules belong to the current type and will be removed.',
            'Change type'
        ).subscribe((confirmed) => {
            if (confirmed) {
                this.applyType(typeId);
            } else {
                const typeControl = this.createReportForm.get('type');
                typeControl.setValue(this.activeTypeId, { emitEvent: false });

                if (this.activeTypeId === this.savedTypeId) {
                    typeControl.markAsPristine();
                }
            }
        });
    }


    private applyType(typeId: number): void {
        this.activeTypeId = typeId;
        this.loadFieldsForType(typeId);
        // Clear selected fields when the type changes
        this.createReportForm.get('fields').setValue([]);
        this.conditions = {
            condition: 'and',
            rules: []
        };
        this.filterBuilderReady = false; // Reset filter builder to re-render with new fields
        setTimeout(() => (this.filterBuilderReady = true), 0);
    }


    /** Resolves true when confirmed, false when cancelled or dismissed. */
    private confirm(title: string, message: string, confirmButtonText: string): Observable<boolean> {
        const modalRef = this.modalService.open(CoreConfirmationModalComponent, {
            windowClass: 'dg-modal-window',
            backdropClass: 'dg-modal-window-backdrop'
        });
        Object.assign(modalRef.componentInstance, { title, message, confirmButtonText });

        return from(modalRef.result).pipe(
            map((result) => result === 'confirmed'),
            catchError(() => of(false))
        );
    }


    private markAsSaved(): void {
        this.createReportForm.markAsPristine();
        this.savedConditions = this.serializeConditions(this.conditions);
        this.savedTypeId = this.activeTypeId;
    }


    /** A filter without rules counts as no filter, whatever its AND/OR. */
    private serializeConditions(conditions: { rules?: unknown[] } | null | undefined): string {
        return conditions?.rules?.length ? JSON.stringify(conditions) : '';
    }


    /**
     * Counts the leaf rules of a condition tree, including nested rule sets.
     */
    private countRules(ruleSet: { rules?: any[] } | null | undefined): number {
        return (ruleSet?.rules ?? []).reduce(
            (total, rule) => total + (Array.isArray(rule?.rules) ? this.countRules(rule) : 1),
            0
        );
    }
}
