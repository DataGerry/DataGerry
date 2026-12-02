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
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { FieldClass } from '../../models/field-class.model';
import {
    FieldClassOption,
    FieldProtectionForm,
    FieldProtectionRow,
    FieldProtectionUpdate,
    MAX_PATTERN_SAMPLES,
    MAX_PATTERN_SAMPLE_LENGTH,
    PATTERN_VERDICT_LABELS,
    PatternTestResult
} from '../../models/field-protection.model';
import { FieldProtectionService } from '../../services/field-protection.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import { describeSource, fieldClassOptions } from '../../utils/field-protection.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-field-protection-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './field-protection-modal.component.html',
    styleUrls: ['./field-protection-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class FieldProtectionModalComponent implements OnInit {
    public row: FieldProtectionRow;
    public fieldClasses: FieldClass[] = [];
    public typeLabels: ReadonlyMap<number, string> = new Map();

    public readonly activeModal = inject(NgbActiveModal);
    private readonly fieldProtectionService = inject(FieldProtectionService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly verdictLabels = PATTERN_VERDICT_LABELS;
    public readonly isSaving = signal(false);
    public readonly isTesting = signal(false);
    public readonly testResults = signal<PatternTestResult[]>([]);
    public readonly testError = signal('');
    public classOptions: FieldClassOption[] = [];
    public sourceText = '';
    public reachText = '';

    public readonly form: FieldProtectionForm = new FormGroup({
        protection: new FormControl<string | null>(null),
        audit_relevant: new FormControl(false, { nonNullable: true }),
        required: new FormControl(false, { nonNullable: true }),
        regex: new FormControl('', { nonNullable: true }),
        comment: createCommentControl()
    });
    public readonly samples = new FormControl('', { nonNullable: true });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.classOptions = this.withStoredClass(fieldClassOptions(this.fieldClasses));
        this.sourceText = describeSource(this.row);
        this.reachText = this.row.reach.map(typeId => this.typeLabels.get(typeId) ?? `Type ${typeId}`).join(', ');
        this.form.patchValue({
            protection: this.row.protection,
            audit_relevant: this.row.audit_relevant,
            required: this.row.required,
            regex: this.row.regex ?? ''
        });
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onTestPattern(): void {
        const regex = this.form.controls.regex.value.trim();
        const samples = this.samples.value.split('\n').filter(sample => sample.length > 0);

        this.testResults.set([]);
        this.testError.set(this.testInputError(regex, samples));

        if (this.testError() || this.isTesting()) {
            return;
        }

        this.isTesting.set(true);
        this.loaderService.show();

        this.fieldProtectionService.testPattern(regex, samples).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isTesting.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: results => this.testResults.set(results),
            error: error => this.testError.set(error?.error?.message || 'The pattern could not be tested.')
        });
    }


    public onSubmit(): void {
        if (this.isSaving()) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        const update = this.buildUpdate();

        if (!update) {
            this.closeUnchanged(this.form.controls.comment.value);
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.fieldProtectionService.updateField(update, this.form.controls.comment.value).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: saved => {
                this.toastService.success(`The field "${saved.label || saved.name}" was saved.`);
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(error?.error?.message || 'The field could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Null when nothing changed. */
    private buildUpdate(): FieldProtectionUpdate | null {
        const value = this.form.getRawValue();
        const regex = value.regex.trim() || null;
        const update: FieldProtectionUpdate = { source: this.row.source, source_id: this.row.source_id, name: this.row.name };
        let changed = false;

        if (value.protection !== this.row.protection) {
            update.protection = value.protection;
            changed = true;
        }

        if (value.audit_relevant !== this.row.audit_relevant) {
            update.audit_relevant = value.audit_relevant;
            changed = true;
        }

        if (value.required !== this.row.required) {
            update.required = value.required;
            changed = true;
        }

        if (regex !== (this.row.regex || null)) {
            update.regex = regex;
            changed = true;
        }

        return changed ? update : null;
    }


    /** A class deleted or not yet listed still shows by its name. */
    private withStoredClass(options: FieldClassOption[]): FieldClassOption[] {
        const stored = this.row.protection;

        return stored && !options.some(option => option.name === stored)
            ? [...options, { name: stored, label: stored }]
            : options;
    }


    private testInputError(regex: string, samples: string[]): string {
        if (!regex) {
            return 'Enter a pattern first.';
        }

        if (!samples.length) {
            return 'Enter at least one sample value.';
        }

        if (samples.length > MAX_PATTERN_SAMPLES) {
            return `Test at most ${MAX_PATTERN_SAMPLES} values at once.`;
        }

        return samples.some(sample => sample.length > MAX_PATTERN_SAMPLE_LENGTH)
            ? `Keep each value under ${MAX_PATTERN_SAMPLE_LENGTH} characters.`
            : '';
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
