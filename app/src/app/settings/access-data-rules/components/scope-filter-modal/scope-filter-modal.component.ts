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
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import { ScopeCondition } from '../../models/scope-condition.model';
import {
    SCOPE_FILTER_NAME_MAX_LENGTH,
    ScopeFilter,
    ScopeFilterForm,
    ScopeFilterPayload
} from '../../models/scope-filter.model';
import { ScopeFilterService } from '../../services/scope-filter.service';
import { notBlankValidator } from '../../utils/access-validators.utils';
import { describeScope } from '../../utils/scope-condition.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Saves the assignment's conditions as a new filter, or edits a filter; closes with the stored filter. */
@Component({
    selector: 'app-scope-filter-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './scope-filter-modal.component.html',
    styleUrls: ['./scope-filter-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeFilterModalComponent implements OnInit {
    /** Set before open to edit; left null to create from `scope`. */
    public scopeFilter: ScopeFilter | null = null;
    /** Create: the conditions to save. Edit: the assignment's conditions offered to replace the filter's. */
    public scope: ScopeCondition[] | null = null;
    public fieldLabels: ReadonlyMap<string, string> = new Map();

    public readonly activeModal = inject(NgbActiveModal);
    private readonly scopeFilterService = inject(ScopeFilterService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isSaving = signal(false);

    public readonly form: ScopeFilterForm = new FormGroup({
        name: new FormControl('', {
            nonNullable: true,
            validators: [Validators.required, notBlankValidator, Validators.maxLength(SCOPE_FILTER_NAME_MAX_LENGTH)]
        }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        replaceScope: new FormControl(false, { nonNullable: true })
    });

    public readonly replacesScope = toSignal(this.form.controls.replaceScope.valueChanges, { initialValue: false });

    public get isEditMode(): boolean {
        return this.scopeFilter !== null;
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        if (this.scopeFilter) {
            this.form.patchValue({ name: this.scopeFilter.name, description: this.scopeFilter.description });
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

        const filter = this.scopeFilter;
        const changes = filter ? this.changesOf(filter) : null;

        if (filter && changes && !Object.keys(changes).length) {
            this.activeModal.dismiss();
            return;
        }

        const request$ = filter && changes
            ? this.scopeFilterService.putScopeFilter(filter.public_id, changes)
            : this.scopeFilterService.postScopeFilter(this.newFilter());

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
                    ? `Scope filter "${saved.name}" was saved.`
                    : `Scope filter "${saved.name}" was created.`);
                this.activeModal.close(saved);
            },
            error: error => this.toastService.error(error?.error?.message || 'The scope filter could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public describe(scope: ScopeCondition[]): string {
        return describeScope(scope, this.fieldLabels);
    }


    public nameError(): string {
        const control = this.form.controls.name;

        if (!control.touched || control.valid) {
            return '';
        }

        return control.hasError('maxlength')
            ? `Use at most ${SCOPE_FILTER_NAME_MAX_LENGTH} characters.`
            : 'Enter a name.';
    }


    public descriptionError(): string {
        const control = this.form.controls.description;

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private newFilter(): ScopeFilterPayload {
        const { name, description } = this.form.getRawValue();

        return { name: name.trim(), description, scope: this.scope ?? [] };
    }


    /** PUT keeps every key it does not receive. */
    private changesOf(filter: ScopeFilter): Partial<ScopeFilterPayload> {
        const { name, description, replaceScope } = this.form.getRawValue();
        const changes: Partial<ScopeFilterPayload> = {};

        if (name.trim() !== filter.name) {
            changes.name = name.trim();
        }

        if (description !== filter.description) {
            changes.description = description;
        }

        if (replaceScope && this.scope) {
            changes.scope = this.scope;
        }

        return changes;
    }
}
