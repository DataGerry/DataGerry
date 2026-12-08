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
import { finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import {
    FIELD_CLASS_LABEL_MAX_LENGTH,
    FIELD_CLASS_NAME_PATTERN,
    FieldClass,
    FieldClassForm,
    RESERVED_FIELD_CLASS_NAME
} from '../../models/field-class.model';
import { FieldClassService } from '../../services/field-class.service';
import { ACCESS_COMMENT_HINT, commentError, createCommentControl } from '../../utils/access-comment.utils';
import { notBlankValidator, reservedValueValidator } from '../../utils/access-validators.utils';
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

    public readonly activeModal = inject(NgbActiveModal);
    private readonly fieldClassService = inject(FieldClassService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isSaving = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;

    public readonly form: FieldClassForm = new FormGroup({
        name: new FormControl('', {
            nonNullable: true,
            validators: [
                Validators.required,
                Validators.pattern(FIELD_CLASS_NAME_PATTERN),
                reservedValueValidator(RESERVED_FIELD_CLASS_NAME)
            ]
        }),
        label: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, notBlankValidator, Validators.maxLength(FIELD_CLASS_LABEL_MAX_LENGTH)]
        }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        comment: createCommentControl()
    });

    public get isEditMode(): boolean {
        return this.fieldClass !== null;
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        if (this.fieldClass) {
            this.form.patchValue({
                name: this.fieldClass.name,
                label: this.fieldClass.label,
                description: this.fieldClass.description
            });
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

        const { name, label, description, comment } = this.form.getRawValue();
        const trimmedLabel = label.trim();
        const request$ = this.fieldClass
            ? this.fieldClassService.putFieldClass(this.fieldClass.public_id, { label: trimmedLabel, description }, comment)
            : this.fieldClassService.postFieldClass({ name, label: trimmedLabel, description }, comment);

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
                    ? `Field class "${saved.label}" was saved.`
                    : `Field class "${saved.label}" was created.`);
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(error?.error?.message || 'The field class could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public nameError(): string {
        const control = this.form.controls.name;

        if (!control.touched || control.valid) {
            return '';
        }

        if (control.hasError('required')) {
            return 'Enter a name.';
        }

        if (control.hasError('reserved')) {
            return `"${RESERVED_FIELD_CLASS_NAME}" is reserved for the built-in field class.`;
        }

        return 'Start with a lowercase letter, then use up to 63 lowercase letters, digits, "-" or "_".';
    }


    public labelError(): string {
        const control = this.form.controls.label;

        if (!control.touched || control.valid) {
            return '';
        }

        return control.hasError('maxlength')
            ? `Use at most ${FIELD_CLASS_LABEL_MAX_LENGTH} characters.`
            : 'Enter a label.';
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
}
