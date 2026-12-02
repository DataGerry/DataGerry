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
import { AccessHistorySettingsForm, MAX_RETENTION_DAYS } from '../../models/access-history.model';
import { AccessHistoryService } from '../../services/access-history.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import { retentionDaysValidator } from '../../utils/access-history.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-access-history-settings-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './access-history-settings-modal.component.html',
    styleUrls: ['./access-history-settings-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessHistorySettingsModalComponent implements OnInit {
    public readonly activeModal = inject(NgbActiveModal);
    private readonly historyService = inject(AccessHistoryService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isSaving = signal(false);
    public readonly isLoaded = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly maxRetentionDays = MAX_RETENTION_DAYS;

    public readonly form: AccessHistorySettingsForm = new FormGroup({
        keepAll: new FormControl(true, { nonNullable: true }),
        retention_days: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, retentionDaysValidator]
        }),
        comment: createCommentControl()
    });

    private storedDays = 0;

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.form.controls.keepAll.valueChanges.pipe(takeUntilDestroyed(this.destroyRef))
            .subscribe(keepAll => this.toggleRetentionDays(keepAll));
        this.toggleRetentionDays(true);
        this.loadSettings();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSubmit(): void {
        if (this.isSaving() || !this.isLoaded()) {
            return;
        }

        if (this.form.invalid) {
            this.form.markAllAsTouched();
            return;
        }

        const { keepAll, retention_days, comment } = this.form.getRawValue();
        const retentionDays = keepAll ? 0 : Number(retention_days);

        if (retentionDays === this.storedDays) {
            this.closeUnchanged(comment);
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.historyService.putSettings({ retention_days: retentionDays }, comment).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: () => {
                this.toastService.success('The retention setting was saved.');
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(error?.error?.message || 'The retention setting could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public retentionDaysError(): string {
        const control = this.form.controls.retention_days;

        if (!control.touched || control.valid || control.disabled) {
            return '';
        }

        return control.hasError('required')
            ? 'Enter the number of days.'
            : `Enter a whole number from 1 to ${MAX_RETENTION_DAYS}.`;
    }


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadSettings(): void {
        this.loaderService.show();

        this.historyService.getSettings().pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: settings => {
                this.storedDays = settings?.retention_days ?? 0;
                this.form.patchValue({
                    keepAll: this.storedDays === 0,
                    retention_days: this.storedDays > 0 ? String(this.storedDays) : ''
                });
                this.isLoaded.set(true);
            },
            error: error => {
                this.toastService.error(error?.error?.message || 'The retention setting could not be loaded.');
                this.activeModal.dismiss();
            }
        });
    }


    private toggleRetentionDays(keepAll: boolean): void {
        const control = this.form.controls.retention_days;

        if (keepAll) {
            control.disable({ emitEvent: false });
        } else {
            control.enable({ emitEvent: false });
        }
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
