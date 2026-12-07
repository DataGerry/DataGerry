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
import { Injectable, Type, inject } from '@angular/core';
import { NgbModal, NgbModalOptions, NgbModalRef } from '@ng-bootstrap/ng-bootstrap';
import { Observable, forkJoin, map, of, shareReplay } from 'rxjs';

import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { GroupService } from 'src/app/management/services/group.service';
import { Assignment, AssignmentDialogOptions } from '../models/assignment.model';
import { RuleWizardPermissions } from '../models/rule-wizard.model';
import { describeScope } from '../utils/scope-condition.utils';
import { AssignmentExplainModalComponent } from '../components/assignment-explain-modal/assignment-explain-modal.component';
import { AssignmentModalComponent } from '../components/assignment-modal/assignment-modal.component';
import { DeleteBlockedModalComponent } from '../components/delete-blocked-modal/delete-blocked-modal.component';
import { RuleWizardModalComponent } from '../components/rule-wizard-modal/rule-wizard-modal.component';
import { ScopeRoleService } from './scope-role.service';
/* ------------------------------------------------------------------------------------------------------------------ */

const MODAL_OPTIONS: NgbModalOptions = {
    size: 'xl',
    windowClass: 'dg-modal-window',
    backdropClass: 'dg-modal-window-backdrop'
};

/** Loads what the assignment dialogs offer and opens them. */
@Injectable({ providedIn: 'root' })
export class AssignmentDialogService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly groupService = inject(GroupService);
    private readonly scopeRoleService = inject(ScopeRoleService);
    private readonly typeService = inject(TypeService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /** A delegate may hand out only the roles within their own access. */
    public loadOptions(isDelegate: boolean): Observable<AssignmentDialogOptions> {
        return forkJoin({
            groups: this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 }),
            scopeRoles: this.scopeRoleService.getList({ limit: 0, sort: 'name' }),
            reachableRoles: isDelegate
                ? this.scopeRoleService.getList({ limit: 0, sort: 'name', withinReach: true }).pipe(map(response => response.results))
                : of(null),
            types: this.typeService.getTypes({
                filter: undefined,
                projection: { public_id: 1, label: 1 },
                limit: 0,
                sort: 'label',
                order: 1,
                page: 1
            })
        }).pipe(
            map(({ groups, scopeRoles, reachableRoles, types }) => ({
                groups: (groups?.results ?? []).map(group => ({
                    public_id: group.public_id,
                    label: group.label,
                    name: group.name
                })),
                allScopeRoles: scopeRoles.results,
                scopeRoles: reachableRoles ?? scopeRoles.results,
                typeOptions: (types?.results ?? []).map(type => ({ public_id: type.public_id, label: type.label }))
            })),
            shareReplay({ bufferSize: 1, refCount: false })
        );
    }


    /** Resolves true once the assignment was saved. */
    public openAssignment(
        assignment: Assignment | null,
        options: AssignmentDialogOptions,
        canEditFilters: boolean
    ): Promise<boolean> {
        const modalRef = this.open(AssignmentModalComponent, 'assignment-modal-title', {
            modalDialogClass: 'dg-modal-dialog-wide',
            windowClass: `${MODAL_OPTIONS.windowClass} dg-select-wrap`
        });
        const instance: AssignmentModalComponent = modalRef.componentInstance;

        instance.assignment = assignment;
        instance.groups = options.groups;
        instance.scopeRoles = options.scopeRoles;
        instance.typeOptions = options.typeOptions;
        instance.canEditFilters = canEditFilters;

        return this.wasSaved(modalRef);
    }


    /** Resolves true once the rule was saved. */
    public openRuleWizard(options: AssignmentDialogOptions, permissions: RuleWizardPermissions): Promise<boolean> {
        const modalRef = this.open(RuleWizardModalComponent, 'rule-wizard-title', {
            modalDialogClass: 'dg-modal-dialog-medium',
            windowClass: `${MODAL_OPTIONS.windowClass} dg-select-wrap`
        });
        const instance: RuleWizardModalComponent = modalRef.componentInstance;

        instance.options = { groups: options.groups, scopeRoles: options.allScopeRoles, typeOptions: options.typeOptions };
        instance.canSave = permissions.canSave;
        instance.canCreateRole = permissions.canCreateRole;

        return this.wasSaved(modalRef);
    }


    public openExplain(assignment: Assignment, title: string, typeLabels: ReadonlyMap<number, string>): void {
        const modalRef = this.open(AssignmentExplainModalComponent, 'assignment-explain-title', { size: 'lg' });
        const instance: AssignmentExplainModalComponent = modalRef.componentInstance;

        instance.request = {
            group_id: assignment.group_id,
            role_id: assignment.role_id,
            scope: assignment.scope,
            assignment_id: assignment.public_id
        };
        instance.title = title;
        instance.scopeText = describeScope(assignment.scope);
        instance.typeLabels = typeLabels;

        modalRef.result.catch(() => undefined);
    }


    public openDeleteBlocked(message: string, items: string[]): void {
        const modalRef = this.open(DeleteBlockedModalComponent, 'delete-blocked-title');
        const instance: DeleteBlockedModalComponent = modalRef.componentInstance;

        instance.eyebrow = 'Assignment';
        instance.title = 'Assignment cannot be deleted';
        instance.message = message;
        instance.items = items;

        modalRef.result.catch(() => undefined);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private open<T>(component: Type<T>, ariaLabelledBy: string, options: NgbModalOptions = {}): NgbModalRef {
        return this.modalService.open(
            component,
            this.fullscreenModalService.withFullscreenContainer({ ...MODAL_OPTIONS, ariaLabelledBy, ...options })
        );
    }


    private wasSaved(modalRef: NgbModalRef): Promise<boolean> {
        return modalRef.result.then(result => result === 'saved', () => false);
    }
}
