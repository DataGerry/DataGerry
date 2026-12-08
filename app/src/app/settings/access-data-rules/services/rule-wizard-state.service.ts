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
import { DestroyRef, Injectable, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormArray } from '@angular/forms';
import { merge, startWith } from 'rxjs';

import { ACCESS_OPERATIONS, ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { ADMIN_GROUP_ID } from 'src/app/core/models/user-group.model';
import { ALL_OBJECTS_SCOPE, AssignmentScope } from '../models/assignment.model';
import { FieldClass } from '../models/field-class.model';
import {
    AccessRuleRequest,
    RULE_WIZARD_FIELD_CHOICE_PROBLEM,
    RULE_WIZARD_STEP_ORDER,
    RuleWizardForm,
    RuleWizardGroupOption,
    RuleWizardLoadedOptions,
    RuleWizardOptions,
    RuleWizardPermissions,
    RuleWizardRailStep,
    RuleWizardStep
} from '../models/rule-wizard.model';
import { ScopeCatalogue, ScopeRowForm, ScopeTypeFields } from '../models/scope-condition.model';
import { ALL_TYPES, ScopeRole, ScopeRoleTypeOption } from '../models/scope-role.model';
import {
    buildRuleRequest,
    createRuleWizardForm,
    describeAccess,
    describeFields,
    describeOperations,
    describeRuleTypes
} from '../utils/rule-wizard-form.utils';
import { buildRailSteps, suggestRoleName, toGroupOption } from '../utils/rule-wizard.utils';
import { rowsToScope } from '../utils/scope-condition.utils';
import { describeScope } from '../utils/scope-describe.utils';
import { buildScopeFieldOptions } from '../utils/scope-field-options.utils';
import { hasFieldChoice, needsFieldChoice } from '../utils/scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const NO_CONDITIONS = 'Add a condition or pick every object.';
const COMPLETE_CONDITIONS = 'Complete every condition or remove it.';
const UNKNOWN_FIELD = 'A condition compares a field the selected Types do not have. Pick another field or remove it.';

/** The rule wizard's form, steps and derived state, shared by the dialog and its steps. */
@Injectable()
export class RuleWizardStateService {
    private readonly destroyRef = inject(DestroyRef);

    public readonly form: RuleWizardForm = createRuleWizardForm();
    public readonly scopeRows = new FormArray<ScopeRowForm>([]);

    public readonly stepIndex = signal(RULE_WIZARD_STEP_ORDER[0]);
    public readonly isSaving = signal(false);
    public readonly scopeError = signal('');
    public readonly catalogue = signal<ScopeCatalogue | null>(null);
    public readonly fieldClasses = signal<FieldClass[]>([]);
    public readonly groupOptions = signal<RuleWizardGroupOption[]>([]);
    public readonly typeOptions = signal<ScopeRoleTypeOption[]>([]);
    public readonly scopeRoles = signal<ScopeRole[]>([]);
    public readonly permissions = signal<RuleWizardPermissions>({ canSave: false, canCreateRole: false });
    public typeLabels: ReadonlyMap<number, string> = new Map();

    private readonly typeFields = signal<ScopeTypeFields[]>([]);
    private readonly roleTypes = signal<number[] | typeof ALL_TYPES>([]);
    private readonly furthestStep = signal(RULE_WIZARD_STEP_ORDER[0]);
    /** Steps left with Next while incomplete; they stay flagged until fixed. */
    private readonly attemptedSteps = signal<ReadonlySet<RuleWizardStep>>(new Set());
    private readonly version = signal(0);

    /** Bumped on every form change, so computed state can re-read the form. */
    public readonly formVersion = this.version.asReadonly();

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

    public readonly railSteps = computed<RuleWizardRailStep[]>(() => {
        this.version();
        this.fieldClasses();

        return buildRailSteps(RULE_WIZARD_STEP_ORDER, {
            current: this.stepIndex(),
            furthest: this.furthestStep(),
            attempted: this.attemptedSteps(),
            isValid: step => this.isStepValid(step),
            summary: step => this.stepSummary(step),
            problem: step => this.stepProblem(step)
        });
    });

    private readonly fieldsByName = computed(() => new Map(this.fieldOptions().map(field => [field.name, field])));
    private readonly fieldLabels = computed(() => new Map(this.fieldOptions().map(field => [field.name, field.label])));

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public init(options: RuleWizardOptions, permissions: RuleWizardPermissions): void {
        this.typeLabels = new Map(options.typeOptions.map(option => [option.public_id, option.label]));
        this.typeOptions.set(options.typeOptions);
        this.scopeRoles.set(options.scopeRoles);
        this.groupOptions.set(options.groups.filter(group => group.public_id !== ADMIN_GROUP_ID).map(toGroupOption));
        this.permissions.set(permissions);

        const { group_id, allTypes, types, operations } = this.form.controls;

        merge(allTypes.valueChanges, types.valueChanges)
            .pipe(startWith(null), takeUntilDestroyed(this.destroyRef))
            .subscribe(() => this.roleTypes.set(allTypes.value ? ALL_TYPES : types.value));

        merge(group_id.valueChanges, allTypes.valueChanges, types.valueChanges, operations.valueChanges)
            .pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe(() => this.applySuggestedRoleName());

        merge(this.form.valueChanges, this.scopeRows.valueChanges)
            .pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe(() => this.version.update(version => version + 1));

        this.scopeRows.valueChanges
            .pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe(() => this.refreshScopeError());
    }


    public applyLoadedOptions({ catalogue, typeFields, fieldClasses, memberCounts }: RuleWizardLoadedOptions): void {
        this.catalogue.set(catalogue);
        this.typeFields.set(typeFields);
        this.fieldClasses.set(fieldClasses);
        this.groupOptions.update(groups => groups.map(group => ({
            ...group,
            members: memberCounts.get(group.public_id) ?? null
        })));
    }


    /** The review needs a role name before it can check the rule. */
    public goTo(step: RuleWizardStep): void {
        if (step === RuleWizardStep.Review && !this.form.controls.role_name.value.trim()) {
            this.applySuggestedRoleName();
        }

        this.stepIndex.set(step);
        this.furthestStep.update(furthest => Math.max(furthest, step));
    }


    public wasAttempted(step: RuleWizardStep): boolean {
        return this.attemptedSteps().has(step);
    }


    public isStepValid(step: RuleWizardStep): boolean {
        const { controls } = this.form;
        const value = this.form.getRawValue();

        switch (step) {
            case RuleWizardStep.Details:
                return (controls.role_name.valid || !controls.role_name.value.trim())
                    && controls.role_description.valid
                    && controls.description.valid
                    && controls.comment.valid;
            case RuleWizardStep.Group:
                return controls.group_id.valid;
            case RuleWizardStep.Access:
                return (value.allTypes || value.types.length > 0) && value.operations.length > 0;
            case RuleWizardStep.Objects:
                return this.buildScope() !== null;
            case RuleWizardStep.Fields:
                return !this.missesFieldChoice();
            default:
                return true;
        }
    }


    public firstInvalidStep(): RuleWizardStep | undefined {
        return RULE_WIZARD_STEP_ORDER.find(step => !this.isStepValid(step));
    }


    /** Touching emits no value change, so the version is bumped for the steps to show their errors. */
    public markStepTouched(step: RuleWizardStep): void {
        this.attemptedSteps.update(steps => new Set(steps).add(step));
        this.version.update(version => version + 1);

        switch (step) {
            case RuleWizardStep.Details:
                this.form.controls.role_name.markAsTouched();
                this.form.controls.role_description.markAsTouched();
                this.form.controls.description.markAsTouched();
                this.form.controls.comment.markAsTouched();
                break;
            case RuleWizardStep.Group:
                this.form.controls.group_id.markAsTouched();
                break;
            case RuleWizardStep.Objects:
                this.scopeRows.markAllAsTouched();
                this.scopeError.set(this.describeScopeProblem());
                break;
        }
    }


    public setOperation(operation: AccessOperation, checked: boolean): void {
        const selected = this.form.controls.operations.value;
        const next = checked ? [...selected, operation] : selected.filter(value => value !== operation);

        this.form.controls.operations.setValue(ACCESS_OPERATIONS.filter(value => next.includes(value)));
    }


    public setAllObjects(allObjects: boolean): void {
        this.form.controls.allObjects.setValue(allObjects);
        this.refreshScopeError();
    }


    public groupLabel(): string {
        const groupId = this.form.controls.group_id.value;

        return this.groupOptions().find(group => group.public_id === groupId)?.label ?? '';
    }


    public typesText(): string {
        const { allTypes, types } = this.form.getRawValue();

        return describeRuleTypes(allTypes, types, this.typeLabels);
    }


    public operationsText(): string {
        return describeOperations(this.form.controls.operations.value);
    }


    public scopeText(): string {
        const scope = this.buildScope();

        return scope === null ? '' : describeScope(scope, this.fieldLabels());
    }


    public fieldsText(): string {
        const { write_regular_fields, field_classes } = this.form.getRawValue();

        return describeFields(write_regular_fields, field_classes);
    }


    /** Null while the rule is incomplete, so the check waits for it. */
    public buildRequest(): AccessRuleRequest | null {
        return this.missesFieldChoice() ? null : buildRuleRequest(this.form.getRawValue(), this.buildScope());
    }


    public missesFieldChoice(): boolean {
        const { operations, write_regular_fields, field_classes } = this.form.getRawValue();

        return needsFieldChoice(operations) && !hasFieldChoice(write_regular_fields, field_classes);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private stepSummary(step: RuleWizardStep): string {
        switch (step) {
            case RuleWizardStep.Details:
                return this.form.controls.role_name.value.trim() || 'Name suggested from your answers';
            case RuleWizardStep.Group:
                return this.groupLabel();
            case RuleWizardStep.Access:
                return describeAccess(this.form.getRawValue(), this.typeLabels);
            case RuleWizardStep.Objects:
                return this.form.controls.allObjects.value ? 'Every object' : this.scopeText();
            case RuleWizardStep.Fields:
                return this.fieldsText();
            default:
                return '';
        }
    }


    private stepProblem(step: RuleWizardStep): string {
        switch (step) {
            case RuleWizardStep.Details:
                return 'Check the scope role name and the notes.';
            case RuleWizardStep.Group:
                return 'Select a user group.';
            case RuleWizardStep.Access:
                return this.form.controls.operations.value.length ? 'Select at least one Type.' : 'Select at least one operation.';
            case RuleWizardStep.Objects:
                return this.describeScopeProblem();
            case RuleWizardStep.Fields:
                return RULE_WIZARD_FIELD_CHOICE_PROBLEM;
            default:
                return '';
        }
    }


    /** Fills in the role name from the answers until the user types their own; an emptied name is filled again. */
    private applySuggestedRoleName(): void {
        const control = this.form.controls.role_name;

        if (control.dirty && control.value.trim()) {
            return;
        }

        const { allTypes, types, operations } = this.form.getRawValue();
        const typeNames = allTypes ? 'all' : types.map(typeId => this.typeLabels.get(typeId) ?? `Type ${typeId}`);
        const operationNames = operations.map(operation => ACCESS_OPERATION_LABELS[operation]);

        control.setValue(suggestRoleName(this.groupLabel(), typeNames, operationNames));
        control.markAsPristine();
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


    /** A shown scope error follows the rows: it updates while they change and clears once they are complete. */
    private refreshScopeError(): void {
        if (this.scopeError()) {
            this.scopeError.set(this.buildScope() === null ? this.describeScopeProblem() : '');
        }
    }


    private describeScopeProblem(): string {
        if (!this.scopeRows.length) {
            return NO_CONDITIONS;
        }

        const fields = this.fieldsByName();
        const hasUnknownField = this.scopeRows.getRawValue()
            .some(row => row.kind === 'field' && !!row.field && !fields.has(row.field));

        return hasUnknownField ? UNKNOWN_FIELD : COMPLETE_CONDITIONS;
    }
}
