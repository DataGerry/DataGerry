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
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { Observable, finalize } from 'rxjs';

import { ACCESS_OPERATIONS, ACCESS_OPERATION_LABELS, AccessOperation } from 'src/app/core/models/access-operation.model';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import { FieldClass } from '../../models/field-class.model';
import {
    ALL_TYPES,
    SCOPE_ROLE_NAME_MAX_LENGTH,
    SCOPE_ROLE_OPERATION_HINTS,
    SCOPE_ROLE_TYPE_COVERAGE_OPTIONS,
    ScopeRole,
    ScopeRoleForm,
    ScopeRolePayload,
    ScopeRoleTypeOption
} from '../../models/scope-role.model';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { ScopeRoleService } from '../../services/scope-role.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import { fieldAccessRequiredValidator, notBlankValidator } from '../../utils/access-validators.utils';
import { getScopeRoleChanges, isAllTypes } from '../../utils/scope-role.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-scope-role-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './scope-role-modal.component.html',
    styleUrls: ['./scope-role-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeRoleModalComponent implements OnInit {
    /** Set before open to edit; left null to create. */
    public scopeRole: ScopeRole | null = null;
    /** Types the caller may read. */
    public typeOptions: ScopeRoleTypeOption[] = [];
    public fieldClasses: FieldClass[] = [];

    public readonly activeModal = inject(NgbActiveModal);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly operations = ACCESS_OPERATIONS;
    public readonly operationLabels = ACCESS_OPERATION_LABELS;
    public readonly operationHints = SCOPE_ROLE_OPERATION_HINTS;
    public readonly typeCoverageOptions = SCOPE_ROLE_TYPE_COVERAGE_OPTIONS;
    public readonly isSaving = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public selectableTypes: ScopeRoleTypeOption[] = [];

    public readonly form: ScopeRoleForm = new FormGroup({
        name: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, notBlankValidator, Validators.maxLength(SCOPE_ROLE_NAME_MAX_LENGTH)]
        }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        allTypes: new FormControl(false, { nonNullable: true }),
        types: new FormControl<number[]>([], { nonNullable: true }),
        operations: new FormControl<AccessOperation[]>([], { nonNullable: true }),
        write_regular_fields: new FormControl(false, { nonNullable: true }),
        field_classes: new FormControl<string[]>([], { nonNullable: true }),
        comment: createCommentControl()
    }, { validators: fieldAccessRequiredValidator });

    public get isEditMode(): boolean {
        return this.scopeRole !== null;
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.selectableTypes = this.typeOptions;

        if (this.scopeRole) {
            this.patchForm(this.scopeRole);
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onTypeCoverageChange(allTypes: boolean): void {
        this.form.controls.allTypes.setValue(allTypes);
        this.form.controls.allTypes.markAsDirty();
    }


    public onOperationChange(operation: AccessOperation, checked: boolean): void {
        const selected = this.form.controls.operations.value;
        const next = checked ? [...selected, operation] : selected.filter(value => value !== operation);

        this.form.controls.operations.setValue(ACCESS_OPERATIONS.filter(value => next.includes(value)));
        this.form.controls.operations.markAsDirty();
    }


    public onSubmit(): void {
        if (this.isSaving()) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        const payload = this.buildPayload();
        const request$ = this.buildRequest(payload);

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
                if (!saved) {
                    return;
                }

                this.toastService.success(this.isEditMode
                    ? `Scope role "${saved.name}" was saved.`
                    : `Scope role "${saved.name}" was created.`);
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(error?.error?.message || 'The scope role could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public isOperationSelected(operation: AccessOperation): boolean {
        return this.form.controls.operations.value.includes(operation);
    }


    public nameError(): string {
        const control = this.form.controls.name;

        if (!control.touched || control.valid) {
            return '';
        }

        return control.hasError('maxlength')
            ? `Use at most ${SCOPE_ROLE_NAME_MAX_LENGTH} characters.`
            : 'Enter a name.';
    }


    public descriptionError(): string {
        const control = this.form.controls.description;

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }


    /** Shown once the user has changed the form, or straight away for an existing role. */
    public fieldAccessError(): string {
        if (!this.form.hasError('fieldAccessRequired') || !(this.form.dirty || this.form.touched || this.isEditMode)) {
            return '';
        }

        return 'Turn on regular fields or select at least one field class.';
    }


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private patchForm(scopeRole: ScopeRole): void {
        const allTypes = isAllTypes(scopeRole.types);
        const typeIds = allTypes ? [] : scopeRole.types as number[];
        const knownIds = new Set(this.typeOptions.map(option => option.public_id));
        const unknownTypes = typeIds
            .filter(typeId => !knownIds.has(typeId))
            .map(typeId => ({ public_id: typeId, label: `Type ${typeId}` }));

        this.selectableTypes = [...this.typeOptions, ...unknownTypes];
        this.form.patchValue({
            name: scopeRole.name,
            description: scopeRole.description,
            allTypes,
            types: typeIds,
            operations: scopeRole.operations,
            write_regular_fields: scopeRole.write_regular_fields,
            field_classes: scopeRole.field_classes
        });
    }


    private buildPayload(): ScopeRolePayload {
        const value = this.form.getRawValue();

        return {
            name: value.name.trim(),
            description: value.description,
            types: value.allTypes ? ALL_TYPES : value.types,
            operations: value.operations,
            write_regular_fields: value.write_regular_fields,
            field_classes: value.field_classes
        };
    }


    /** Null when an edit changes nothing. */
    private buildRequest(payload: ScopeRolePayload): Observable<ScopeRole | null> | null {
        const comment = this.form.controls.comment.value;

        if (!this.scopeRole) {
            return this.scopeRoleService.postScopeRole(payload, comment);
        }

        const publicId = this.scopeRole.public_id;
        const changes = getScopeRoleChanges(this.scopeRole, payload);

        if (!Object.keys(changes).length) {
            return null;
        }

        return this.safeguardService.withUnrestrictConfirm(
            unrestrict => this.scopeRoleService.putScopeRole(publicId, changes, unrestrict, comment),
            new Map(this.selectableTypes.map(option => [option.public_id, option.label]))
        );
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
