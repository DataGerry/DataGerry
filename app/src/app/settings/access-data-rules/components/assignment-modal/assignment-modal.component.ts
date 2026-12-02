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
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal, NgbDropdownModule } from '@ng-bootstrap/ng-bootstrap';
import {
    Observable,
    catchError,
    debounceTime,
    distinctUntilChanged,
    finalize,
    forkJoin,
    from,
    map,
    merge,
    of,
    shareReplay,
    startWith,
    switchMap,
    tap
} from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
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
import {
    AssignmentSimulation,
    AssignmentSimulationRequest,
    SimulationState
} from '../../models/assignment-simulation.model';
import { ScopeCatalogue, ScopeCondition, ScopeRowForm, ScopeTypeFields } from '../../models/scope-condition.model';
import { ScopeRole, ScopeRoleTypeOption } from '../../models/scope-role.model';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { AssignmentService } from '../../services/assignment.service';
import { ScopeCatalogueService } from '../../services/scope-catalogue.service';
import { ScopeFilterDialogService } from '../../services/scope-filter-dialog.service';
import {
    ACCESS_COMMENT_HINT,
    COMMENT_WITHOUT_CHANGE_MESSAGE,
    commentError,
    createCommentControl
} from '../../utils/access-comment.utils';
import { getAssignmentChanges, lockGuardHint } from '../../utils/assignment.utils';
import { buildScopeFieldOptions, conditionToRow, rowsToScope } from '../../utils/scope-condition.utils';
import { isAllTypes } from '../../utils/scope-role.utils';
import { AssignmentSimulationComponent } from '../assignment-simulation/assignment-simulation.component';
import { ScopeBuilderComponent } from '../scope-builder/scope-builder.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const SIMULATION_DEBOUNCE_MS = 600;
const IDLE_SIMULATION: SimulationState = { status: 'idle', result: null, requestKey: '', error: '' };
const PICK_GROUP_AND_ROLE = 'Pick a user group and a scope role to see which objects they would reach.';
const COMPLETE_CONDITIONS = 'Complete every condition to see which objects the group would reach.';

@Component({
    selector: 'app-assignment-modal',
    imports: [CoreModule, ReactiveFormsModule, NgbDropdownModule, ScopeBuilderComponent, AssignmentSimulationComponent],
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
    private readonly typeService = inject(TypeService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly scopeFilterDialogs = inject(ScopeFilterDialogService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);
    private readonly document = inject(DOCUMENT);

    public readonly scopeModeOptions = ASSIGNMENT_SCOPE_MODE_OPTIONS;
    public readonly isSaving = signal(false);
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly catalogue = signal<ScopeCatalogue | null>(null);
    public readonly simulation = signal<SimulationState>(IDLE_SIMULATION);
    public readonly checkMessage = signal<{ valid: boolean; text: string } | null>(null);
    public readonly scopeError = signal('');
    public readonly saveHint = signal('');
    public readonly idleMessage = signal(PICK_GROUP_AND_ROLE);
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
        this.selectableGroups = this.groups;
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
        this.watchSimulation();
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
            this.scopeError.set(roleId === null ? '' : 'Complete every condition or remove it.');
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
            this.scopeError.set('Complete every condition or remove it.');
            return;
        }

        this.scopeError.set('');
        this.scopeFilterDialogs.saveAs(scope, this.fieldLabels());
    }


    public onSubmit(): void {
        if (this.isSaving()) {
            return;
        }

        const scope = this.buildScope();

        this.scopeError.set(scope === null ? 'Complete every condition or remove it.' : '');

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
        this.saveHint.set('');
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
            error: error => this.showSaveError(error, payload.scope)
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
        this.typeFields$ ??= this.typeService.getTypes({
            filter: undefined,
            projection: { public_id: 1, label: 1, fields: 1, render_meta: 1 },
            limit: 0,
            sort: 'label',
            order: 1,
            page: 1
        }).pipe(
            map(response => (response?.results ?? []) as unknown as ScopeTypeFields[]),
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


    /** The live counter shows its own progress, so it skips the loading popup. */
    private watchSimulation(): void {
        merge(this.form.valueChanges, this.scopeRows.valueChanges).pipe(
            startWith(null),
            debounceTime(SIMULATION_DEBOUNCE_MS),
            tap(() => this.idleMessage.set(this.describeMissingInput())),
            map(() => this.buildSimulationRequest()),
            distinctUntilChanged((left, right) => JSON.stringify(left) === JSON.stringify(right)),
            switchMap(request => request ? this.runSimulation(request) : of(IDLE_SIMULATION)),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe(state => this.simulation.set(state));
    }


    private runSimulation(request: AssignmentSimulationRequest): Observable<SimulationState> {
        const requestKey = JSON.stringify(request);
        const previous = this.simulation().result;

        return this.assignmentService.simulate(request).pipe(
            map(result => ({ status: 'done' as const, result, requestKey, error: '' })),
            catchError((error: unknown) => of(this.simulationError(error, requestKey))),
            startWith({ status: 'counting' as const, result: previous, requestKey, error: '' })
        );
    }


    private simulationError(error: unknown, requestKey: string): SimulationState {
        const status = error instanceof HttpErrorResponse ? error.status : 0;
        const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
            ? error.error.message
            : '';

        if (status === 503) {
            return { status: 'timeout', result: null, requestKey, error: '' };
        }

        if (status === 400 && message) {
            const hint = lockGuardHint(message, this.buildScope() ?? ALL_OBJECTS_SCOPE);

            return { status: 'invalid', result: null, requestKey, error: hint ? `${message} ${hint}` : message };
        }

        return { status: 'failed', result: null, requestKey, error: 'The objects could not be counted.' };
    }


    /** Saves without asking when the simulation warns of nothing; a change of the description alone is not simulated. */
    private confirmSimulation(payload: AssignmentPayload, changes: Partial<AssignmentPayload>): Observable<boolean> {
        if (!('group_id' in changes) && !('role_id' in changes) && !('scope' in changes)) {
            return of(true);
        }

        const request = this.simulationRequestFor(payload);
        const current = this.simulation();
        const simulated$: Observable<AssignmentSimulation | null> = current.status === 'done'
            && current.requestKey === JSON.stringify(request)
            ? of(current.result)
            : this.assignmentService.simulate(request).pipe(
                catchError((error: unknown) => {
                    if (error instanceof HttpErrorResponse && error.status === 503) {
                        return of(null);
                    }

                    throw error;
                })
            );

        return simulated$.pipe(switchMap(result => this.confirmWarnings(result)));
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


    private save(changes: Partial<AssignmentPayload>): Observable<Assignment | null> {
        const assignment = this.assignment;
        const comment = this.form.controls.comment.value;
        const send = (unrestrict: boolean) => assignment
            ? this.assignmentService.putAssignment(assignment.public_id, changes, unrestrict, comment)
            : this.assignmentService.postAssignment(changes as AssignmentPayload, unrestrict, comment);

        return this.safeguardService.withUnrestrictConfirm(send, this.typeLabels);
    }


    private showSaveError(error: unknown, scope: AssignmentScope): void {
        const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
            ? error.error.message
            : '';

        this.saveHint.set(lockGuardHint(message, scope));
        this.toastService.error(message || 'The assignment could not be saved.');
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


    private buildSimulationRequest(): AssignmentSimulationRequest | null {
        const { group_id, role_id } = this.form.getRawValue();
        const scope = this.buildScope();

        return group_id !== null && role_id !== null && scope !== null
            ? this.simulationRequestFor({ group_id, role_id, scope, description: '' })
            : null;
    }


    private describeMissingInput(): string {
        const { group_id, role_id } = this.form.getRawValue();

        return group_id === null || role_id === null ? PICK_GROUP_AND_ROLE : COMPLETE_CONDITIONS;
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
