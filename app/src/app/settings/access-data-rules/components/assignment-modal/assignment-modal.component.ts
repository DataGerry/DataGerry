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
import { DOCUMENT } from '@angular/common';
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    OnInit,
    computed,
    inject,
    signal,
    viewChild
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal, NgbDropdownModule } from '@ng-bootstrap/ng-bootstrap';
import { Observable, catchError, finalize, forkJoin, from, map, merge, of, shareReplay, startWith, switchMap, tap } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ADMIN_GROUP_ID } from 'src/app/core/models/user-group.model';
import { ACCESS_DESCRIPTION_MAX_LENGTH } from '../../models/access-limits.model';
import {
    ALL_OBJECTS_SCOPE,
    ASSIGNMENT_SCOPE_MODE_OPTIONS,
    Assignment,
    AssignmentForm,
    AssignmentGroupOption,
    AssignmentPayload,
    AssignmentScope
} from '../../models/assignment.model';
import { AssignmentSimulation, AssignmentSimulationRequest } from '../../models/assignment-simulation.model';
import { ScopeCatalogue, ScopeCondition, ScopeRowForm, ScopeTypeFields } from '../../models/scope-condition.model';
import { ScopeRole, ScopeRoleTypeOption } from '../../models/scope-role.model';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { AccessTypeOptionsService } from '../../services/access-type-options.service';
import { AssignmentPreviewDialogService } from '../../services/assignment-preview-dialog.service';
import { AssignmentService } from '../../services/assignment.service';
import { ScopeCatalogueService } from '../../services/scope-catalogue.service';
import { ScopeFilterDialogService } from '../../services/scope-filter-dialog.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { getAssignmentChanges } from '../../utils/assignment.utils';
import { conditionToRow, rowsToScope } from '../../utils/scope-condition.utils';
import { buildScopeFieldOptions } from '../../utils/scope-field-options.utils';
import { isAllTypes } from '../../utils/scope-role.utils';
import { ScopeBuilderComponent } from '../scope-builder/scope-builder.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const INCOMPLETE_CONDITIONS = 'Complete every condition or remove it.';

@Component({
    selector: 'app-assignment-modal',
    imports: [CoreModule, ReactiveFormsModule, NgbDropdownModule, ScopeBuilderComponent],
    templateUrl: './assignment-modal.component.html',
    styleUrls: ['./assignment-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentModalComponent implements OnInit {
    /** Set before open to edit; left null to create. */
    public assignment: Assignment | null = null;
    public groups: AssignmentGroupOption[] = [];
    /** The roles the caller may hand out. */
    public scopeRoles: ScopeRole[] = [];
    /** Types the caller may read. */
    public typeOptions: ScopeRoleTypeOption[] = [];
    /** Shows saving, editing and deleting scope filters; a delegate may only load them. */
    public canEditFilters = false;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly assignmentService = inject(AssignmentService);
    private readonly catalogueService = inject(ScopeCatalogueService);
    private readonly typeOptionsService = inject(AccessTypeOptionsService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly scopeFilterDialogs = inject(ScopeFilterDialogService);
    private readonly previewDialog = inject(AssignmentPreviewDialogService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);
    private readonly document = inject(DOCUMENT);

    public readonly scopeModeOptions = ASSIGNMENT_SCOPE_MODE_OPTIONS;
    public readonly isSaving = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly catalogue = signal<ScopeCatalogue | null>(null);
    public readonly checkMessage = signal<{ valid: boolean; text: string } | null>(null);
    public readonly scopeError = signal('');
    public readonly isFilterMenuOpen = signal(false);
    public selectableGroups: AssignmentGroupOption[] = [];
    public selectableRoles: ScopeRole[] = [];
    public typeLabels: ReadonlyMap<number, string> = new Map();

    public readonly form: AssignmentForm = new FormGroup({
        group_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        role_id: new FormControl<number | null>(null, { validators: [Validators.required] }),
        allObjects: new FormControl(true, { nonNullable: true }),
        description: new FormControl('', {
            nonNullable: true,
            validators: [Validators.maxLength(ACCESS_DESCRIPTION_MAX_LENGTH)]
        }),
        comment: createCommentControl()
    });
    public readonly scopeRows = new FormArray<ScopeRowForm>([]);

    /** Ticks on every form or condition change, so computed checks rerun. */
    private readonly formChanged = toSignal(
        merge(this.form.valueChanges, this.form.statusChanges, this.scopeRows.valueChanges).pipe(
            startWith(null),
            map(() => ({}))
        ),
        { requireSync: true }
    );

    public readonly previewBlockedReason = computed(() => {
        this.formChanged();

        if (this.form.controls.group_id.value === null || this.form.controls.role_id.value === null) {
            return 'Please select a user group and a scope role first.';
        }

        return this.buildScope() === null ? 'Please complete every condition or remove it first.' : '';
    });

    public readonly submitBlockedReason = computed(() => {
        this.formChanged();

        return this.previewBlockedReason() || (this.form.valid ? '' : 'Please fix the highlighted fields first.');
    });

    private readonly filterButton = viewChild('filterButton', { read: ElementRef<HTMLElement> });
    private readonly roleId = signal<number | null>(null);
    private readonly typeFields = signal<ScopeTypeFields[]>([]);
    private typeFields$: Observable<ScopeTypeFields[]> | null = null;
    private replacingRows = false;

    public readonly fieldOptions = computed(() => {
        const catalogue = this.catalogue();
        const role = this.selectableRoles.find(scopeRole => scopeRole.public_id === this.roleId());

        if (!catalogue || !role) {
            return [];
        }

        const types = isAllTypes(role.types)
            ? this.typeFields()
            : this.typeFields().filter(type => (role.types as number[]).includes(type.public_id));

        return buildScopeFieldOptions(types, catalogue);
    });

    private readonly fieldsByName = computed(() => new Map(this.fieldOptions().map(field => [field.name, field])));
    private readonly fieldLabels = computed(() => new Map(this.fieldOptions().map(field => [field.name, field.label])));

    public get isEditMode(): boolean {
        return this.assignment !== null;
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.selectableGroups = this.groups.filter(
            group => group.public_id !== ADMIN_GROUP_ID || group.public_id === this.assignment?.group_id
        );
        this.selectableRoles = this.scopeRoles;
        this.typeLabels = new Map(this.typeOptions.map(option => [option.public_id, option.label]));

        if (this.assignment) {
            this.patchForm(this.assignment);
        }

        this.form.controls.role_id.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(roleId => {
            this.roleId.set(roleId);
            this.checkMessage.set(null);
        });
        this.scopeRows.valueChanges.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
            if (!this.replacingRows) {
                this.checkMessage.set(null);
            }
        });
        this.roleId.set(this.form.controls.role_id.value);

        this.loadScopeOptions(this.assignment?.scope ?? ALL_OBJECTS_SCOPE);
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onScopeModeChange(allObjects: boolean): void {
        if (this.form.controls.allObjects.value === allObjects) {
            return;
        }

        this.form.controls.allObjects.setValue(allObjects);
        this.checkMessage.set(null);
        this.scopeError.set('');

        if (!allObjects) {
            this.loadScopeOptions([]);
        }
    }


    /** Replaces the rows with the scope as the server would store it. */
    public onCheck(): void {
        const roleId = this.form.controls.role_id.value;
        const scope = this.buildScope();

        if (roleId === null || scope === null || scope === ALL_OBJECTS_SCOPE) {
            this.form.controls.role_id.markAsTouched();
            this.scopeError.set(roleId === null ? '' : INCOMPLETE_CONDITIONS);
            return;
        }

        this.scopeError.set('');
        this.loaderService.show();

        this.assignmentService.checkScope({ role_id: roleId, scope }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: checked => {
                if (Array.isArray(checked.scope)) {
                    this.setRows(checked.scope);
                }

                this.checkMessage.set({ valid: true, text: 'The conditions are valid.' });
            },
            error: error => this.checkMessage.set({
                valid: false,
                text: error?.status === 400 && error?.error?.message
                    ? error.error.message
                    : 'The conditions could not be checked.'
            })
        });
    }


    /** Replaces the rows with a copy of the filter's conditions, then checks them against the role. */
    public onLoadFilter(): void {
        const scope = this.buildScope();

        this.scopeFilterDialogs.pick({
            canEdit: this.canEditFilters,
            fieldLabels: this.fieldLabels(),
            currentScope: Array.isArray(scope) ? scope : null
        }).then(scopeFilter => {
            if (!scopeFilter) {
                return;
            }

            this.setRows(scopeFilter.scope);
            this.checkMessage.set(null);
            this.onCheck();
        });
    }


    public onFilterMenuOpenChange(isOpen: boolean): void {
        this.isFilterMenuOpen.set(isOpen);

        if (!isOpen) {
            this.restoreFocusFromFilterMenu();
        }
    }


    public onSaveFilter(): void {
        const scope = this.buildScope();

        if (!Array.isArray(scope)) {
            this.scopeError.set(INCOMPLETE_CONDITIONS);
            return;
        }

        this.scopeError.set('');
        this.scopeFilterDialogs.saveAs(scope, this.fieldLabels());
    }


    public onPreview(): void {
        const { group_id, role_id } = this.form.getRawValue();
        const scope = this.buildScope();

        this.scopeError.set(scope === null ? INCOMPLETE_CONDITIONS : '');

        if (group_id === null || role_id === null || scope === null) {
            this.form.controls.group_id.markAsTouched();
            this.form.controls.role_id.markAsTouched();
            return;
        }

        this.previewDialog.open(
            this.simulationRequestFor({ group_id, role_id, scope, description: '' }),
            this.describeAssignment(group_id, role_id),
            this.typeLabels,
            this.assignment !== null && this.assignment.group_id !== group_id
        );
    }


    public onSubmit(): void {
        if (this.isSaving()) {
            return;
        }

        const scope = this.buildScope();

        this.scopeError.set(scope === null ? INCOMPLETE_CONDITIONS : '');

        if (this.form.invalid || scope === null) {
            this.form.markAllAsTouched();
            return;
        }

        const payload = this.buildPayload(scope);
        const changes = this.assignment ? getAssignmentChanges(this.assignment, payload) : payload;

        if (!Object.keys(changes).length) {
            this.closeUnchanged(this.form.controls.comment.value);
            return;
        }

        this.isSaving.set(true);
        this.loaderService.show();

        this.confirmSimulation(payload, changes).pipe(
            switchMap(confirmed => confirmed ? this.save(changes) : of(null)),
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
            error: error => this.toastService.error(accessErrorMessage(error, 'The assignment could not be saved.'))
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


    public commentError(): string {
        return commentError(this.form.controls.comment);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** ngb refocuses the anchor host, which cannot take focus; a click elsewhere keeps its target. */
    private restoreFocusFromFilterMenu(): void {
        const active = this.document.activeElement;

        if (active && active !== this.document.body && !active.closest('.assignment-filter-menu')) {
            return;
        }

        this.filterButton()?.nativeElement.querySelector('button')?.focus();
    }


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

        this.form.patchValue({
            group_id: assignment.group_id,
            role_id: assignment.role_id,
            allObjects: assignment.scope === ALL_OBJECTS_SCOPE,
            description: assignment.description
        });
    }


    /** The catalogue always; the Types' fields only once conditions are in use. */
    private loadScopeOptions(scope: AssignmentScope): void {
        const needsFields = scope !== ALL_OBJECTS_SCOPE;

        if (this.catalogue() && (!needsFields || this.typeFields$)) {
            return;
        }

        this.loaderService.show();

        forkJoin({
            catalogue: this.catalogueService.getCatalogue(),
            types: needsFields ? this.loadTypeFields() : of(this.typeFields())
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ catalogue, types }) => {
                this.catalogue.set(catalogue);
                this.typeFields.set(types);

                if (Array.isArray(scope) && !this.scopeRows.length) {
                    this.setRows(scope);
                }
            },
            error: error => {
                this.typeFields$ = null;
                this.toastService.error(error?.error?.message || 'The scope options could not be loaded.');
            }
        });
    }


    private loadTypeFields(): Observable<ScopeTypeFields[]> {
        this.typeFields$ ??= this.typeOptionsService.getTypeFields().pipe(
            shareReplay({ bufferSize: 1, refCount: false })
        );

        return this.typeFields$;
    }


    private setRows(conditions: ScopeCondition[]): void {
        const catalogue = this.catalogue();

        if (!catalogue) {
            return;
        }

        this.replacingRows = true;
        this.scopeRows.clear();
        conditions.forEach(condition => this.scopeRows.push(conditionToRow(condition, catalogue)));
        this.replacingRows = false;
    }


    /** Saves without asking when the simulation warns of nothing; a change of the description alone is not simulated. */
    private confirmSimulation(payload: AssignmentPayload, changes: Partial<AssignmentPayload>): Observable<boolean> {
        if (!('group_id' in changes) && !('role_id' in changes) && !('scope' in changes)) {
            return of(true);
        }

        return this.assignmentService.simulate(this.simulationRequestFor(payload)).pipe(
            catchError((error: unknown) => {
                if (error instanceof HttpErrorResponse && error.status === 503) {
                    return of(null);
                }

                throw error;
            }),
            switchMap((result: AssignmentSimulation | null) => this.confirmWarnings(result))
        );
    }


    private confirmWarnings(result: AssignmentSimulation | null): Observable<boolean> {
        const messages = result
            ? result.warnings.map(warning => warning.message)
            : ['The objects the assignment reaches could not be counted in time.'];

        if (!messages.length) {
            return of(true);
        }

        this.loaderService.hide();

        return from(this.safeguardService.confirm('Check the assignment', `${messages.join(' ')} Save anyway?`, 'Save'))
            .pipe(tap(() => this.loaderService.show()));
    }


    private save(changes: Partial<AssignmentPayload>): Observable<Assignment> {
        const assignment = this.assignment;
        const comment = this.form.controls.comment.value;

        return assignment
            ? this.assignmentService.putAssignment(assignment.public_id, changes, comment)
            : this.assignmentService.postAssignment(changes as AssignmentPayload, comment);
    }


    /** Null while a condition is incomplete or the catalogue is not loaded. */
    private buildScope(): AssignmentScope | null {
        if (this.form.controls.allObjects.value) {
            return ALL_OBJECTS_SCOPE;
        }

        const catalogue = this.catalogue();

        return catalogue ? rowsToScope(this.scopeRows.getRawValue(), this.fieldsByName(), catalogue) : null;
    }


    private buildPayload(scope: AssignmentScope): AssignmentPayload {
        const value = this.form.getRawValue();

        return {
            group_id: value.group_id as number,
            role_id: value.role_id as number,
            scope,
            description: value.description
        };
    }


    /** "<group> - <scope role>", as the assignment list names it. */
    private describeAssignment(groupId: number, roleId: number): string {
        const group = this.selectableGroups.find(option => option.public_id === groupId);
        const role = this.selectableRoles.find(option => option.public_id === roleId);

        return `${group?.label ?? `Group ${groupId}`} - ${role?.name ?? `Scope role ${roleId}`}`;
    }


    private simulationRequestFor(payload: AssignmentPayload): AssignmentSimulationRequest {
        const request: AssignmentSimulationRequest = {
            group_id: payload.group_id,
            role_id: payload.role_id,
            scope: payload.scope
        };

        return this.assignment ? { ...request, assignment_id: this.assignment.public_id } : request;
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
