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
import { Observable, finalize, from, map, of, switchMap, tap } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import {
    ALL_OBJECTS_SCOPE,
    Assignment,
    AssignmentForm,
    AccessChangeReview,
    AssignmentGroupOption,
    AssignmentPayload,
    TypeAccessChange
} from '../../models/assignment.model';
import { ScopeRole, ScopeRoleTypeOption } from '../../models/scope-role.model';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { AssignmentService } from '../../services/assignment.service';
import { opensTypesMessage, restrictsTypesMessage } from '../../utils/access-types.utils';
import { getAssignmentChanges, getTypeAccessChange } from '../../utils/assignment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'app-assignment-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './assignment-modal.component.html',
    styleUrls: ['./assignment-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentModalComponent implements OnInit {
    /** Set before open to edit; left null to create. */
    public assignment: Assignment | null = null;
    public groups: AssignmentGroupOption[] = [];
    public scopeRoles: ScopeRole[] = [];
    /** Types the caller may read. */
    public typeOptions: ScopeRoleTypeOption[] = [];

    public readonly activeModal = inject(NgbActiveModal);
    private readonly assignmentService = inject(AssignmentService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly isSaving = signal(false);
    public selectableGroups: AssignmentGroupOption[] = [];
    public selectableRoles: ScopeRole[] = [];

    public readonly form: AssignmentForm = new FormGroup({
        group_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        role_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        })
    });

    public get isEditMode(): boolean {
        return this.assignment !== null;
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.selectableGroups = this.groups;
        this.selectableRoles = this.scopeRoles;

        if (this.assignment) {
            this.patchForm(this.assignment);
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

        const payload = this.buildPayload();
        const changes = this.assignment ? getAssignmentChanges(this.assignment, payload) : payload;

        if (!Object.keys(changes).length) {
            this.activeModal.dismiss();
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.reviewAccessChange(payload).pipe(
            switchMap(review => review.confirmed ? this.save(changes, review.opensTypes) : of(null)),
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

                this.toastService.success(this.isEditMode ? 'The assignment was saved.' : 'The assignment was created.');
                this.activeModal.close('saved');
            },
            error: error => this.toastService.error(error?.error?.message || 'The assignment could not be saved.')
        });
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public groupError(): string {
        const control = this.form.controls.group_id;

        return control.touched && control.invalid ? 'Select a user group.' : '';
    }


    public roleError(): string {
        const control = this.form.controls.role_id;

        return control.touched && control.invalid ? 'Select a scope role.' : '';
    }


    public descriptionError(): string {
        const control = this.form.controls.description;

        return control.touched && control.hasError('maxlength')
            ? `Use at most ${ACCESS_DESCRIPTION_MAX_LENGTH} characters.`
            : '';
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** Keeps a stored group or role the option lists no longer hold selectable. */
    private patchForm(assignment: Assignment): void {
        if (!this.groups.some(group => group.public_id === assignment.group_id)) {
            this.selectableGroups = [...this.groups, { public_id: assignment.group_id, label: `Group ${assignment.group_id}` }];
        }

        if (!this.scopeRoles.some(role => role.public_id === assignment.role_id)) {
            this.selectableRoles = [...this.scopeRoles, {
                public_id: assignment.role_id,
                name: `Scope role ${assignment.role_id}`,
                description: '',
                types: [],
                operations: [],
                write_regular_fields: false,
                field_classes: []
            }];
        }

        this.form.setValue({
            group_id: assignment.group_id,
            role_id: assignment.role_id,
            description: assignment.description
        });
    }


    private buildPayload(): AssignmentPayload {
        const value = this.form.getRawValue();

        return {
            group_id: value.group_id as number,
            role_id: value.role_id as number,
            scope: ALL_OBJECTS_SCOPE,
            description: value.description
        };
    }


    /** Opening Types the dialog already confirmed sends unrestrict directly; the backend may still ask for more. */
    private save(changes: Partial<AssignmentPayload>, unrestrict: boolean): Observable<Assignment | null> {
        const assignment = this.assignment;
        const send = (confirmed: boolean) => assignment
            ? this.assignmentService.putAssignment(assignment.public_id, changes, confirmed)
            : this.assignmentService.postAssignment(changes as AssignmentPayload, confirmed);

        return unrestrict ? send(true) : this.safeguardService.withUnrestrictConfirm(send, this.typeLabels());
    }


    /** A new role can restrict Types for every group and a replaced one can open them, so the dialog asks once. */
    private reviewAccessChange(payload: AssignmentPayload): Observable<AccessChangeReview> {
        if (payload.role_id === this.assignment?.role_id) {
            return of({ confirmed: true, opensTypes: false });
        }

        return this.assignmentService.getList({ limit: 0 }).pipe(
            map(response => {
                const others = response.results.filter(assignment => assignment.public_id !== this.assignment?.public_id);

                return getTypeAccessChange(
                    response.results,
                    [...others, { ...payload, public_id: this.assignment?.public_id ?? 0 }],
                    new Map(this.scopeRoles.map(scopeRole => [scopeRole.public_id, scopeRole])),
                    this.typeOptions.map(option => option.public_id)
                );
            }),
            switchMap(change => this.confirmAccessChange(change))
        );
    }


    private confirmAccessChange({ restricted, opened }: TypeAccessChange): Observable<AccessChangeReview> {
        if (!restricted.length && !opened.length) {
            return of({ confirmed: true, opensTypes: false });
        }

        const labels = this.typeLabels();
        const messages = [
            restricted.length ? restrictsTypesMessage(restricted, labels) : '',
            opened.length ? opensTypesMessage(opened, labels) : ''
        ].filter(Boolean);
        const title = restricted.length && opened.length
            ? 'Change access to Types'
            : restricted.length ? 'Restrict Types' : 'Open Types to every user group';

        this.loaderService.hide();

        return from(this.safeguardService.confirm(title, `${messages.join(' ')} Continue?`, 'Continue')).pipe(
            tap(() => this.loaderService.show()),
            map(confirmed => ({ confirmed, opensTypes: opened.length > 0 }))
        );
    }


    private typeLabels(): Map<number, string> {
        return new Map(this.typeOptions.map(option => [option.public_id, option.label]));
    }
}
