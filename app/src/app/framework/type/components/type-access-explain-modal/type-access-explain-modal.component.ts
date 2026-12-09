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
import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router } from '@angular/router';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { finalize, forkJoin } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { ACCESS_OPERATION_LABELS } from 'src/app/core/models/access-operation.model';
import { LoaderService } from 'src/app/core/services/loader.service';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { GroupService } from 'src/app/management/services/group.service';
import { ALL_OBJECTS_SCOPE } from 'src/app/settings/access-data-rules/models/assignment.model';
import { TypeAssignment } from 'src/app/settings/access-data-rules/models/type-access.model';
import { AccessReportService } from 'src/app/settings/access-data-rules/services/access-report.service';
import { describeScope } from 'src/app/settings/access-data-rules/utils/scope-describe.utils';
import {
    TypeAccessExplainOptions,
    TypeAccessSelection,
    TypeGroupAccess
} from '../../models/type-access-status.model';
import { buildTypeGroups, explainCurrentUser, explainTypeGroup } from '../../utils/type-access-explain.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** "Who may do what here?" for the objects of a Type: the current user and each user group. */
@Component({
    selector: 'cmdb-type-access-explain-modal',
    imports: [CoreModule, NgTemplateOutlet],
    templateUrl: './type-access-explain-modal.component.html',
    styleUrls: [
        '../../../../settings/access-data-rules/components/object-access-explain/object-access-explain-modal.component.scss'
    ],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class TypeAccessExplainModalComponent implements OnInit {
    /** Set before open. */
    public options: TypeAccessExplainOptions;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly accessReportService = inject(AccessReportService);
    private readonly groupService = inject(GroupService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly router = inject(Router);
    private readonly destroyRef = inject(DestroyRef);

    /** Touch screens get the 44px button size. */
    public readonly buttonSize: ButtonSize = isTouchScreen() ? 'lg' : 'md';
    public readonly assignmentsUrl = '/settings/access-data-rules/assignments';

    public readonly loadFailed = signal(false);
    public readonly selection = signal<TypeAccessSelection>('you');

    private readonly groups = signal<TypeGroupAccess[]>([]);
    private readonly typeActive = signal(true);
    private readonly allowedOperations = signal<TypeAccessExplainOptions['allowedOperations']>([]);

    public readonly yourDetail = computed(() => explainCurrentUser(this.allowedOperations()));
    public readonly yourAllowed = computed(() =>
        this.yourDetail().rows.filter(row => row.tone === 'allowed').map(row => row.label));

    public readonly groupExplanations = computed(() =>
        this.groups().map(group => explainTypeGroup(group, this.typeActive())));

    public readonly selectedGroup = computed(() => {
        const selection = this.selection();

        return selection === 'you'
            ? null
            : this.groupExplanations().find(entry => entry.group.group_id === selection) ?? null;
    });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.typeActive.set(this.options.typeActive);
        this.allowedOperations.set(this.options.allowedOperations);

        if (this.options.showGroups) {
            this.loadGroups();
        }
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onSelect(selection: TypeAccessSelection): void {
        this.selection.set(selection);
    }


    public onManageAssignments(): void {
        this.activeModal.close();
        this.router.navigateByUrl(this.assignmentsUrl);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public roleName(assignment: TypeAssignment): string {
        return assignment.role?.name ?? `Scope role ${assignment.role_id}`;
    }


    public grantsText(assignment: TypeAssignment): string {
        return (assignment.role?.operations ?? []).map(operation => ACCESS_OPERATION_LABELS[operation]).join(', ')
            || 'Nothing';
    }


    public isEveryObject(assignment: TypeAssignment): boolean {
        return assignment.scope === ALL_OBJECTS_SCOPE;
    }


    public scopeText(assignment: TypeAssignment): string {
        return describeScope(assignment.scope);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadGroups(): void {
        this.loaderService.show();

        forkJoin({
            access: this.accessReportService.getTypeAssignments(this.options.typeId),
            groups: this.groupService.getGroups({ filter: undefined, limit: 0, sort: 'label', order: 1, page: 1 })
        }).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: ({ access, groups }) => {
                this.groups.set(buildTypeGroups(groups?.results ?? [], access?.assignments ?? []));
            },
            error: () => {
                this.loadFailed.set(true);
                this.toastService.error('The user groups with access could not be loaded.');
            }
        });
    }
}
