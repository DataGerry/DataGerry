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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { DOCUMENT } from '@angular/common';
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    Injector,
    OnInit,
    afterNextRender,
    computed,
    inject,
    signal,
    viewChild
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { ArchwizardModule, MovingDirection, WizardComponent } from '@rg-software/angular-archwizard';
import { Subscription, finalize, forkJoin, map, merge, startWith } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { ACCESS_OPERATIONS, ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { CoreModule } from 'src/app/core/core.module';
import { WizardStepperDirective } from 'src/app/core/directives/wizard-stepper.directive';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import { ALL_OBJECTS_SCOPE, ASSIGNMENT_SCOPE_MODE_OPTIONS, AssignmentScope } from '../../models/assignment.model';
import { SimulationState } from '../../models/assignment-simulation.model';
import { FieldClass } from '../../models/field-class.model';
import {
    AccessRuleRequest,
    AccessRuleSaveResult,
    RuleCheckState,
    RuleWizardForm,
    RuleWizardOptions,
    RuleWizardStep
} from '../../models/rule-wizard.model';
import { ScopeCatalogue, ScopeRowForm, ScopeTypeFields } from '../../models/scope-condition.model';
import {
    ALL_TYPES,
    SCOPE_ROLE_NAME_MAX_LENGTH,
    SCOPE_ROLE_OPERATION_HINTS,
    SCOPE_ROLE_TYPE_COVERAGE_OPTIONS,
    ScopeRolePayload
} from '../../models/scope-role.model';
import { AccessRuleService } from '../../services/access-rule.service';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import { FieldClassService } from '../../services/field-class.service';
import { ScopeCatalogueService } from '../../services/scope-catalogue.service';
import { ACCESS_COMMENT_HINT, commentError, createCommentControl, withComment } from '../../utils/access-comment.utils';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { describeTypes } from '../../utils/access-types.utils';
import { notBlankValidator } from '../../utils/access-validators.utils';
import { buildScopeFieldOptions, describeScope, rowsToScope } from '../../utils/scope-condition.utils';
import { AssignmentSimulationComponent } from '../assignment-simulation/assignment-simulation.component';
import { ScopeBuilderComponent } from '../scope-builder/scope-builder.component';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const IDLE_CHECK: RuleCheckState = { status: 'idle', result: null, requestKey: '', error: '' };
const COMPLETE_CONDITIONS = 'Complete every condition or remove it.';
const UNKNOWN_FIELD = 'A condition compares a field the selected Types do not have. Pick another field or remove it.';

/** Builds a scope role and its assignment step by step; the backend writes both together or neither. */
@Component({
    selector: 'app-rule-wizard-modal',
    imports: [
        CoreModule,
        ReactiveFormsModule,
        ArchwizardModule,
        WizardStepperDirective,
        ScopeBuilderComponent,
        AssignmentSimulationComponent
    ],
    templateUrl: './rule-wizard-modal.component.html',
    styleUrls: ['./rule-wizard-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardModalComponent implements OnInit {
    public options: RuleWizardOptions = { groups: [], scopeRoles: [], typeOptions: [] };
    /** Frontend hints only; the backend judges every save. */
    public canSave = false;
    public canCreateRole = false;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly ruleService = inject(AccessRuleService);
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly Step = RuleWizardStep;
    public readonly operations = ACCESS_OPERATIONS;
    public readonly operationLabels = ACCESS_OPERATION_LABELS;
    public readonly operationHints = SCOPE_ROLE_OPERATION_HINTS;
    public readonly typeCoverageOptions = SCOPE_ROLE_TYPE_COVERAGE_OPTIONS;
    public readonly scopeModeOptions = ASSIGNMENT_SCOPE_MODE_OPTIONS;
    public readonly commentHint = ACCESS_COMMENT_HINT;
    /** Touch screens get the 44px button size. */
    private readonly isTouch = isTouchScreen();
    public readonly inlineButtonSize: ButtonSize = this.isTouch ? 'lg' : 'sm';
    public readonly footerButtonSize: ButtonSize = this.isTouch ? 'lg' : 'md';

    public readonly stepIndex = signal(RuleWizardStep.Group);
    public readonly isSaving = signal(false);
    public readonly catalogue = signal<ScopeCatalogue | null>(null);
    public readonly fieldClasses = signal<FieldClass[]>([]);
    public readonly check = signal<RuleCheckState>(IDLE_CHECK);
    public readonly scopeError = signal('');
    public typeLabels: ReadonlyMap<number, string> = new Map();

    public readonly form: RuleWizardForm = new FormGroup({
        group_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        role_name: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, notBlankValidator, Validators.maxLength(SCOPE_ROLE_NAME_MAX_LENGTH)]
        }),
        role_description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        allTypes: new FormControl(false, { nonNullable: true }),
        types: new FormControl<number[]>([], { nonNullable: true }),
        operations: new FormControl<AccessOperation[]>([], { nonNullable: true }),
        allObjects: new FormControl(true, { nonNullable: true }),
        write_regular_fields: new FormControl(false, { nonNullable: true }),
        field_classes: new FormControl<string[]>([], { nonNullable: true }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        comment: createCommentControl()
    });
    public readonly scopeRows = new FormArray<ScopeRowForm>([]);

    private readonly wizard = viewChild(WizardComponent);
    private readonly primaryButton = viewChild('primaryButton', { read: ElementRef<HTMLElement> });
    private readonly document = inject(DOCUMENT);
    private readonly injector = inject(Injector);
    private readonly typeFields = signal<ScopeTypeFields[]>([]);
    private readonly roleTypes = signal<number[] | typeof ALL_TYPES>([]);
    private readonly whatTouched = signal(false);
    private checkSubscription?: Subscription;

    /** Scope conditions may compare the fields of the role's Types. */
    public readonly fieldOptions = computed(() => {
        const catalogue = this.catalogue();
        const roleTypes = this.roleTypes();

        if (!catalogue) {
            return [];
        }

        const types = roleTypes === ALL_TYPES
            ? this.typeFields()
            : this.typeFields().filter(type => roleTypes.includes(type.public_id));

        return buildScopeFieldOptions(types, catalogue);
    });

    private readonly fieldsByName = computed(() => new Map(this.fieldOptions().map(field => [field.name, field])));
    private readonly fieldLabels = computed(() => new Map(this.fieldOptions().map(field => [field.name, field.label])));

    /** The check answers in the simulation's shape, so the assignment preview shows it. */
    public readonly simulationState = computed<SimulationState>(() => {
        const check = this.check();

        return {
            status: check.status === 'checking' ? 'counting' : check.status,
            result: check.result?.simulation ?? null,
            requestKey: check.requestKey,
            error: check.error
        };
    });

    public readonly reusedRoleName = computed(() => {
        const roleId = this.check().result?.reused_role_id;

        if (roleId == null) {
            return '';
        }

        return this.options.scopeRoles.find(role => role.public_id === roleId)?.name ?? `Scope role ${roleId}`;
    });

    /** Why the save is refused before it is sent; empty when it may be tried. */
    public readonly saveBlockedReason = computed(() => {
        if (!this.canSave) {
            return 'You may check this rule, but not save it.';
        }

        const result = this.check().result;

        return result && !result.role_reused && !this.canCreateRole
            ? 'This rule needs a new scope role, which you may not create. Match the Types, operations and fields '
                + 'of an existing role to save it.'
            : '';
    });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.typeLabels = new Map(this.options.typeOptions.map(option => [option.public_id, option.label]));

        const { allTypes, types } = this.form.controls;

        merge(allTypes.valueChanges, types.valueChanges).pipe(
            startWith(null),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe(() => this.roleTypes.set(allTypes.value ? ALL_TYPES : types.value));

        this.loadOptions();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onStepEnter(step: RuleWizardStep): void {
        this.stepIndex.set(step);

        if (step === RuleWizardStep.Check || step === RuleWizardStep.Summary) {
            this.runCheck();
        }
    }


    public onBack(): void {
        this.wizard()?.goToPreviousStep();
    }


    /** The footer carries one primary action: Next until the summary, then Save. */
    public onPrimary(): void {
        if (this.stepIndex() === RuleWizardStep.Summary) {
            this.onSave();
            return;
        }

        if (!this.isStepValid(this.stepIndex())) {
            this.markStepTouched(this.stepIndex());
            return;
        }

        this.wizard()?.goToNextStep();
    }


    public onTypeCoverageChange(allTypes: boolean): void {
        this.form.controls.allTypes.setValue(allTypes);
    }


    public onOperationChange(operation: AccessOperation, checked: boolean): void {
        const selected = this.form.controls.operations.value;
        const next = checked ? [...selected, operation] : selected.filter(value => value !== operation);

        this.form.controls.operations.setValue(ACCESS_OPERATIONS.filter(value => next.includes(value)));
    }


    public onScopeModeChange(allObjects: boolean): void {
        this.form.controls.allObjects.setValue(allObjects);
        this.scopeError.set('');
    }


    public onRetryCheck(): void {
        this.check.set(IDLE_CHECK);
        this.runCheck();
    }


    public onSave(): void {
        if (this.isSaving() || this.saveBlockedReason()) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        const request = this.buildRequest();

        if (!request || !this.isCheckCurrent()) {
            this.runCheck();
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.safeguardService.withUnrestrictConfirm(
            unrestrict => this.ruleService.saveRule(request, unrestrict),
            this.typeLabels
        ).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: saved => {
                if (saved) {
                    this.toastService.success(this.savedMessage(saved));
                    this.activeModal.close('saved');
                }
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The rule could not be saved.'))
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public readonly canExitStep = (direction: MovingDirection): boolean => {
        return direction !== MovingDirection.Forwards || this.isStepValid(this.stepIndex());
    };


    public get isLastStep(): boolean {
        return this.stepIndex() === RuleWizardStep.Summary;
    }


    /** Only a lasting block disables it; a focused button that turns disabled drops focus out of the dialog. */
    public get isPrimaryDisabled(): boolean {
        return this.isLastStep && !!this.saveBlockedReason();
    }


    public isOperationSelected(operation: AccessOperation): boolean {
        return this.form.controls.operations.value.includes(operation);
    }


    public groupLabel(): string {
        const groupId = this.form.controls.group_id.value;

        return this.options.groups.find(group => group.public_id === groupId)?.label ?? '';
    }


    public typesText(): string {
        const { allTypes, types } = this.form.getRawValue();

        return allTypes ? 'Every Type, including Types created later' : describeTypes(types, this.typeLabels);
    }


    public operationsText(): string {
        return this.form.controls.operations.value.map(operation => this.operationLabels[operation]).join(', ');
    }


    public scopeText(): string {
        const scope = this.buildScope();

        return scope === null ? '' : describeScope(scope, this.fieldLabels());
    }


    public fieldsText(): string {
        const { write_regular_fields, field_classes } = this.form.getRawValue();
        const classLabels = new Map(this.fieldClasses().map(fieldClass => [fieldClass.name, fieldClass.label]));
        const parts = field_classes.map(name => classLabels.get(name) ?? name);

        if (write_regular_fields) {
            parts.unshift('All regular fields');
        }

        return parts.length ? parts.join(', ') : 'No fields; the group may only read them';
    }


    public groupError(): string {
        const control = this.form.controls.group_id;

        return control.touched && control.invalid ? 'Select a user group.' : '';
    }


    public nameError(): string {
        const control = this.form.controls.role_name;

        if (!control.touched || control.valid) {
            return '';
        }

        return control.hasError('maxlength') ? `Use at most ${SCOPE_ROLE_NAME_MAX_LENGTH} characters.` : 'Enter a name.';
    }


    public typesError(): string {
        const { allTypes, types } = this.form.getRawValue();

        return this.whatTouched() && !allTypes && !types.length ? 'Select at least one Type.' : '';
    }


    public operationsError(): string {
        return this.whatTouched() && !this.form.controls.operations.value.length
            ? 'Select at least one operation.'
            : '';
    }


    public lengthError(control: FormControl<string>): string {
        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.loaderService.show();

        forkJoin({
            catalogue: this.catalogueService.getCatalogue(),
            typeFields: this.typeOptionsService.getTypeFields(),
            fieldClasses: this.fieldClassService.getList({ limit: 0, sort: 'label' }).pipe(map(response => response.results))
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ catalogue, typeFields, fieldClasses }) => {
                this.catalogue.set(catalogue);
                this.typeFields.set(typeFields);
                this.fieldClasses.set(fieldClasses);
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The rule options could not be loaded.'))
        });
    }


    private isStepValid(step: RuleWizardStep): boolean {
        const value = this.form.getRawValue();

        switch (step) {
            case RuleWizardStep.Group:
                return this.form.controls.group_id.valid;
            case RuleWizardStep.What:
                return this.form.controls.role_name.valid
                    && this.form.controls.role_description.valid
                    && (value.allTypes || value.types.length > 0)
                    && value.operations.length > 0;
            case RuleWizardStep.Where:
                return this.buildScope() !== null;
            case RuleWizardStep.Check:
                return this.isCheckCurrent();
            default:
                return true;
        }
    }


    private markStepTouched(step: RuleWizardStep): void {
        switch (step) {
            case RuleWizardStep.Group:
                this.form.controls.group_id.markAsTouched();
                break;
            case RuleWizardStep.What:
                this.form.controls.role_name.markAsTouched();
                this.form.controls.role_description.markAsTouched();
                this.whatTouched.set(true);
                break;
            case RuleWizardStep.Where:
                this.scopeRows.markAllAsTouched();
                this.scopeError.set(this.describeScopeProblem());
                break;
        }
    }


    /** Null while a condition is incomplete, none is set, or the catalogue is not loaded. */
    private buildScope(): AssignmentScope | null {
        if (this.form.controls.allObjects.value) {
            return ALL_OBJECTS_SCOPE;
        }

        const catalogue = this.catalogue();

        if (!catalogue || !this.scopeRows.length) {
            return null;
        }

        return rowsToScope(this.scopeRows.getRawValue(), this.fieldsByName(), catalogue);
    }


    private describeScopeProblem(): string {
        if (!this.scopeRows.length) {
            return 'Add a condition or pick every object.';
        }

        const fields = this.fieldsByName();
        const hasUnknownField = this.scopeRows.getRawValue()
            .some(row => row.kind === 'field' && !!row.field && !fields.has(row.field));

        return hasUnknownField ? UNKNOWN_FIELD : COMPLETE_CONDITIONS;
    }


    private buildRequest(): AccessRuleRequest | null {
        const value = this.form.getRawValue();
        const scope = this.buildScope();

        if (value.group_id === null || scope === null) {
            return null;
        }

        const role: ScopeRolePayload = {
            name: value.role_name.trim(),
            description: value.role_description,
            types: value.allTypes ? ALL_TYPES : value.types,
            operations: value.operations,
            write_regular_fields: value.write_regular_fields,
            field_classes: value.field_classes
        };

        return withComment({ group_id: value.group_id, role, scope, description: value.description }, value.comment);
    }


    /** The description and comment do not change what the rule grants. */
    private checkKey(request: AccessRuleRequest): string {
        return JSON.stringify({ group_id: request.group_id, role: request.role, scope: request.scope });
    }


    private isCheckCurrent(): boolean {
        const request = this.buildRequest();
        const check = this.check();

        return request !== null && check.status === 'done' && check.requestKey === this.checkKey(request);
    }


    /** Skips the call when the same rule was already checked. */
    private runCheck(): void {
        const request = this.buildRequest();

        if (!request) {
            this.check.set({ ...IDLE_CHECK, status: 'invalid', error: 'Complete the earlier steps first.' });
            return;
        }

        const requestKey = this.checkKey(request);
        const current = this.check();

        if (current.requestKey === requestKey && current.status !== 'failed') {
            return;
        }

        this.checkSubscription?.unsubscribe();
        this.check.set({ status: 'checking', result: null, requestKey, error: '' });
        this.loaderService.show();

        this.checkSubscription = this.ruleService.checkRule(request).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.restoreLostFocus();
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: result => this.check.set({ status: 'done', result, requestKey, error: '' }),
            error: error => {
                const message = this.errorMessage(error);

                this.check.set(error instanceof HttpErrorResponse && error.status === 400 && message
                    ? { status: 'invalid', result: null, requestKey, error: message }
                    : { status: 'failed', result: null, requestKey, error: 'The rule could not be checked.' });
            }
        });
    }


    /** "Check again" leaves the view while it is focused; focus then goes to the primary action. */
    private restoreLostFocus(): void {
        afterNextRender(() => {
            const active = this.document.activeElement;

            if (!active || active === this.document.body) {
                this.primaryButton()?.nativeElement.querySelector('button')?.focus();
            }
        }, { injector: this.injector });
    }


    private savedMessage(saved: AccessRuleSaveResult): string {
        const group = this.groupLabel() ? `"${this.groupLabel()}"` : 'the user group';

        return saved.role_reused
            ? `The rule was saved: ${group} holds the existing scope role "${saved.result.role.name}".`
            : `The rule was saved: ${group} holds the new scope role "${saved.result.role.name}".`;
    }


    private errorMessage(error: unknown): string {
        return error instanceof HttpErrorResponse && typeof error.error?.message === 'string' ? error.error.message : '';
    }
}
