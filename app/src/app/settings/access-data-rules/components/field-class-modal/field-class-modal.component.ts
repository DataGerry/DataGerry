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
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { Observable, concatMap, finalize, forkJoin, from, last, map, of } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import {
    FIELD_CLASS_MAX_PICKED_FIELDS,
    FIELD_CLASS_NAME_MAX_LENGTH,
    FieldClass,
    FieldClassFieldOption,
    FieldClassForm
} from '../../models/field-class.model';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import { FieldProtectionUpdate } from '../../models/field-protection.model';
import { FieldClassService } from '../../services/field-class.service';
import { FieldProtectionService } from '../../services/field-protection.service';
import { ACCESS_COMMENT_HINT, commentError, createCommentControl } from '../../utils/access-comment.utils';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { fieldClassNameValidator, notBlankValidator } from '../../utils/access-validators.utils';
import {
    fieldKeysWithClass,
    matchesFieldClassFieldOption,
    toFieldClassFieldOptions
} from '../../utils/field-protection.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-field-class-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './field-class-modal.component.html',
    styleUrls: ['./field-class-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldClassModalComponent implements OnInit {
    /** Set before open to edit; left null to create. */
    public fieldClass: FieldClass | null = null;
    /** Offers the class's fields and the regular ones; needs the Field Protection right. */
    public canPickFields = false;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly fieldProtectionService = inject(FieldProtectionService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isSaving = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly fieldOptions = signal<FieldClassFieldOption[]>([]);
    public readonly fieldsLoading = signal(false);
    public readonly fieldSearch = matchesFieldClassFieldOption;
    /** The class's fields when the dialog opened, to save only what changed. */
    private initialFieldKeys: string[] = [];

    public readonly form: FieldClassForm = new FormGroup({
        name: new FormControl('', {
            nonNullable: true,
            validators: [
                Validators.required,
                notBlankValidator,
                fieldClassNameValidator,
                Validators.maxLength(FIELD_CLASS_NAME_MAX_LENGTH)
            ]
        }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        fields: new FormControl<string[]>([], {
            nonNullable: true,
            validators: [Validators.maxLength(FIELD_CLASS_MAX_PICKED_FIELDS)]
        }),
        comment: createCommentControl()
    });

    private readonly optionsByKey = computed(() => new Map(this.fieldOptions().map(option => [option.key, option])));

    public get isEditMode(): boolean {
        return this.fieldClass !== null;
    }

    public get showsFieldPicker(): boolean {
        return this.canPickFields;
    }

    public get fieldsHint(): string {
        return this.isEditMode
            ? 'Fields in this class. A field you remove becomes a regular field again.'
            : 'Optional. Fields without a class that get this class now. Set their audit flag, required and pattern under Field Protection.';
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        if (this.fieldClass) {
            this.form.patchValue({ name: this.fieldClass.name, description: this.fieldClass.description });
            this.form.controls.name.disable();
        }

        if (this.showsFieldPicker) {
            this.loadFieldOptions();
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSubmit(): void {
        if (this.isSaving()) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.buildRequest().pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: message => {
                this.toastService.success(message);
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The field class could not be saved.'))
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public nameError(): string {
        const control = this.form.controls.name;

        if (!control.touched || control.valid) {
            return '';
        }

        if (control.hasError('maxlength')) {
            return `Use at most ${FIELD_CLASS_NAME_MAX_LENGTH} characters.`;
        }

        if (control.hasError('edgeWhitespace')) {
            return 'Remove the spaces at the start or the end.';
        }

        return control.hasError('reservedName') ? '"system" is reserved for the server.' : 'Enter a name.';
    }


    public descriptionError(): string {
        const control = this.form.controls.description;

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }


    public fieldsError(): string {
        return this.form.controls.fields.hasError('maxlength')
            ? `Pick at most ${FIELD_CLASS_MAX_PICKED_FIELDS} fields at once.`
            : '';
    }


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Emits the success message. */
    private buildRequest(): Observable<string> {
        const { name, description, fields, comment } = this.form.getRawValue();

        if (this.fieldClass) {
            const fieldClass = this.fieldClass;

            return this.fieldClassService.putFieldClass(fieldClass.public_id, { description }, comment).pipe(
                concatMap(() => this.saveFieldChanges(fieldClass.name, fields, comment)),
                map(() => `Field class "${fieldClass.name}" was saved.`)
            );
        }

        const picked = fields.map(key => this.optionsByKey().get(key)?.ref).filter(ref => ref !== undefined);
        const payload = picked.length ? { name, description, fields: picked } : { name, description };

        return this.fieldClassService.postFieldClass(payload, comment).pipe(
            map(response => this.createdMessage(response.raw.name, response.changed_fields?.length ?? 0))
        );
    }


    private loadFieldOptions(): void {
        this.fieldsLoading.set(true);
        this.loaderService.show();

        forkJoin({
            rows: this.fieldProtectionService.getRows(),
            typeLabels: this.typeOptionsService.getTypeLabels()
        }).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.fieldsLoading.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ rows, typeLabels }) => {
                const className = this.fieldClass?.name ?? null;

                this.fieldOptions.set(toFieldClassFieldOptions(rows, typeLabels, className));

                if (className) {
                    this.initialFieldKeys = fieldKeysWithClass(rows, className);
                    this.form.controls.fields.setValue(this.initialFieldKeys);
                }
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The fields could not be loaded.'))
        });
    }


    /** One request per changed field, in order; the server has no bulk call. */
    private saveFieldChanges(className: string, pickedKeys: string[], comment: string): Observable<unknown> {
        const picked = new Set(pickedKeys);
        const initial = new Set(this.initialFieldKeys);
        const updates: FieldProtectionUpdate[] = [
            ...pickedKeys.filter(key => !initial.has(key)).map(key => this.toUpdate(key, className)),
            ...this.initialFieldKeys.filter(key => !picked.has(key)).map(key => this.toUpdate(key, null))
        ].filter(update => update !== null);

        if (!updates.length) {
            return of(null);
        }

        return from(updates).pipe(
            concatMap(update => this.fieldProtectionService.updateField(update, comment)),
            last()
        );
    }


    private toUpdate(key: string, protection: string | null): FieldProtectionUpdate | null {
        const ref = this.optionsByKey().get(key)?.ref;

        return ref ? { ...ref, protection } : null;
    }


    private createdMessage(name: string, fieldCount: number): string {
        if (!fieldCount) {
            return `Field class "${name}" was created.`;
        }

        return fieldCount === 1
            ? `Field class "${name}" was created and given to 1 field.`
            : `Field class "${name}" was created and given to ${fieldCount} fields.`;
    }
}
