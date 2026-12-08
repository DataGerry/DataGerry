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
import { NgTemplateOutlet } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { Observable, finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import { FieldClass } from '../../models/field-class.model';
import { FieldProtectionRow } from '../../models/field-protection.model';
import {
    FIELD_RULE_BOOLEAN_OPTIONS,
    FIELD_RULE_NAME_PATTERN,
    FIELD_RULE_TRIGGER_MODES,
    FieldRule,
    FieldRuleBuildResult,
    FieldRuleCheckState,
    FieldRuleChoiceOption,
    FieldRuleFieldOption,
    FieldRuleForm,
    FieldRulePayload,
    FieldRuleSetRowForm,
    FieldRuleSetRowValue,
    FieldRuleTriggerForm,
    FieldRuleTriggerMode,
    FieldRuleTriggerValue,
    FieldRuleTypeOption,
    FieldRuleValue,
    FieldRuleValueMode,
    FieldRuleValueModeOption,
    MAX_RULE_SET_FIELDS
} from '../../models/field-rule.model';
import { ALL_TYPES, SCOPE_ROLE_TYPE_COVERAGE_OPTIONS } from '../../models/scope-role.model';
import { FieldRuleService } from '../../services/field-rule.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import {
    commonFields,
    fillableFields,
    getFieldRuleChanges,
    ruleValueToRow,
    rowToRuleValue,
    triggerToValue,
    valueModesFor,
    valueToTrigger
} from '../../utils/field-rule.utils';
import { isAllTypes } from '../../utils/scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-field-rule-modal',
    imports: [CoreModule, NgTemplateOutlet, ReactiveFormsModule],
    templateUrl: './field-rule-modal.component.html',
    styleUrls: ['./field-rule-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldRuleModalComponent implements OnInit {
    /** Set before open to edit; left null to create. */
    public fieldRule: FieldRule | null = null;
    /** Shows the rule without saving; the check still runs. */
    public readOnly = false;
    /** Types the caller may read. */
    public typeOptions: FieldRuleTypeOption[] = [];
    public fieldClasses: FieldClass[] = [];
    public fieldRows: FieldProtectionRow[] = [];
    public fieldChoices: ReadonlyMap<string, FieldRuleChoiceOption[]> = new Map();

    public readonly activeModal = inject(NgbActiveModal);
    private readonly fieldRuleService = inject(FieldRuleService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly triggerModes = FIELD_RULE_TRIGGER_MODES;
    public readonly typeCoverageOptions = SCOPE_ROLE_TYPE_COVERAGE_OPTIONS;
    public readonly booleanOptions = FIELD_RULE_BOOLEAN_OPTIONS;
    public readonly maxSetFields = MAX_RULE_SET_FIELDS;
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly isSaving = signal(false);
    public readonly checkState = signal<FieldRuleCheckState>({ status: 'idle' });
    public readonly formError = signal('');
    public selectableTypes: FieldRuleTypeOption[] = [];

    public readonly form: FieldRuleForm = new FormGroup({
        name: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, Validators.pattern(FIELD_RULE_NAME_PATTERN)]
        }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        active: new FormControl(true, { nonNullable: true }),
        allTypes: new FormControl(false, { nonNullable: true }),
        types: new FormControl<number[]>([], { nonNullable: true }),
        when: this.createTriggerForm(),
        hasUnless: new FormControl(false, { nonNullable: true }),
        unless: this.createTriggerForm(),
        set: new FormArray<FieldRuleSetRowForm>([]),
        comment: createCommentControl()
    });

    private readonly selectedTypeIds = signal<number[]>([]);
    private storedFieldNames: string[] = [];

    /** Fields on every chosen Type, plus any the stored rule names that are no longer there. */
    public readonly fieldOptions = computed<FieldRuleFieldOption[]>(() => {
        const options = commonFields(this.fieldRows, this.selectedTypeIds());
        const known = new Set(options.map(option => option.name));
        const missing = this.storedFieldNames
            .filter(name => !known.has(name))
            .map(name => ({ name, label: name, kind: this.fieldRows.find(row => row.name === name)?.kind ?? '' }));

        return [...options, ...missing];
    });

    public readonly fillOptions = computed(() => fillableFields(this.fieldOptions()));

    private readonly fieldKinds = computed(() => new Map(this.fieldOptions().map(option => [option.name, option.kind])));

    public get isEditMode(): boolean {
        return this.fieldRule !== null;
    }


    public get dialogTitle(): string {
        if (this.readOnly) {
            return 'View Field Rule';
        }

        return this.isEditMode ? 'Edit Field Rule' : 'New Field Rule';
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.selectableTypes = this.typeOptions;

        if (this.fieldRule) {
            this.patchForm(this.fieldRule);
        } else {
            this.form.controls.set.push(this.createSetRow());
        }

        this.selectedTypeIds.set(this.currentTypeIds());

        if (this.readOnly) {
            this.form.disable({ emitEvent: false });
        }

        this.form.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
            this.selectedTypeIds.set(this.currentTypeIds());
            this.checkState.set({ status: 'idle' });
            this.formError.set('');
        });
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onTypeCoverageChange(allTypes: boolean): void {
        this.form.controls.allTypes.setValue(allTypes);
        this.form.controls.allTypes.markAsDirty();
    }


    public onTriggerModeChange(trigger: FieldRuleTriggerForm, mode: FieldRuleTriggerMode): void {
        trigger.controls.mode.setValue(mode);
    }


    public onAddSetRow(): void {
        if (this.form.controls.set.length < MAX_RULE_SET_FIELDS) {
            this.form.controls.set.push(this.createSetRow());
        }
    }


    public onRemoveSetRow(index: number): void {
        this.form.controls.set.removeAt(index);
    }


    /** A new field may not take the current value mode; the literal belongs to the old field. */
    public onSetFieldChange(row: FieldRuleSetRowForm): void {
        const modes = this.valueModes(row);

        if (!modes.some(option => option.mode === row.controls.mode.value)) {
            row.controls.mode.setValue('literal');
        }

        row.controls.value.setValue('');
    }


    public onCheck(): void {
        const built = this.buildPayload();

        if (!built.payload) {
            this.formError.set(built.error);
            return;
        }

        const request = this.fieldRule ? { ...built.payload, public_id: this.fieldRule.public_id } : built.payload;

        this.loaderService.show();

        this.fieldRuleService.checkFieldRule(request).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: result => this.checkState.set({ status: 'done', result }),
            error: (error: unknown) => {
                const message = this.errorMessage(error);

                if (error instanceof HttpErrorResponse && error.status === 400 && message) {
                    this.checkState.set({ status: 'invalid', message });
                } else {
                    this.toastService.error(message || 'The Field Rule could not be checked.');
                }
            }
        });
    }


    public onSubmit(): void {
        if (this.isSaving() || this.readOnly) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        const built = this.buildPayload();

        if (!built.payload) {
            this.formError.set(built.error);
            return;
        }

        const request$ = this.buildRequest(built.payload);

        if (!request$) {
            this.closeUnchanged(this.form.controls.comment.value);
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        request$.pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: saved => {
                this.toastService.success(this.isEditMode
                    ? `Field Rule "${saved.name}" was saved.`
                    : `Field Rule "${saved.name}" was created.`);
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(this.errorMessage(error) || 'The Field Rule could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public valueModes(row: FieldRuleSetRowForm): readonly FieldRuleValueModeOption[] {
        return valueModesFor(this.kindOf(row));
    }


    /** The input a literal of the row's field is entered in. */
    public literalInput(row: FieldRuleSetRowForm): 'checkbox' | 'number' | 'date' | 'person' | 'choice' | 'text' {
        const kind = this.kindOf(row);

        switch (kind) {
            case 'select':
            case 'radio':
                return this.choicesOf(row).length ? 'choice' : 'text';
            case 'checkbox':
            case 'date':
                return kind;
            case 'number':
            case 'ref':
                return 'number';
            case 'person':
            case 'multiple_person':
                return 'person';
            default:
                return 'text';
        }
    }


    public choicesOf(row: FieldRuleSetRowForm): FieldRuleChoiceOption[] {
        const field = row.controls.field.value;

        return field ? this.fieldChoices.get(field) ?? [] : [];
    }


    public typeLabel(typeId: number): string {
        return this.selectableTypes.find(type => type.public_id === typeId)?.label ?? `Type ${typeId}`;
    }


    public nameError(): string {
        const control = this.form.controls.name;

        if (!control.touched || control.valid) {
            return '';
        }

        return control.hasError('required')
            ? 'Enter a name.'
            : 'Start with a lowercase letter, then use up to 63 lowercase letters, digits, "-" or "_".';
    }


    public descriptionError(): string {
        const control = this.form.controls.description;

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private createTriggerForm(): FieldRuleTriggerForm {
        return new FormGroup({
            mode: new FormControl<FieldRuleTriggerMode>('fields', { nonNullable: true }),
            fields: new FormControl<string[]>([], { nonNullable: true }),
            fieldClass: new FormControl<string | null>(null)
        });
    }


    private createSetRow(value: FieldRuleSetRowValue = { field: null, mode: 'literal', value: '' }): FieldRuleSetRowForm {
        return new FormGroup({
            field: new FormControl<string | null>(value.field),
            mode: new FormControl<FieldRuleValueMode>(value.mode, { nonNullable: true }),
            value: new FormControl(value.value, { nonNullable: true })
        });
    }


    private patchForm(fieldRule: FieldRule): void {
        const allTypes = isAllTypes(fieldRule.types);
        const typeIds = allTypes ? [] : fieldRule.types as number[];
        const knownIds = new Set(this.typeOptions.map(option => option.public_id));
        const unknownTypes = typeIds
            .filter(typeId => !knownIds.has(typeId))
            .map(typeId => ({ public_id: typeId, label: `Type ${typeId}` }));
        const when = triggerToValue(fieldRule.when);
        const unless = triggerToValue(fieldRule.unless);

        this.selectableTypes = [...this.typeOptions, ...unknownTypes];
        this.storedFieldNames = [...new Set([...Object.keys(fieldRule.set), ...when.fields, ...unless.fields])];

        this.form.patchValue({
            name: fieldRule.name,
            description: fieldRule.description ?? '',
            active: fieldRule.active,
            allTypes,
            types: typeIds,
            when,
            hasUnless: fieldRule.unless !== null,
            unless
        });

        Object.entries(fieldRule.set).forEach(([field, value]) =>
            this.form.controls.set.push(this.createSetRow(ruleValueToRow(field, value))));
    }


    private currentTypeIds(): number[] {
        const { allTypes, types } = this.form.controls;

        return allTypes.value ? this.typeOptions.map(option => option.public_id) : types.value;
    }


    private kindOf(row: FieldRuleSetRowForm): string | undefined {
        const field = row.controls.field.value;

        return field ? this.fieldKinds().get(field) : undefined;
    }


    private buildPayload(): FieldRuleBuildResult {
        const value = this.form.getRawValue();

        if (!value.allTypes && !value.types.length) {
            return { error: 'Select at least one Type, or choose every Type.' };
        }

        const when = valueToTrigger(value.when as FieldRuleTriggerValue);

        if (!when) {
            return { error: 'Complete the trigger: pick the fields or the field class it watches.' };
        }

        const unless = value.hasUnless ? valueToTrigger(value.unless as FieldRuleTriggerValue) : null;

        if (value.hasUnless && !unless) {
            return { error: 'Complete the exception, or switch it off.' };
        }

        const set = this.buildSet();

        if (typeof set === 'string') {
            return { error: set };
        }

        const payload: FieldRulePayload = {
            name: value.name.trim(),
            description: value.description,
            active: value.active,
            types: value.allTypes ? ALL_TYPES : value.types,
            when,
            unless,
            set
        };

        return { payload };
    }


    /** The values by field name, or the reason they cannot be built. */
    private buildSet(): Record<string, FieldRuleValue> | string {
        const rows = this.form.controls.set.controls;
        const set: Record<string, FieldRuleValue> = {};

        if (!rows.length) {
            return 'Add at least one field the rule fills.';
        }

        for (const row of rows) {
            const rowValue = row.getRawValue();

            if (!rowValue.field) {
                return 'Pick a field in every row, or remove the row.';
            }

            if (rowValue.field in set) {
                return 'Each field can be filled only once per rule.';
            }

            const ruleValue = rowToRuleValue(rowValue, this.kindOf(row));

            if (ruleValue === undefined) {
                const label = this.fieldOptions().find(option => option.name === rowValue.field)?.label ?? rowValue.field;

                return `Enter a value that fits the field "${label}".`;
            }

            set[rowValue.field] = ruleValue;
        }

        return set;
    }


    /** Null when an edit changes nothing. */
    private buildRequest(payload: FieldRulePayload): Observable<FieldRule> | null {
        const comment = this.form.controls.comment.value;

        if (!this.fieldRule) {
            return this.fieldRuleService.postFieldRule(payload, comment);
        }

        const changes = getFieldRuleChanges(this.fieldRule, payload);

        return Object.keys(changes).length
            ? this.fieldRuleService.putFieldRule(this.fieldRule.public_id, changes, comment)
            : null;
    }


    private errorMessage(error: unknown): string {
        return error instanceof HttpErrorResponse && typeof error.error?.message === 'string' ? error.error.message : '';
    }


    /** Keeps the dialog open when a comment would be lost. */
    private closeUnchanged(comment: string): void {
        if (comment.trim()) {
            this.toastService.warning(COMMENT_WITHOUT_CHANGE_MESSAGE);
            return;
        }

        this.activeModal.dismiss();
    }
}
